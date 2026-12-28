"""Actions of the rules: native service calls on chosen entities.

An action holds its entities, its service and its data. The entities of its
actions are the targets of a rule. For each target the rule wins, an action
becomes one command, whose target is added by Project Rules itself: naming anything
else in the data is refused, so a rule cannot act outside its project.

A data value may be a template, e.g. "{{ states('input_number.consigne') }}":
it is rendered right before each sending, and nothing is sent while it gives
"unavailable" or "unknown" (the entity it reads has no value for now).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import jinja2
import yaml
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import valid_entity_id
from homeassistant.exceptions import TemplateError
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.helpers.template import Template

from .ha_condition import info_entities

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

# Bounds on what a rule may hold (and on hostile YAML aliases)
MAX_ACTIONS = 50
MAX_ENTITIES = 100
_MAX_DEPTH = 10
_MAX_VALUES = 1000

# Keys a service reads as what to act on, refused at any depth
# (group_members: media players joined to the target)
TARGET_KEYS = frozenset({
    "entity_id", "device_id", "area_id", "floor_id", "label_id", "group_members",
})

_SERVICE = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_TEMPLATE_MARKS = ("{{", "{%", "{#")
# Syntax check only: the filters and functions of Home Assistant are known
# when the template is rendered. Same extra tags (do, break, continue).
_SYNTAX = jinja2.Environment(extensions=["jinja2.ext.loopcontrols", "jinja2.ext.do"])


class ValueNotReady(ValueError):
    """A template gives no usable value for now (its entity is unavailable)."""


def is_template(value: Any) -> bool:
    """Whether a data value is a template."""
    return isinstance(value, str) and any(mark in value for mark in _TEMPLATE_MARKS)


@dataclass(slots=True)
class Command:
    """One service call, without its target."""

    service: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {"service": self.service, "data": self.data}

    def __str__(self) -> str:
        """Short text for the logs."""
        if not self.data:
            return self.service
        return f"{self.service} ({', '.join(f'{k}: {v}' for k, v in self.data.items())})"


@dataclass(slots=True)
class Action:
    """Service called on each of its entities (all of the same type)."""

    service: str
    entity_ids: list[str]
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {"service": self.service, "entity_ids": self.entity_ids, "data": self.data}

    def command(self) -> Command:
        """What is sent to each entity."""
        return Command(self.service, self.data)


def has_templates(value: Any) -> bool:
    """Whether data holds at least one template."""
    if isinstance(value, dict):
        return any(has_templates(item) for item in value.values())
    if isinstance(value, list):
        return any(has_templates(item) for item in value)
    return is_template(value)


def _check_rendered(value: Any) -> None:
    """A rendered value must not name a target either."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.strip().lower() in TARGET_KEYS:
                raise ValueError(f"'{key}' is not allowed: Project Rules chooses the target")
            _check_rendered(item)
    elif isinstance(value, list):
        for item in value:
            _check_rendered(item)


def render_data(
    hass: HomeAssistant, value: Any, *, targets: bool = False, ready: bool = False
) -> Any:
    """Data with its templates rendered (ValueError when one fails).

    A rendered text is turned into a number, list... when it reads as one
    ("20.5" -> 20.5), as in the actions of Home Assistant.
    ready: ValueNotReady when a template gives "unavailable" or "unknown".
    """
    if isinstance(value, dict):
        return {
            key: render_data(hass, item, targets=targets, ready=ready)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [render_data(hass, item, targets=targets, ready=ready) for item in value]
    if not is_template(value):
        return value
    try:
        result = Template(value, hass).async_render(parse_result=True)
    except TemplateError as err:
        raise ValueError(f"template {value!r}: {err}") from err
    if ready and isinstance(result, str) and result.strip() in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        raise ValueNotReady(f"template {value!r}: {result.strip()}")
    if not targets:
        _check_rendered(result)
    return result


def render_command(hass: HomeAssistant, command: Command) -> Command:
    """Command as it is sent now (ValueError when a template fails).

    ValueNotReady when a template has no value for now.
    """
    if not has_templates(command.data):
        return command
    return Command(command.service, render_data(hass, command.data, ready=True))


def template_entities(hass: HomeAssistant, value: Any) -> set[str]:
    """Entities read by the templates of data (rendered once to find them)."""
    if isinstance(value, dict):
        return set().union(*(template_entities(hass, item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(template_entities(hass, item) for item in value))
    if not is_template(value):
        return set()
    try:
        info = Template(value, hass).async_render_to_info()
    except TemplateError:
        return set()
    return info_entities(hass, info)


def entity_domain(target_id: str) -> str | None:
    """Type of a target (domain of its entity id), None if it is not one."""
    return target_id.partition(".")[0] if valid_entity_id(target_id) else None


def _check_storable(value: str | int) -> None:
    """Refuse what JSON cannot hold here: a single one would block every save."""
    if isinstance(value, str):
        try:
            value.encode()
        except UnicodeEncodeError as err:
            raise ValueError(f"{value!r} cannot be saved (invalid character)") from err
    elif not -(2**63) <= value < 2**64:
        raise ValueError(f"{value} cannot be saved (number too large)")


def _clean(value: Any, budget: list[int], depth: int = 0, *, targets: bool = False) -> Any:
    """Copy of a fixed JSON value, ValueError when it is anything else.

    targets: whether the data may name a target itself.
    """
    budget[0] -= 1
    if budget[0] < 0 or depth > _MAX_DEPTH:
        raise ValueError("too many values")
    if isinstance(value, (str, int)):
        _check_storable(value)
    if isinstance(value, str):
        if is_template(value):
            try:
                _SYNTAX.parse(value)
            except jinja2.TemplateSyntaxError as err:
                raise ValueError(f"invalid template {value!r}: {err.message}") from err
        return value
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if isinstance(value, (list, tuple)):
        return [_clean(item, budget, depth + 1, targets=targets) for item in value]
    if isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise ValueError(f"key {key!r} must be a text (add quotes)")
            _check_storable(key)
            if not targets and key.strip().lower() in TARGET_KEYS:
                raise ValueError(f"'{key}' is not allowed: Project Rules chooses the target")
        return {
            key: _clean(item, budget, depth + 1, targets=targets) for key, item in value.items()
        }
    raise ValueError(f"{value!r} is not a fixed value (add quotes for a date or time)")


def parse_entity_ids(raw: Any) -> list[str]:
    """Validate a list of entity ids (lower case, duplicates dropped)."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_ENTITIES:
        raise ValueError(f"the entities must be a list ({MAX_ENTITIES} at most)")
    result: dict[str, None] = {}
    for item in raw:
        entity_id = item.strip().lower() if isinstance(item, str) else ""
        if entity_domain(entity_id) is None:
            raise ValueError(f"{item!r} is not an entity id")
        result[entity_id] = None
    return list(result)


def is_service(value: Any) -> bool:
    """Whether a value reads as a service name ("light.turn_on")."""
    return isinstance(value, str) and _SERVICE.fullmatch(value) is not None


def parse_data(raw: dict[str, Any], *, targets: bool = False) -> dict[str, Any]:
    """Data of a service call: a mapping ("data") or its YAML text ("data_yaml")."""
    data = raw.get("data")
    if "data_yaml" in raw:
        try:
            data = yaml.safe_load(raw["data_yaml"])
        except (yaml.YAMLError, AttributeError, TypeError, ValueError, RecursionError) as err:
            raise ValueError(str(getattr(err, "problem", None) or err)) from err
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("the data must be a mapping (key: value)")
    return _clean(data, [_MAX_VALUES], targets=targets)


def parse_action(raw: Any) -> Action:
    """Validate an action.

    The data is a mapping ("data") or its YAML text ("data_yaml").
    """
    if not isinstance(raw, dict):
        raise ValueError("an action must be a mapping")
    service = raw.get("service")
    if not is_service(service):
        raise ValueError(f"invalid service {service!r}")
    entity_ids = parse_entity_ids(raw.get("entity_ids"))
    if not entity_ids:
        raise ValueError(f"{service}: choose at least one entity")
    domain = service.partition(".")[0]
    for entity_id in entity_ids:
        if entity_domain(entity_id) != domain:
            raise ValueError(f"{service}: {entity_id} is not a '{domain}' entity")
    try:
        return Action(service, entity_ids, parse_data(raw))
    except ValueError as err:
        raise ValueError(f"{service}: {err}") from err


def parse_actions(raw: Any) -> list[Action]:
    """Validate the actions of a rule, in order."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_ACTIONS:
        raise ValueError(f"the actions must be a list ({MAX_ACTIONS} at most)")
    return [parse_action(item) for item in raw]


async def async_target_services(hass: HomeAssistant) -> dict[str, list[str]]:
    """Services usable as commands, per domain.

    Only those declaring a target (light.turn_on, not script.reload), and not
    those that only exist to return data.
    """
    result: dict[str, list[str]] = {}
    for domain, services in (await async_get_all_descriptions(hass)).items():
        names = sorted(
            f"{domain}.{name}" for name, description in services.items()
            if "target" in description
            and (description.get("response") or {}).get("optional") is not False
        )
        if names:
            result[domain] = names
    return result


async def async_service_problem(hass: HomeAssistant, service: str) -> str | None:
    """Why a service cannot be used as a command now (None when it can)."""
    domain, _, name = service.partition(".")
    if not hass.services.has_service(domain, name):
        return f"{service}: unknown service"
    if service not in (await async_target_services(hass)).get(domain, ()):
        return f"{service}: this service does not accept a target"
    return None
