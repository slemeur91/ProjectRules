"""Data models for Project Rules."""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import voluptuous as vol

from .commands import (
    Action,
    entity_domain,
    is_service,
    parse_actions,
    parse_data,
    parse_entity_ids,
)
from .const import NOTIFY_DELAY_MAX, PAUSE_MINUTES_MAX, PAUSE_MINUTES_MIN, PAUSE_MODES, pause_mode

_LOGGER = logging.getLogger(__name__)

DEFAULT_PROJECT_ICON = "mdi:folder-outline"

# Upper bound on condition groups per rule (keeps the editor readable).
MAX_CONDITION_GROUPS = 10

# Scenario of a project: chosen by hand, or by its automatic selection
SCENARIO_MODE_MANUAL = "manual"
SCENARIO_MODE_AUTO = "auto"
SCENARIO_MODES = (SCENARIO_MODE_MANUAL, SCENARIO_MODE_AUTO)
MAX_SCENARIO_CHOICES = 50

# Notification channels (see NotifyChannel)
NOTIFY_KIND_NOTIFY = "notify"
NOTIFY_KIND_ENTITY = "entity"
NOTIFY_KIND_TTS = "tts"
NOTIFY_KIND_SATELLITE = "satellite"
NOTIFY_KIND_SCRIPT = "script"
NOTIFY_KIND_SERVICE = "service"
# Domain of the target of each kind (None: any service)
NOTIFY_KINDS = {
    NOTIFY_KIND_NOTIFY: "notify",
    NOTIFY_KIND_ENTITY: "notify",
    NOTIFY_KIND_TTS: "tts",
    NOTIFY_KIND_SATELLITE: "assist_satellite",
    NOTIFY_KIND_SCRIPT: "script",
    NOTIFY_KIND_SERVICE: None,
}
MAX_NOTIFY_CHANNELS = 50
MAX_RULE_NOTIFICATIONS = 20
MAX_NOTIFY_TEXT = 1000
_VARIABLE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _to_int(
    value: Any, default: int | None, *, lo: int | None = None, hi: int | None = None
) -> int | None:
    """Coerce a stored/imported value to int (clamped), default on garbage.

    Accepts ints, floats and numeric strings ("10", "10.0"); None, booleans
    and anything unparsable fall back to the default.
    """
    if value is None or isinstance(value, bool):
        return default
    try:
        result = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    if lo is not None:
        result = max(lo, result)
    if hi is not None:
        result = min(hi, result)
    return result


def _opt_bool(value: Any) -> bool | None:
    """Coerce a tri-state flag (None = follow the global setting)."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "on", "yes", "1"):
            return True
        if text in ("false", "off", "no", "0"):
            return False
    return None


def _to_float(value: Any, default: float | None) -> float | None:
    """Coerce a stored/imported value to a finite float, default on garbage."""
    if value is None or isinstance(value, bool):
        return default
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _to_bool(value: Any, default: bool) -> bool:
    """Coerce a stored/imported flag ("false"/"0" strings are False)."""
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)


def _entity_id(value: Any) -> str | None:
    """Coerce an optional entity id (non-empty string, else None)."""
    return value if isinstance(value, str) and value else None


def _str_list(value: Any) -> list[str]:
    """Coerce a list of ids: only a list/tuple of non-empty strings is kept.

    Anything else (notably a bare string, which list() would split into
    characters) gives an empty list. Duplicates are dropped, order kept.
    """
    if not isinstance(value, (list, tuple)):
        return []
    return list(dict.fromkeys(v for v in value if isinstance(v, str) and v))


def _required_id(data: dict[str, Any], key: str) -> str:
    """Mandatory id (non-empty string)."""
    value = data[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string, got {value!r}")
    return value


def _required_name(data: dict[str, Any]) -> str:
    """Mandatory display name (non-empty string, trimmed)."""
    value = data["name"]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"name must be a non-empty string, got {value!r}")
    return value.strip()


def same_name(first: str, second: str) -> bool:
    """Whether two names only differ by case or surrounding spaces."""
    return first.strip().casefold() == second.strip().casefold()


def finite_float(value: Any) -> float:
    """Voluptuous validator: a finite float (rejects NaN/inf, "nan", booleans)."""
    if isinstance(value, bool):
        raise vol.Invalid("expected a number")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as err:
        raise vol.Invalid(f"expected a number, got {value!r}") from err
    if not math.isfinite(result):
        raise vol.Invalid(f"expected a finite number, got {value!r}")
    return result


def finite_range(min_value: float | None = None, max_value: float | None = None) -> Any:
    """Validator: finite float within [min_value, max_value]."""
    return vol.All(finite_float, vol.Range(min=min_value, max=max_value))


def int_range(min_value: int | None = None, max_value: int | None = None) -> Any:
    """Validator: integer (from a finite number) within [min_value, max_value]."""
    return vol.All(finite_float, vol.Coerce(int), vol.Range(min=min_value, max=max_value))


def optional_entity_id(value: Any) -> str | None:
    """Validate an optional entity id: None/"" -> None, else "domain.object"."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        domain, dot, object_id = value.strip().partition(".")
        if dot and domain and object_id:
            return value.strip()
    raise vol.Invalid(f"Invalid entity id: {value!r}")


# Condition params read as numbers by the engine: a non-finite value (NaN,
# inf, "nan") is refused so it can neither be stored nor crash an update.
_NUMERIC_PARAMS = ("value", "elevation", "temperature", "hysteresis", "offset")


def _check_numeric_params(params: dict[str, Any]) -> None:
    """Raise ValueError when a numeric condition param is not finite."""
    for key in _NUMERIC_PARAMS:
        raw = params.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        try:
            number = float(raw)
        except (TypeError, ValueError, OverflowError):
            continue  # not numeric: left to the engine (e.g. an entity state)
        if not math.isfinite(number):
            raise ValueError(f"param '{key}' must be a finite number, got {raw!r}")


class ConditionType(StrEnum):
    """Rule condition types."""

    SUN_ELEVATION_ABOVE = "sun_elevation_above"
    SUN_ELEVATION_BELOW = "sun_elevation_below"
    TEMPERATURE_ABOVE = "temperature_above"
    TEMPERATURE_BELOW = "temperature_below"
    TIME_BETWEEN = "time_between"
    TIME_AFTER_SUNRISE = "time_after_sunrise"
    TIME_AFTER_SUNSET = "time_after_sunset"
    TIME_BEFORE_SUNRISE = "time_before_sunrise"
    TIME_BEFORE_SUNSET = "time_before_sunset"
    TIME_AFTER_DAWN = "time_after_dawn"
    TIME_BEFORE_DAWN = "time_before_dawn"
    TIME_AFTER_DUSK = "time_after_dusk"
    TIME_BEFORE_DUSK = "time_before_dusk"
    STATE_IS = "state_is"
    NUMERIC_STATE = "numeric_state"
    WEATHER_IS = "weather_is"
    DAY_OF_WEEK = "day_of_week"
    WORKDAY = "workday"
    # Native Home Assistant condition (params: {"config": {...}, "yaml": str, "ui": str})
    HA_CONDITION = "ha_condition"


# Conditions that accept a stability duration (params["for_minutes"]): the
# condition only counts once it has stayed met that long, like the "for:" of
# a native HA condition. Time-of-day and calendar conditions have none.
STABLE_CONDITION_TYPES: frozenset[ConditionType] = frozenset({
    ConditionType.SUN_ELEVATION_ABOVE,
    ConditionType.SUN_ELEVATION_BELOW,
    ConditionType.TEMPERATURE_ABOVE,
    ConditionType.TEMPERATURE_BELOW,
    ConditionType.STATE_IS,
    ConditionType.NUMERIC_STATE,
    ConditionType.WEATHER_IS,
})
MAX_FOR_MINUTES = 1440
# Far above what the list gives (10 per rule)
MAX_PRIORITY = 1_000_000


@dataclass(slots=True)
class RuleMatch:
    """Winning rule of a target."""

    rule_id: str
    rule_name: str
    # True when the winning rule is a safety rule (also acts while the
    # automation is off)
    safety: bool = False
    # True when the winning rule does nothing (lower rules are ignored)
    no_action: bool = False


@dataclass(slots=True)
class Condition:
    """Rule condition."""

    type: ConditionType
    params: dict[str, Any] = field(default_factory=dict)
    # Index of the condition group this condition belongs to (0 = first).
    group: int = 0
    # Invert the result (NOT). An unavailable input never becomes "met".
    negate: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "type": self.type.value,
            "params": self.params,
            "group": self.group,
            "negate": self.negate,
        }

    @property
    def for_minutes(self) -> int:
        """Stability duration in minutes (0 = counts immediately)."""
        if self.type not in STABLE_CONDITION_TYPES:
            return 0
        return _to_int(self.params.get("for_minutes"), 0, lo=0, hi=MAX_FOR_MINUTES) or 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Condition:
        """Create from dictionary."""
        if not isinstance(data, dict):
            raise ValueError(f"condition must be a dict, got {type(data).__name__}")
        raw_params = data.get("params", {})
        if not isinstance(raw_params, dict):
            raise ValueError(f"params must be a dict, got {type(raw_params).__name__}")
        _check_numeric_params(raw_params)
        try:
            group = max(0, int(data.get("group") or 0))
        except (TypeError, ValueError):
            group = 0
        cond_type = ConditionType(data["type"])
        params = dict(raw_params)
        # Stability duration: kept only when set (0 = immediate, not stored)
        minutes = _to_float(params.pop("for_minutes", None), 0.0) or 0.0
        for_minutes = round(min(max(minutes, 0.0), MAX_FOR_MINUTES))
        if for_minutes and cond_type in STABLE_CONDITION_TYPES:
            params["for_minutes"] = for_minutes
        return cls(
            type=cond_type,
            params=params,
            group=min(group, MAX_CONDITION_GROUPS - 1),
            negate=_to_bool(data.get("negate"), False),
        )


@dataclass(slots=True)
class Rule:
    """Automation rule: conditions, and the actions sent when it wins."""

    id: str
    name: str
    project_id: str
    enabled: bool = True
    priority: int = 10
    # Operator BETWEEN condition groups ("and"/"or"). With a single group it
    # is unused: the group's own operator (group_operators[0]) applies.
    condition_operator: str = "and"
    conditions: list[Condition] = field(default_factory=list)
    # Scenarios of the project this rule belongs to (None = all of them).
    # Within a member scenario the rule can still be switched off via
    # Scenario.rules_disabled. Both are ignored by a safety rule and by an
    # independent one.
    scenario_ids: list[str] | None = None
    # Independent of the scenario: applies whatever the active one, and comes
    # before the rules that depend on it
    independent: bool = False
    # Operator INSIDE each condition group ("and"/"or"), one per group.
    # None = a single group using condition_operator (pre-groups behaviour).
    group_operators: list[str] | None = None
    # Safety rule: evaluated in every scenario, also while the automation or
    # the project is disabled (only its own enabled flag stops it).
    safety: bool = False
    # "Do nothing": when the rule wins, nothing is done and the lower rules
    # are ignored. Never a safety rule.
    no_action: bool = False
    # Safety rule with manual re-arm: the targets it took over stay held after
    # its conditions stop matching, until someone re-arms them.
    manual_rearm: bool = False
    # Sent to each of their entities, in order, when the rule starts to win it
    actions: list[Action] = field(default_factory=list)
    # Entities a "do nothing" rule leaves alone
    hold_ids: list[str] = field(default_factory=list)
    # Notifications when the rule starts and/or stops acting (see parse_rule_notify)
    notify: list[dict[str, Any]] = field(default_factory=list)

    @property
    def order(self) -> tuple[bool, int, str]:
        """Sort key: the first rule wins (independent ones, priority, then id)."""
        return (not self.independent, -self.priority, self.id)

    @property
    def target_ids(self) -> list[str]:
        """Entities the rule applies to."""
        if self.no_action:
            return list(self.hold_ids)
        return list(dict.fromkeys(e for action in self.actions for e in action.entity_ids))

    def effective_group_operators(self) -> list[str]:
        """Operators per group, falling back to the single-group form."""
        return list(self.group_operators or [self.condition_operator])

    def condition_groups(self) -> list[tuple[str, list[Condition]]]:
        """Return (operator, conditions) per group, empty groups skipped."""
        operators = self.effective_group_operators()
        count = len(operators)
        for cond in self.conditions:
            count = max(count, cond.group + 1)
        groups: list[tuple[str, list[Condition]]] = []
        for index in range(count):
            members = [c for c in self.conditions if c.group == index]
            if not members:
                continue
            op = operators[index] if index < len(operators) else "and"
            groups.append((op, members))
        return groups

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "project_id": self.project_id,
            "enabled": self.enabled,
            "priority": self.priority,
            "condition_operator": self.condition_operator,
            "conditions": [c.to_dict() for c in self.conditions],
            "scenario_ids": self.scenario_ids,
            "independent": self.independent,
            "group_operators": self.effective_group_operators(),
            "safety": self.safety,
            "no_action": self.no_action,
            "manual_rearm": self.manual_rearm,
            "actions": [action.to_dict() for action in self.actions],
            "hold_ids": self.hold_ids,
            "notify": self.notify,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Rule:
        """Create from dictionary."""
        conditions: list[Condition] = []
        dropped = 0
        raw_conditions = data.get("conditions")
        for c in raw_conditions if isinstance(raw_conditions, list) else []:
            try:
                conditions.append(Condition.from_dict(c))
            except (ValueError, KeyError) as err:
                dropped += 1
                _LOGGER.warning("Skipping invalid condition in rule '%s': %s", data.get("name", "?"), err)
        operator = data.get("condition_operator", "and")
        if operator not in ("and", "or"):
            operator = "and"
        raw_groups = data.get("group_operators")
        if isinstance(raw_groups, list) and raw_groups:
            group_operators = [
                op if op in ("and", "or") else "and"
                for op in raw_groups[:MAX_CONDITION_GROUPS]
            ]
        else:
            # Before condition groups: one group using the rule's operator.
            group_operators = [operator]
        enabled = _to_bool(data.get("enabled"), True)
        if enabled and dropped:
            # Without the dropped condition(s) the rule would match more
            # often than configured -- always, when none is left. Keep it
            # (the user can fix it) but disabled. A rule configured without
            # conditions is not concerned (dropped == 0).
            _LOGGER.warning(
                "Rule '%s' had %d invalid condition(s) and was disabled",
                data.get("name", "?"), dropped,
            )
            enabled = False
        try:
            actions = parse_actions(data.get("actions"))
            hold_ids = parse_entity_ids(data.get("hold_ids"))
        except ValueError as err:
            # Never send a part of what was configured
            _LOGGER.warning(
                "Rule '%s' has invalid actions and was disabled: %s", data.get("name", "?"), err
            )
            actions, hold_ids = [], []
            enabled = False
        # Missing or not a list (never split a string): every scenario
        raw_scenarios = data.get("scenario_ids")
        scenario_ids = _str_list(raw_scenarios) if isinstance(raw_scenarios, list) else None
        no_action = _to_bool(data.get("no_action"), False)
        safety = _to_bool(data.get("safety"), False) and not no_action
        return cls(
            id=data["id"],
            name=data["name"],
            project_id=_required_id(data, "project_id"),
            enabled=enabled,
            priority=_to_int(data.get("priority"), 10, lo=-MAX_PRIORITY, hi=MAX_PRIORITY),
            condition_operator=operator,
            conditions=conditions,
            scenario_ids=scenario_ids,
            independent=_to_bool(data.get("independent"), False),
            group_operators=group_operators,
            safety=safety,
            no_action=no_action,
            manual_rearm=_to_bool(data.get("manual_rearm"), False) and safety,
            actions=actions,
            hold_ids=hold_ids,
            notify=parse_rule_notify(data.get("notify")),
        )


@dataclass(slots=True)
class Scenario:
    """Automation scenario/mode of a project."""

    id: str
    name: str
    project_id: str
    icon: str = "mdi:home"
    rules_disabled: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "project_id": self.project_id,
            "icon": self.icon,
            "rules_disabled": self.rules_disabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Scenario:
        """Create from dictionary."""
        return cls(
            id=data["id"],
            name=_required_name(data),
            project_id=_required_id(data, "project_id"),
            icon=data.get("icon", "mdi:home"),
            rules_disabled=_str_list(data.get("rules_disabled")),
        )


@dataclass(slots=True)
class Project:
    """Independent set of scenarios and rules, with the targets of its rules.

    The id never changes: the Home Assistant entities are built on it, so
    renaming a project keeps them.
    """

    id: str
    name: str
    icon: str = DEFAULT_PROJECT_ICON
    # Off: only the safety rules of the project are evaluated
    enabled: bool = True
    # The only active scenario (kept here: there can never be two)
    active_scenario_id: str | None = None
    # "auto": the scenario is chosen by scenario_selection (first entry whose
    # conditions are met), else default_scenario_id (None: left as it is).
    scenario_mode: str = SCENARIO_MODE_MANUAL
    scenario_selection: list[ScenarioChoice] = field(default_factory=list)
    default_scenario_id: str | None = None
    # Notification when the active scenario changes (see parse_project_notify)
    notify: dict[str, Any] | None = None
    # Pause after a manual change, instead of the settings (see
    # parse_manual_pause); None: the settings apply
    manual_pause: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "icon": self.icon,
            "enabled": self.enabled,
            "active_scenario_id": self.active_scenario_id,
            "scenario_mode": self.scenario_mode,
            "scenario_selection": [c.to_dict() for c in self.scenario_selection],
            "default_scenario_id": self.default_scenario_id,
            "notify": self.notify,
            "manual_pause": self.manual_pause,
        }

    def selection_rules(self) -> list[Rule]:
        """Entries of the automatic selection, as rules the engine evaluates."""
        return [choice.as_rule(self.id, idx) for idx, choice in enumerate(self.scenario_selection)]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Project:
        """Create from dictionary."""
        active = data.get("active_scenario_id")
        name = _required_name(data)
        mode = data.get("scenario_mode")
        selection: list[ScenarioChoice] = []
        raw_selection = data.get("scenario_selection")
        for raw in raw_selection[:MAX_SCENARIO_CHOICES] if isinstance(raw_selection, list) else []:
            try:
                selection.append(ScenarioChoice.from_dict(raw))
            except (ValueError, KeyError, TypeError) as err:
                # Never kept partially: it would select its scenario too often
                _LOGGER.warning("Project '%s': scenario selection entry skipped: %s", name, err)
        return cls(
            id=_required_id(data, "id"),
            name=name,
            icon=data.get("icon") or DEFAULT_PROJECT_ICON,
            enabled=_to_bool(data.get("enabled"), True),
            active_scenario_id=active if isinstance(active, str) and active else None,
            scenario_mode=mode if mode in SCENARIO_MODES else SCENARIO_MODE_MANUAL,
            scenario_selection=selection,
            default_scenario_id=_entity_id(data.get("default_scenario_id")),
            notify=parse_project_notify(data.get("notify")),
            manual_pause=parse_manual_pause(data.get("manual_pause")),
        )


@dataclass(slots=True)
class ScenarioChoice:
    """Entry of the automatic scenario selection of a project."""

    scenario_id: str
    conditions: list[Condition] = field(default_factory=list)
    condition_operator: str = "and"
    group_operators: list[str] = field(default_factory=lambda: ["and"])

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "scenario_id": self.scenario_id,
            "condition_operator": self.condition_operator,
            "group_operators": list(self.group_operators),
            "conditions": [c.to_dict() for c in self.conditions],
        }

    def as_rule(self, project_id: str, index: int) -> Rule:
        """Rule evaluated by the engine (its id keys the stability durations)."""
        return Rule(
            id=selection_rule_id(project_id, index),
            name=f"{project_id} #{index + 1}",
            project_id=project_id,
            condition_operator=self.condition_operator,
            conditions=self.conditions,
            group_operators=list(self.group_operators),
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScenarioChoice:
        """Create from dictionary (ValueError when an entry is unusable)."""
        if not isinstance(data, dict):
            raise ValueError(f"entry must be a dict, got {type(data).__name__}")
        raw_conditions = data.get("conditions") or []
        if not isinstance(raw_conditions, list):
            raise ValueError("conditions must be a list")
        conditions = [Condition.from_dict(c) for c in raw_conditions]
        operator = data.get("condition_operator", "and")
        if operator not in ("and", "or"):
            operator = "and"
        raw_groups = data.get("group_operators")
        if isinstance(raw_groups, list) and raw_groups:
            groups = [op if op in ("and", "or") else "and" for op in raw_groups[:MAX_CONDITION_GROUPS]]
        else:
            groups = [operator]
        return cls(
            scenario_id=_required_id(data, "scenario_id"),
            conditions=conditions,
            condition_operator=operator,
            group_operators=groups,
        )


def selection_rule_id(project_id: str, index: int) -> str:
    """Id of an automatic selection entry (never a rule id: rule ids have no '@')."""
    return f"@sel:{project_id}:{index}"


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

def _text(value: Any) -> str:
    """Notification text (title, message): trimmed string, at most MAX_NOTIFY_TEXT."""
    return value.strip()[:MAX_NOTIFY_TEXT] if isinstance(value, str) else ""


def parse_rule_notify(value: Any) -> list[dict[str, Any]]:
    """Notifications of a rule, each with its own channels and texts.

    [{"channels": [channel ids], "on_start": bool, "on_end": bool,
      "on_change": bool, "on_resume": bool, "start_delay": int, "title": str,
      "message": str, "message_end": str, "message_change": str,
      "message_resume": str}];
    empty texts use the default ones. start_delay (minutes, 0: right away):
    the start is notified only if the rule still acts after it; the end is
    always notified right away. on_change: a target was changed outside the
    rule; on_resume: the rule takes it back (see target_notify). One without
    a channel or a moment is dropped. A single mapping, the former format,
    is read as a list of one.
    """
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return []
    result = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        channels = _str_list(raw.get("channels"))
        on_start = _to_bool(raw.get("on_start"), True)
        on_end = _to_bool(raw.get("on_end"), False)
        on_change = _to_bool(raw.get("on_change"), False)
        on_resume = _to_bool(raw.get("on_resume"), False)
        if not channels or not (on_start or on_end or on_change or on_resume):
            continue
        message, message_end = _text(raw.get("message")), _text(raw.get("message_end"))
        if not on_start and message_end:
            # Only sent at the end: a single message
            message, message_end = message_end, ""
        result.append({
            "channels": channels,
            "on_start": on_start,
            "on_end": on_end,
            "start_delay": _to_int(raw.get("start_delay"), 0, lo=0, hi=NOTIFY_DELAY_MAX) if on_start else 0,
            "title": _text(raw.get("title")),
            "message": message,
            "message_end": message_end,
            "on_change": on_change,
            "on_resume": on_resume,
            "message_change": _text(raw.get("message_change")) if on_change else "",
            "message_resume": _text(raw.get("message_resume")) if on_resume else "",
        })
    return result[:MAX_RULE_NOTIFICATIONS]


def parse_manual_pause(value: Any) -> dict[str, Any] | None:
    """Change outside the rule for a project, None to follow the settings."""
    if not isinstance(value, dict) or pause_mode(value.get("mode")) not in PAUSE_MODES:
        return None
    minutes = _to_float(value.get("minutes"), None)
    if minutes is not None and math.isfinite(minutes):
        minutes = int(min(max(minutes, PAUSE_MINUTES_MIN), PAUSE_MINUTES_MAX))
    else:
        minutes = None
    return {"mode": pause_mode(value["mode"]), "minutes": minutes}


def parse_project_notify(value: Any) -> dict[str, Any] | None:
    """Notification of a scenario change, None when the project has none."""
    if not isinstance(value, dict):
        return None
    channels = _str_list(value.get("channels"))
    if not channels:
        return None
    return {
        "channels": channels,
        "title": _text(value.get("title")),
        "message": _text(value.get("message")),
    }


def _script_variables(data: dict[str, Any]) -> tuple[str, str]:
    """Names of the variables of a script receiving the title and the message."""
    message_var = data.get("message_var") or "message"
    title_var = data.get("title_var")
    title_var = "title" if title_var is None else title_var
    for var in (message_var, title_var):
        if not isinstance(var, str) or (var and not _VARIABLE.match(var)):
            raise ValueError(f"invalid variable name {var!r}")
    return title_var, message_var


@dataclass(slots=True)
class NotifyChannel:
    """Way of sending a notification, defined once in the settings.

    kind "notify": target is a notify service ("notify.mobile_app_phone");
    kind "entity": targets are notify entities (notify.send_message), target
    being the first one;
    kind "tts": target is a speech engine (tts.speak), heard on the players;
    kind "satellite": target is a voice assistant (assist_satellite.announce);
    kind "script": target is a script, which receives the title and the
    message in the variables named title_var / message_var;
    kind "service": target is any service, called with the data only.

    data is added to the call (variables of a script). Its texts may hold
    {title} and {message}. It never replaces what the kind sets itself.
    The voice kinds only speak the message: the title is not read out.

    A disabled channel sends nothing. It may have no target yet: a project
    was imported without the settings of its channels (see transfer).
    """

    id: str
    name: str
    kind: str
    target: str
    title_var: str = "title"
    message_var: str = "message"
    targets: list[str] = field(default_factory=list)
    players: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    @property
    def complete(self) -> bool:
        """Whether it says where to send (only a disabled channel may not)."""
        return bool(self.target) and (self.kind != NOTIFY_KIND_TTS or bool(self.players))

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "enabled": self.enabled,
            "kind": self.kind,
            "target": self.target,
            "title_var": self.title_var,
            "message_var": self.message_var,
            "targets": self.targets,
            "players": self.players,
            "data": self.data,
        }

    def service_call(
        self, title: str, message: str, extra: dict[str, Any] | None = None
    ) -> tuple[str, str, dict[str, Any]]:
        """(domain, service, data) of the call sending a notification.

        extra: the data of the channel, ready to be sent.
        """
        extra = extra or {}
        if self.kind == NOTIFY_KIND_SCRIPT:
            variables = {**extra, self.message_var: message}
            if self.title_var:
                variables[self.title_var] = title
            return "script", "turn_on", {"entity_id": self.target, "variables": variables}
        if self.kind == NOTIFY_KIND_TTS:
            return "tts", "speak", {
                **extra, "entity_id": self.target,
                "media_player_entity_id": self.players, "message": message,
            }
        if self.kind == NOTIFY_KIND_SATELLITE:
            return "assist_satellite", "announce", {
                **extra, "entity_id": self.target, "message": message,
            }
        domain, _, service = self.target.partition(".")
        if self.kind == NOTIFY_KIND_SERVICE:
            return domain, service, dict(extra)
        data: dict[str, Any] = {**extra, "message": message}
        if title:
            data["title"] = title
        if self.kind == NOTIFY_KIND_ENTITY:
            return "notify", "send_message", {**data, "entity_id": self.targets}
        return domain, service, data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NotifyChannel:
        """Create from dictionary (ValueError when invalid)."""
        if not isinstance(data, dict):
            raise ValueError(f"channel must be a dict, got {type(data).__name__}")
        kind = data.get("kind")
        if not isinstance(kind, str) or kind not in NOTIFY_KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        target = data.get("target")
        target = target.strip().lower() if isinstance(target, str) else ""
        enabled = _to_bool(data.get("enabled"), True)
        expected = NOTIFY_KINDS[kind]
        targets: list[str] = []
        if kind == NOTIFY_KIND_ENTITY:
            # A channel saved by a former version only has its target
            targets = parse_entity_ids(data.get("targets")) or (
                parse_entity_ids([target]) if target else []
            )
            if not targets and enabled:
                raise ValueError("choose at least one entity")
            for entity_id in targets:
                if entity_domain(entity_id) != expected:
                    raise ValueError(f"{entity_id!r} is not a {expected} entity")
            target = targets[0] if targets else ""
        if not target and not enabled:
            pass  # to complete before it can be enabled
        elif expected is None:
            if not is_service(target):
                raise ValueError(f"{target!r} is not a service")
        elif entity_domain(target) != expected or (
            kind == NOTIFY_KIND_NOTIFY and target == "notify.send_message"
        ):
            raise ValueError(f"{target!r} is not a {expected} {'service' if kind == NOTIFY_KIND_NOTIFY else 'entity'}")
        players = parse_entity_ids(data.get("players")) if kind == NOTIFY_KIND_TTS else []
        if kind == NOTIFY_KIND_TTS and not players and enabled:
            raise ValueError("choose at least one media player")
        for player in players:
            if entity_domain(player) != "media_player":
                raise ValueError(f"{player!r} is not a media player")
        title_var, message_var = _script_variables(data)
        return cls(
            id=_required_id(data, "id"),
            name=_required_name(data),
            kind=kind,
            target=target,
            title_var=title_var if kind == NOTIFY_KIND_SCRIPT else "title",
            message_var=message_var if kind == NOTIFY_KIND_SCRIPT else "message",
            targets=targets,
            players=players,
            data=parse_data(data, targets=True),
            enabled=enabled,
        )


def parse_channels(value: Any) -> list[dict[str, Any]]:
    """Validate the notification channels setting (ValueError when invalid)."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_NOTIFY_CHANNELS:
        raise ValueError(f"channels must be a list ({MAX_NOTIFY_CHANNELS} at most)")
    result: list[dict[str, Any]] = []
    for raw in value:
        channel = NotifyChannel.from_dict(raw)
        if any(c["id"] == channel.id for c in result):
            raise ValueError(f"duplicate channel id {channel.id!r}")
        if any(same_name(c["name"], channel.name) for c in result):
            raise ValueError(f"duplicate channel name {channel.name!r}")
        result.append(channel.to_dict())
    return result
