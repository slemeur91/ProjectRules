"""Notifications of the targets changed outside their rule, and taken back.

The executor tells each target as soon as it knows it (notify_target); the
targets of a rule changed at about the same time are sent in one
notification: the first one waits GROUP_DELAY seconds for the others (at
most GROUP_MAX_DELAY in all).

The values come from the state check (verify.py): what the target shows and
what the rule asked, as readable text -- states translated by Home
Assistant, attributes named, brightness and positions in %.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from . import i18n
from .const import DOMAIN, PAUSE_MODE_FIRST
from .verify import STATE, Check, value_of

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, State

    from .coordinator import RulesCoordinator

_LOGGER = logging.getLogger(__name__)

# Wait for the other targets of the rule (seconds)
GROUP_DELAY = 10.0
GROUP_MAX_DELAY = 60.0
# Longest wait for the notifications sent when closing (seconds)
FLUSH_TIMEOUT = 8.0

MOMENT_CHANGE = "change"
MOMENT_RESUME = "resume"

_PERCENT_ATTRS = ("@current_position", "@current_tilt_position", "@percentage", "@humidity")
_TEMPERATURE_ATTRS = ("@temperature", "@target_temp_low", "@target_temp_high")
_NUMBER_DOMAINS = ("input_number", "number")
_PLACEHOLDERS = ("changes", "state", "expected", "until", "reason")


@dataclass
class _Group:
    """Targets of one rule waiting to be notified for one moment."""

    first: float
    # target id -> what the executor told (see notify_target)
    targets: dict[str, dict[str, Any]] = field(default_factory=dict)


class TargetNotices:
    """Group and send the notifications of the targets of the rules."""

    def __init__(self, coordinator: RulesCoordinator) -> None:
        """Initialize the notices."""
        self._coordinator = coordinator
        self._groups: dict[tuple[str, str], _Group] = {}
        self._unsub: Any = None

    @property
    def _hass(self) -> HomeAssistant:
        return self._coordinator.hass

    def wanted(self, rule_id: str, moment: str) -> bool:
        """Whether a notification of the rule is sent at this moment."""
        rule = self._coordinator.storage.rules.get(rule_id)
        return rule is not None and any(n.get(f"on_{moment}") for n in rule.notify)

    @callback
    def add(self, rule_id: str, moment: str, target_id: str, info: dict[str, Any]) -> None:
        """Record a target; sent with the others of its rule after a while."""
        if not self.wanted(rule_id, moment):
            return
        now = _now()
        group = self._groups.setdefault((rule_id, moment), _Group(now))
        # A target told twice keeps the last: its current state
        group.targets.pop(target_id, None)
        group.targets[target_id] = info
        self._schedule(now)

    def _schedule(self, now: float) -> None:
        self.cancel()
        if not self._groups:
            return
        oldest = min(group.first for group in self._groups.values())
        delay = max(0.0, min(GROUP_DELAY, oldest + GROUP_MAX_DELAY - now))
        self._unsub = async_call_later(self._hass, delay, self._on_timer)

    @callback
    def _on_timer(self, _now: Any) -> None:
        self._unsub = None
        groups, self._groups = self._groups, {}
        self._coordinator.async_create_task(self._async_send(groups), f"{DOMAIN}_target_notify")

    def rename_rule(self, old_id: str, new_id: str) -> None:
        """Follow a rule id rename."""
        for (rule_id, moment) in list(self._groups):
            if rule_id == old_id:
                self._groups[(new_id, moment)] = self._groups.pop((rule_id, moment))

    def cancel(self) -> None:
        """Stop waiting (the groups not sent yet stay)."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    async def async_flush(self) -> None:
        """Send what is waiting now, before closing (FLUSH_TIMEOUT at most)."""
        self.cancel()
        groups, self._groups = self._groups, {}
        if not groups:
            return
        tasks = await self._async_send(groups)
        if tasks:
            _done, late = await asyncio.wait(tasks, timeout=FLUSH_TIMEOUT)
            for task in late:
                task.cancel()

    async def _async_send(self, groups: dict[tuple[str, str], _Group]) -> list[asyncio.Task[Any]]:
        """Start sending the groups; the tasks doing it."""
        tasks: list[asyncio.Task[Any]] = []
        for (rule_id, moment), group in groups.items():
            rule = self._coordinator.storage.rules.get(rule_id)
            if rule is None:
                continue
            notifications = [n for n in rule.notify if n.get(f"on_{moment}")]
            if not notifications:
                continue
            try:
                values = await self._async_values(moment, group)
            except Exception:
                _LOGGER.exception("Could not describe the targets of %s", rule_id)
                values = {}
            # The placeholders of the other moment are emptied, not left as is
            values = {**dict.fromkeys(_PLACEHOLDERS, ""), **values}
            key = "message_change" if moment == MOMENT_CHANGE else "message_resume"
            tasks += self._coordinator.notify_rule_moment(
                rule, moment, list(group.targets), notifications, key, values
            )
        return tasks

    async def _async_values(self, moment: str, group: _Group) -> dict[str, str]:
        """{changes}, {state}, {expected}, {until} and {reason} of a group."""
        hass = self._hass
        sep = i18n.text(hass, "notify_list_sep")
        if moment == MOMENT_RESUME:
            reasons = dict.fromkeys(
                i18n.text(hass, f"notify_reason_{info['reason']}") for info in group.targets.values()
            )
            return {"reason": ", ".join(reasons)}
        names = self._coordinator.notifier.entity_names
        translate = await _Translator.async_load(hass, list(group.targets))
        items, states, expected = [], [], []
        for target_id, info in group.targets.items():
            state: State | None = info["state"]
            wrong: list[Check] = info["wrong"]
            shown = ", ".join(_value_text(hass, translate, state, c, value_of(state, c.key)) for c in wrong)
            asked = ", ".join(_expected_text(hass, translate, state, c) for c in wrong)
            name = names([target_id])
            items.append(i18n.text(hass, "notify_change_item", name=name, state=shown, expected=asked))
            states.append((name, shown))
            expected.append((name, asked))
        alone = len(group.targets) == 1
        return {
            "changes": sep.join(items),
            "state": states[0][1] if alone else sep.join(f"{n}{_colon(hass)}{v}" for n, v in states),
            "expected": _expected_list(hass, expected, sep),
            "until": _until_text(hass, list(group.targets.values())),
        }


def _now() -> float:
    return dt_util.utcnow().timestamp()


def _colon(hass: HomeAssistant) -> str:
    return " : " if i18n.language(hass) == "fr" else ": "


def _expected_list(hass: HomeAssistant, expected: list[tuple[str, str]], sep: str) -> str:
    """Asked values: once when the same for all, else for each target."""
    if len({value for _name, value in expected}) == 1:
        return expected[0][1]
    return sep.join(f"{name}{_colon(hass)}{value}" for name, value in expected)


def _until_text(hass: HomeAssistant, infos: list[dict[str, Any]]) -> str:
    """When the rule takes the targets back: the last of them."""
    if any(info.get("mode") is None for info in infos):
        return i18n.text(hass, "notify_until_safety")
    if any(info.get("until") is None for info in infos):
        return i18n.text(hass, "notify_until_rule")
    last = max(infos, key=lambda info: info["until"])
    time = dt_util.as_local(dt_util.utc_from_timestamp(last["until"])).strftime("%H:%M")
    key = "notify_until_first" if last["mode"] == PAUSE_MODE_FIRST else "notify_until_time"
    return i18n.text(hass, key, time=time)


class _Translator:
    """States translated by Home Assistant, in its language."""

    def __init__(self, texts: dict[str, str], platforms: dict[str, tuple[str, str]]) -> None:
        self._texts = texts
        # entity id -> (platform, translation key) of the entities naming their states
        self._platforms = platforms

    @classmethod
    async def async_load(cls, hass: HomeAssistant, entity_ids: list[str]) -> _Translator:
        language = hass.config.language
        domains = {entity_id.split(".")[0] for entity_id in entity_ids}
        registry = er.async_get(hass)
        platforms: dict[str, tuple[str, str]] = {}
        for entity_id in entity_ids:
            entry = registry.async_get(entity_id)
            if entry is not None and entry.translation_key:
                platforms[entity_id] = (entry.platform, entry.translation_key)
        texts: dict[str, str] = {}
        try:
            texts.update(await async_get_translations(hass, language, "entity_component", domains))
            if platforms:
                texts.update(await async_get_translations(
                    hass, language, "entity", {p for p, _k in platforms.values()}
                ))
        except Exception:  # noqa: BLE001 -- the raw values are shown instead
            _LOGGER.debug("No translations for %s", domains, exc_info=True)
        return cls(texts, platforms)

    def state(self, entity_id: str, value: str) -> str:
        domain = entity_id.split(".")[0]
        if entity_id in self._platforms:
            platform, key = self._platforms[entity_id]
            text = self._texts.get(f"component.{platform}.entity.{domain}.{key}.state.{value}")
            if text:
                return text
        return self._texts.get(f"component.{domain}.entity_component._.state.{value}", value)

    def attribute(self, entity_id: str, attribute: str, value: str) -> str:
        domain = entity_id.split(".")[0]
        key = f"component.{domain}.entity_component._.state_attributes.{attribute}.state.{value}"
        return self._texts.get(key, value)


def _number(hass: HomeAssistant, value: float) -> str:
    text = f"{value:.1f}".removesuffix(".0")
    return text.replace(".", ",") if i18n.language(hass) in ("fr", "de") else text


def _value_text(
    hass: HomeAssistant, translate: _Translator, state: State | None, check: Check, value: Any
) -> str:
    """Readable value of what a check reads."""
    entity_id = state.entity_id if state is not None else ""
    if value is None:
        return "—"
    key = check.key
    label = i18n.text(hass, f"attr_{key[1:]}") if key != STATE else ""
    try:
        if key == "@brightness":
            text = i18n.text(hass, "percent", n=round(float(value) * 100 / 255))
        elif key in _PERCENT_ATTRS:
            text = i18n.text(hass, "percent", n=round(float(value)))
        elif key in _TEMPERATURE_ATTRS:
            text = f"{_number(hass, float(value))} {hass.config.units.temperature_unit}"
        elif key == "@preset_mode":
            text = translate.attribute(entity_id, "preset_mode", str(value))
        elif entity_id.split(".")[0] in _NUMBER_DOMAINS:
            unit = state.attributes.get("unit_of_measurement") if state is not None else None
            text = _number(hass, float(value)) + (f" {unit}" if unit else "")
        else:
            text = translate.state(entity_id, str(value))
    except (TypeError, ValueError):
        text = str(value)
    return f"{label} {text}" if label else text


def _expected_text(hass: HomeAssistant, translate: _Translator, state: State | None, check: Check) -> str:
    text = _value_text(hass, translate, state, check, check.value)
    return i18n.text(hass, "not_value", value=text) if check.negate else text
