"""Storage manager for Project Rules."""
from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.helpers.json import json_bytes
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .commands import entity_domain, parse_actions, parse_entity_ids
from .const import (
    DEFAULT_PAUSE_MINUTES,
    DEFAULT_PAUSE_MODE,
    DEFAULT_VERIFY_DELAY,
    FORMER_SCENARIOS_KEY,
    HANDLED_RULES_KEY,
    LEGACY_LOG_STORAGE_KEY,
    LEGACY_STORAGE_KEY,
    LOG_RETENTION_DAYS,
    LOG_STORAGE_KEY,
    NOTIFIED_RULES_KEY,
    NOTIFY_SINCE_KEY,
    PAUSE_MINUTES_MAX,
    PAUSE_MINUTES_MIN,
    PAUSE_MODES,
    RULE_SINCE_KEY,
    SAFETY_LATCH_KEY,
    SCENARIO_CHOICE_KEY,
    SCENARIO_SINCE_KEY,
    STORAGE_KEY,
    STORAGE_VERSION,
    VERIFY_DELAY_MAX,
    VERIFY_DELAY_MIN,
    pause_mode,
)
from .ids import convert_ids, keep_former_scenarios
from .independent import mark_independent_rules
from .models import (
    Condition,
    Project,
    Rule,
    Scenario,
    _opt_bool,
    _to_bool,
    _to_float,
    finite_range,
    int_range,
    optional_entity_id,
    parse_channels,
    same_name,
)
from .transfer import channel_stub, merge_channels, replace_channels, used_channels

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# Debounce delay for runtime saves (seconds)
SAVE_DEBOUNCE_DELAY = 2.0

# Required top-level keys for import validation
_REQUIRED_DICT_KEYS = ("projects", "rules", "scenarios")

# Value types of the global settings, checked on import (a hand-edited
# file may hold "false" or "15" as text).
_BOOL_SETTINGS = frozenset({
    "enabled", "logbook_enabled", "update_check_enabled", "verify_enabled",
    "pause_resume_on_match",
})
_FLOAT_SETTINGS = frozenset({"threshold_hysteresis", "verify_delay", "manual_pause_minutes"})

# Accepted values of every global setting: shared by the settings/update
# WebSocket command and the import, so both apply the same bounds.
SETTING_VALIDATORS: dict[str, Any] = {
    "enabled": bool,
    "outdoor_temp_sensor": optional_entity_id,
    "weather_entity": optional_entity_id,
    "workday_sensor": optional_entity_id,
    "threshold_hysteresis": finite_range(0, 5.0),
    "logbook_enabled": bool,
    "update_check_enabled": bool,
    "notification_channels": lambda value: _channels_setting(value),
    # Check the state of the targets after sending (see executor)
    "verify_enabled": bool,
    "verify_delay": int_range(VERIFY_DELAY_MIN, VERIFY_DELAY_MAX),
    "manual_pause_mode": vol.All(pause_mode, vol.In(PAUSE_MODES)),
    "manual_pause_minutes": int_range(PAUSE_MINUTES_MIN, PAUSE_MINUTES_MAX),
    "pause_resume_on_match": bool,
}
# Every global setting: exported with its effective value, restored on import.
GLOBAL_SETTING_KEYS = tuple(SETTING_VALIDATORS)
_SETTING_SCHEMAS = {key: vol.Schema(validator) for key, validator in SETTING_VALIDATORS.items()}


_INVALID = object()


def _channels_setting(value: Any) -> list[dict[str, Any]]:
    """Validator of the notification channels (settings form)."""
    try:
        return parse_channels(value)
    except ValueError as err:
        raise vol.Invalid(str(err)) from err


def _import_channels(value: Any) -> Any:
    """Imported channels: the invalid ones are dropped (and logged)."""
    if not isinstance(value, list):
        return _INVALID
    kept: list[Any] = []
    for raw in value:
        try:
            kept = parse_channels([*kept, raw])
        except ValueError as err:
            _LOGGER.warning("Import: notification channel skipped: %s", err)
    return kept


def _coerce_setting(key: str, value: Any) -> Any:
    """Imported global setting in its proper type, _INVALID if unusable.

    The value is then checked against the same bounds as the settings/update
    WebSocket command. None is passed through (handled by the nullable
    logic of the import).
    """
    if value is None:
        return None
    if key == "notification_channels":
        return _import_channels(value)
    if key in _BOOL_SETTINGS:
        result = _opt_bool(value)
    elif key in _FLOAT_SETTINGS:
        result = _to_float(value, None)
    elif isinstance(value, str):
        # Entity ids / sensors: non-empty text or nothing
        result = value.strip()
        if not result:
            return None
    else:
        return _INVALID
    if result is None:
        return _INVALID
    schema = _SETTING_SCHEMAS.get(key)
    if schema is None:
        return result
    try:
        return schema(result)
    except vol.Invalid:
        return _INVALID


def _coerce_settings(data: dict[str, Any]) -> None:
    """Imported global settings in their proper type (in place).

    Within the bounds of the settings form; unusable values are dropped: the
    local value is then kept, as for a missing key.
    """
    for gkey in GLOBAL_SETTING_KEYS:
        if gkey not in data:
            continue
        coerced = _coerce_setting(gkey, data[gkey])
        if coerced is _INVALID:
            _LOGGER.warning(
                "Import: invalid value %r for setting '%s', keeping the current one",
                data[gkey], gkey,
            )
            data.pop(gkey)
        else:
            data[gkey] = coerced


# Settings where None is a meaningful value ("no sensor configured").
NULLABLE_SETTING_KEYS = frozenset({"outdoor_temp_sensor", "weather_entity", "workday_sensor"})

# Top-level keys of a configuration: everything else in an imported file is
# dropped, and only these are exported.
_CONFIG_TOP_KEYS = frozenset({
    *_REQUIRED_DICT_KEYS, *GLOBAL_SETTING_KEYS,
})


def _normalize_entries(data: dict[str, Any]) -> None:
    """Rules and scenarios of an imported file in their normalised form (in place).

    Keyed by their own id. An entry that cannot be read is refused with the
    whole file (ValueError): left out, it would be lost without a word.
    """
    labels = {"rules": "Rule", "scenarios": "Scenario"}
    _validators: dict[str, type] = {
        "rules": Rule,
        "scenarios": Scenario,
    }
    for section, model_cls in _validators.items():
        valid: dict[str, Any] = {}
        for k, v in data.get(section, {}).items():
            try:
                entry = model_cls.from_dict(v)
                key = entry.id
                if not isinstance(key, str) or not key:
                    raise ValueError("missing id")
                if not str(entry.name or "").strip():
                    raise ValueError("missing name")
                normalised = entry.to_dict()
            except KeyError as err:
                raise ValueError(f"{labels[section]} '{k}': missing {err.args[0]}") from err
            except Exception as err:
                name = v.get("name", k) if isinstance(v, dict) else k
                raise ValueError(f"{labels[section]} '{name}': {err}") from err
            if key != k:
                _LOGGER.warning(
                    "Import: %s entry '%s' stored under its id '%s'", section, k, key
                )
            if key in valid:
                _LOGGER.warning("Import: duplicate %s id '%s', keeping the last", section, key)
            valid[key] = normalised
        data[section] = valid


def has_general_settings(data: dict[str, Any]) -> bool:
    """Whether a file holds the general configuration (a project file has channels only)."""
    return any(key in data for key in GLOBAL_SETTING_KEYS if key != "notification_channels")


def _only_projects(data: dict[str, Any], project_ids: set[str]) -> dict[str, Any]:
    """Imported configuration limited to some projects (a problem in another is ignored)."""
    result = dict(data)
    for section, field in (("projects", "id"), ("rules", "project_id"), ("scenarios", "project_id")):
        entries = data.get(section)
        if isinstance(entries, dict):
            result[section] = {
                key: entry for key, entry in entries.items()
                if isinstance(entry, dict) and entry.get(field) in project_ids
            }
    return result


def _has_invalid_condition(rule_data: dict[str, Any]) -> bool:
    """True when a condition of the rule cannot be loaded (Rule.from_dict drops it)."""
    raw = rule_data.get("conditions")
    for cond in raw if isinstance(raw, list) else []:
        try:
            Condition.from_dict(cond)
        except (ValueError, KeyError):
            return True
    return False


def _normalize_stored_data(data: dict[str, Any]) -> bool:
    """Align the raw stored data with what the models load (in place, idempotent).

    - an enabled rule with a condition that cannot be loaded (non-finite
      param, unknown type...) is stored disabled: without that condition it
      would match more often than configured (always, when none is left).
    Returns True if something changed.
    """
    changed = False
    rules = data.get("rules")
    for rule_id, rule_data in rules.items() if isinstance(rules, dict) else ():
        if not isinstance(rule_data, dict) or not _to_bool(rule_data.get("enabled"), True):
            continue
        if _has_invalid_condition(rule_data):
            _LOGGER.warning(
                "Rule '%s' has invalid condition(s) and was disabled",
                rule_data.get("name", rule_id),
            )
            rule_data["enabled"] = False
            changed = True
    return changed


def _drop_scenario_choices(project_data: dict[str, Any], keep: Callable[[str], bool]) -> None:
    """Remove the automatic selection entries of scenarios that are not kept (in place)."""
    choices = project_data.get("scenario_selection")
    if isinstance(choices, list):
        project_data["scenario_selection"] = [
            c for c in choices if isinstance(c, dict) and keep(c.get("scenario_id", ""))
        ]
    default = project_data.get("default_scenario_id")
    if default is not None and not keep(default):
        project_data["default_scenario_id"] = None


class TargetConflictError(ValueError):
    """An imported target belongs to several projects.

    The message only holds the conflict ("target: project / project"), so the
    panel can show it in the language of the user.
    """


def _convert_declared_targets(data: dict[str, Any], declared: dict[str, list[str]]) -> None:
    """Move the targets into the actions of the rules (in place).

    Before, each project declared its targets, a rule named some of them
    (none: all of them) and had one list of commands per type of target.
    A target without any command cannot be kept: the rule used to win it
    without sending anything. Another rule may win it now.
    """
    for rule_data in data["rules"].values():
        if not isinstance(rule_data, dict) or "actions" in rule_data:
            continue
        own = [
            t for t in (t.strip().lower() for t in declared.get(rule_data.get("project_id"), ()))
            if entity_domain(t) is not None
        ]
        named = rule_data.pop("target_ids", None)
        if named:
            lowered = {t.strip().lower() for t in named if isinstance(t, str)}
            targets = [t for t in own if t in lowered]
        else:
            targets = own if rule_data.get("conditions") else []
        commands = rule_data.pop("commands", None)
        actions: list[dict[str, Any]] = []
        left = set(targets)
        for domain, items in commands.items() if isinstance(commands, dict) else ():
            entity_ids = [t for t in targets if entity_domain(t) == domain]
            if not entity_ids or not isinstance(items, list):
                continue
            for item in items:
                actions.append({**item, "entity_ids": entity_ids})
                left -= set(entity_ids)
        rule_data["actions"] = actions
        rule_data["hold_ids"] = targets if _to_bool(rule_data.get("no_action"), False) else []
        if left and not rule_data["hold_ids"]:
            _LOGGER.warning(
                "Rule '%s' had no command for %s: it no longer applies to them",
                rule_data.get("name", "?"), ", ".join(sorted(left)),
            )


def _declared_targets(projects: dict[str, Any]) -> dict[str, list[str]]:
    """Targets declared by the projects of an older export (removed from them)."""
    result: dict[str, list[str]] = {}
    for key, raw in projects.items():
        if isinstance(raw, dict) and "target_ids" in raw:
            targets = raw.pop("target_ids")
            if not isinstance(targets, list) or not all(isinstance(t, str) for t in targets):
                raise ValueError(f"Project '{key}': target_ids must be a list of ids")
            result[raw.get("id", key)] = targets
    return result


async def _async_take_over_legacy(
    store: Store[dict[str, Any]], legacy: Store[dict[str, Any]]
) -> dict[str, Any] | None:
    """Data stored under a key of the former "rules" domain, saved under the new key.

    Read only while the new store is empty. The old file is left in place:
    going back to the old version keeps it.
    """
    data = await legacy.async_load()
    if data is not None:
        await store.async_save(data)
        _LOGGER.info("Data taken over from the former storage file %s", legacy.key)
    return data


class RulesStorage:
    """Manage persistent storage for Project Rules."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize storage."""
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY
        )
        self._legacy_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, LEGACY_STORAGE_KEY
        )
        self._data: dict[str, Any] = {}
        self._save_lock = asyncio.Lock()
        # Deserialization cache
        self._cache_projects: dict[str, Project] | None = None
        self._cache_rules: dict[str, Rule] | None = None
        self._cache_scenarios: dict[str, Scenario] | None = None
        # Targets of the rules, and the rules they were computed from
        self._cache_targets: tuple[dict[str, Rule], dict[str, str]] | None = None

    def _setting(self, key: str, default: Any) -> Any:
        """Return a global setting, falling back to default when unset or None.

        A key present with value None (e.g. from an older import) must not
        leak None into the coordinator/engine, which compare these numerically.
        """
        value = self._data.get(key)
        return default if value is None else value

    def _entity_setting(self, key: str) -> str | None:
        """Return an optional entity id setting (None when unset/invalid)."""
        value = self._data.get(key)
        return value if isinstance(value, str) and value else None

    def _invalidate_cache(self) -> None:
        """Invalidate all deserialization caches."""
        self._cache_projects = None
        self._cache_rules = None
        self._cache_scenarios = None

    async def async_load(self) -> None:
        """Load data from storage."""
        data = await self._store.async_load()
        if data is None:
            data = await _async_take_over_legacy(self._store, self._legacy_store)
        if data is None:
            self._data = {
                "projects": {},
                "rules": {},
                "scenarios": {},
                # Nothing to wait for (see CommandExecutor.restore)
                HANDLED_RULES_KEY: {},
            }
        else:
            self._data = data
            self._convert_older_data()
            # Both run: no short-circuit
            changed = [
                # First: everything below may read the ids
                convert_ids(self._data),
                self._complete_rule_scenarios(),
                # Before the rules are normalised: they all have the key then
                mark_independent_rules(self._data),
                _normalize_stored_data(self._data),
            ]
            if any(changed):
                self.schedule_save()
        self._invalidate_cache()

    def _convert_older_data(self) -> None:
        """Convert a store of an earlier development version.

        Other rules may win afterwards, and projects in test mode never sent
        anything: the handled rules are dropped, so that the first winners
        send nothing (see CommandExecutor.restore).
        """
        # Projects used to have a test mode
        test_modes = [
            project_data.pop("test_mode")
            for project_data in self._data.get("projects", {}).values()
            if "test_mode" in project_data
        ]
        # Projects used to declare their targets
        declared = self._data.pop("targets", None)
        if declared is not None:
            targets: dict[str, list[str]] = {}
            for target_id, project_id in declared.items():
                targets.setdefault(project_id, []).append(target_id)
            _convert_declared_targets(self._data, targets)
            _LOGGER.warning("Targets moved into the actions of the rules: check them")
        if declared is not None or any(test_modes):
            self._data.pop(HANDLED_RULES_KEY, None)
        if declared is not None or test_modes:
            self.schedule_save()

    def _complete_rule_scenarios(self) -> bool:
        """Give every rule an explicit scenario list (all those of its project by default).

        Returns True if a rule was changed.
        """
        changed = False
        for rule_data in self._data.get("rules", {}).values():
            if not isinstance(rule_data.get("scenario_ids"), list):
                rule_data["scenario_ids"] = [
                    sid for sid, data in self._data.get("scenarios", {}).items()
                    if data.get("project_id") == rule_data.get("project_id")
                ]
                changed = True
        return changed

    async def async_save(self) -> None:
        """Save data to storage.

        Uses the same lock as debounced saves to prevent concurrent writes.
        """
        # Store.async_save supersedes any pending async_delay_save.
        async with self._save_lock:
            await self._store.async_save(self._data)

    def _load_section(self, section: str, model_cls: Any) -> dict[str, Any]:
        """Deserialize one section, skipping (and logging) corrupted entries.

        A single bad entry (e.g. a missing id) must not make the whole section -- and every caller -- raise.
        """
        raw = self._data.get(section)
        result: dict[str, Any] = {}
        if not isinstance(raw, dict):
            return result
        for key, value in raw.items():
            try:
                result[key] = model_cls.from_dict(value)
            except Exception as err:  # noqa: BLE001
                _LOGGER.error("Ignoring corrupted %s entry '%s' in storage: %s", section, key, err)
        return result

    @property
    def rules(self) -> dict[str, Rule]:
        """Get all rules (cached)."""
        if self._cache_rules is None:
            self._cache_rules = self._load_section("rules", Rule)
        return self._cache_rules

    @property
    def former_scenario_ids(self) -> dict[str, str]:
        """Scenario ids saved before they held their project -> current id."""
        stored = self._data.get(FORMER_SCENARIOS_KEY)
        return stored if isinstance(stored, dict) else {}

    @property
    def scenarios(self) -> dict[str, Scenario]:
        """Get all scenarios (cached)."""
        if self._cache_scenarios is None:
            self._cache_scenarios = self._load_section("scenarios", Scenario)
        return self._cache_scenarios

    @property
    def projects(self) -> dict[str, Project]:
        """Get all projects (cached)."""
        if self._cache_projects is None:
            self._cache_projects = self._load_section("projects", Project)
        return self._cache_projects

    @property
    def targets(self) -> dict[str, str]:
        """Targets of the rules: target id -> project id.

        Computed from the rules (disabled ones included: enabling one never
        creates a conflict). Saving a rule refuses a target of another
        project; in a damaged store the first rule keeps it.
        """
        rules = self.rules
        if self._cache_targets is None or self._cache_targets[0] is not rules:
            targets: dict[str, str] = {}
            for rule in rules.values():
                for target_id in rule.target_ids:
                    targets.setdefault(target_id, rule.project_id)
            self._cache_targets = (rules, targets)
        return self._cache_targets[1]

    @property
    def target_ids(self) -> list[str]:
        """Every target of an existing project (sorted)."""
        return sorted(tid for tid, pid in self.targets.items() if pid in self.projects)

    def targets_of(self, project_id: str) -> list[str]:
        """Targets of a project (sorted)."""
        return sorted(tid for tid, pid in self.targets.items() if pid == project_id)

    def rules_of(self, project_id: str) -> dict[str, Rule]:
        """Rules of a project."""
        return {rid: r for rid, r in self.rules.items() if r.project_id == project_id}

    def scenarios_of(self, project_id: str) -> dict[str, Scenario]:
        """Scenarios of a project."""
        return {sid: s for sid, s in self.scenarios.items() if s.project_id == project_id}

    def active_scenario_of(self, project_id: str) -> str | None:
        """Active scenario id of a project.

        An unknown one resolves to the first scenario of the project (None
        without any, which only a damaged store can have).
        """
        project = self.projects.get(project_id)
        if project is None:
            return None
        scenarios = self.scenarios_of(project_id)
        if project.active_scenario_id in scenarios:
            return project.active_scenario_id
        return next(iter(scenarios), None)

    @property
    def outdoor_temp_sensor(self) -> str | None:
        """Get outdoor temperature sensor entity ID."""
        return self._data.get("outdoor_temp_sensor")

    @outdoor_temp_sensor.setter
    def outdoor_temp_sensor(self, value: str | None) -> None:
        """Set outdoor temperature sensor entity ID."""
        self._data["outdoor_temp_sensor"] = value

    @property
    def weather_entity(self) -> str | None:
        """Get weather entity ID."""
        return self._data.get("weather_entity")

    @weather_entity.setter
    def weather_entity(self, value: str | None) -> None:
        """Set weather entity ID."""
        self._data["weather_entity"] = value

    @property
    def threshold_hysteresis(self) -> float:
        """Get deadband for temperature_above/below conditions."""
        return self._setting("threshold_hysteresis", 0.5)

    @threshold_hysteresis.setter
    def threshold_hysteresis(self, value: float) -> None:
        """Set deadband for temperature_above/below conditions."""
        self._data["threshold_hysteresis"] = float(value)

    @property
    def enabled(self) -> bool:
        """Get global automation enabled state."""
        return self._setting("enabled", True)

    @enabled.setter
    def enabled(self, value: bool) -> None:
        """Set global automation enabled state."""
        self._data["enabled"] = bool(value)

    @property
    def workday_sensor(self) -> str | None:
        """Get workday binary sensor entity ID."""
        return self._data.get("workday_sensor")

    @workday_sensor.setter
    def workday_sensor(self, value: str | None) -> None:
        """Set workday binary sensor entity ID."""
        self._data["workday_sensor"] = value

    @property
    def logbook_enabled(self) -> bool:
        """Get whether to write HA logbook entries for rule events."""
        return self._setting("logbook_enabled", True)

    @logbook_enabled.setter
    def logbook_enabled(self, value: bool) -> None:
        """Set whether to write HA logbook entries for rule events."""
        self._data["logbook_enabled"] = bool(value)

    @property
    def notification_channels(self) -> list[dict[str, Any]]:
        """Notification channels (normalised dicts, see NotifyChannel)."""
        value = self._data.get("notification_channels")
        return copy.deepcopy(value) if isinstance(value, list) else []

    @notification_channels.setter
    def notification_channels(self, value: list[dict[str, Any]] | None) -> None:
        """Set the notification channels (ValueError when invalid)."""
        self._data["notification_channels"] = parse_channels(value)

    def selection_rules(self) -> list[Rule]:
        """Automatic scenario selection entries of every project, as rules."""
        return [rule for project in self.projects.values() for rule in project.selection_rules()]

    @property
    def verify_enabled(self) -> bool:
        """Whether the state of a target is checked after sending."""
        return self._setting("verify_enabled", True)

    @verify_enabled.setter
    def verify_enabled(self, value: bool) -> None:
        self._data["verify_enabled"] = bool(value)

    @property
    def verify_delay(self) -> int:
        """Seconds between the last command and the check of the state."""
        return self._setting("verify_delay", DEFAULT_VERIFY_DELAY)

    @verify_delay.setter
    def verify_delay(self, value: int) -> None:
        self._data["verify_delay"] = int(value)

    @property
    def manual_pause_mode(self) -> str:
        """What a change of a target outside its rule does (see PAUSE_MODES)."""
        return pause_mode(self._setting("manual_pause_mode", DEFAULT_PAUSE_MODE))

    @manual_pause_mode.setter
    def manual_pause_mode(self, value: str) -> None:
        self._data["manual_pause_mode"] = value

    @property
    def manual_pause_minutes(self) -> int:
        """Length of the pause after a manual change (minutes)."""
        return self._setting("manual_pause_minutes", DEFAULT_PAUSE_MINUTES)

    @manual_pause_minutes.setter
    def manual_pause_minutes(self, value: int) -> None:
        self._data["manual_pause_minutes"] = int(value)

    @property
    def pause_resume_on_match(self) -> bool:
        """Whether a pause ends when the target is back to the expected state."""
        return self._setting("pause_resume_on_match", True)

    @pause_resume_on_match.setter
    def pause_resume_on_match(self, value: bool) -> None:
        self._data["pause_resume_on_match"] = bool(value)

    @property
    def update_check_enabled(self) -> bool:
        """Get whether the panel may query GitHub for the latest release."""
        return self._setting("update_check_enabled", True)

    @update_check_enabled.setter
    def update_check_enabled(self, value: bool) -> None:
        """Set whether the panel may query GitHub for the latest release."""
        self._data["update_check_enabled"] = bool(value)

    @staticmethod
    def _disable_if_no_scenario(rule_data: dict[str, Any]) -> None:
        """Disable a rule whose last scenario was removed.

        A rule left without any scenario is switched off (and logged) rather
        than kept dangling. A safety or independent rule does not depend on
        scenarios.
        """
        if rule_data.get("safety") or rule_data.get("independent"):
            return
        ids = rule_data.get("scenario_ids")
        if not isinstance(ids, list) or ids:
            return
        if rule_data.get("enabled", True):
            _LOGGER.warning(
                "Rule '%s' has no scenario left and was disabled",
                rule_data.get("name", rule_data.get("id", "?")),
            )
        rule_data["enabled"] = False

    async def async_add_project(self, project: Project, scenario: Scenario) -> None:
        """Add a project with its first scenario, active."""
        project.active_scenario_id = scenario.id
        self._data.setdefault("projects", {})[project.id] = project.to_dict()
        self._data.setdefault("scenarios", {})[scenario.id] = scenario.to_dict()
        self._cache_projects = None
        self._cache_scenarios = None
        await self.async_save()

    async def async_update_project(self, project: Project) -> None:
        """Update a project (name, icon, enabled, active scenario)."""
        self._data["projects"][project.id] = project.to_dict()
        self._cache_projects = None
        await self.async_save()

    async def async_remove_project(self, project_id: str) -> None:
        """Remove a project with its rules (so its targets) and scenarios."""
        if self._data.get("projects", {}).pop(project_id, None) is None:
            return
        self.forget_scenario_choice(project_id)
        for section in ("rules", "scenarios"):
            self._data[section] = {
                key: value for key, value in self._data.get(section, {}).items()
                if value.get("project_id") != project_id
            }
        self._invalidate_cache()
        await self.async_save()

    def forget_scenario_choice(self, project_id: str) -> None:
        """The automatic selection of a project chooses again at the next update."""
        choices = self._data.get(SCENARIO_CHOICE_KEY)
        if isinstance(choices, dict) and choices.pop(project_id, None) is not None:
            self.schedule_save()

    def set_active_scenario(self, scenario_id: str) -> None:
        """Make a scenario the active one of its project (debounced save)."""
        project_id = self.scenarios[scenario_id].project_id
        self._data["projects"][project_id]["active_scenario_id"] = scenario_id
        self._cache_projects = None
        self.schedule_save()

    async def async_activate_scenario(self, scenario_id: str) -> None:
        """Make a scenario the active one of its project."""
        project_id = self.scenarios[scenario_id].project_id
        self._data["projects"][project_id]["active_scenario_id"] = scenario_id
        self._cache_projects = None
        await self.async_save()

    async def async_set_project_enabled(self, project_id: str, enabled: bool) -> None:
        """Switch the rules of a project on or off (except safety rules)."""
        if project_id not in self.projects:
            return
        self._data["projects"][project_id]["enabled"] = enabled
        self._cache_projects = None
        await self.async_save()

    async def async_add_rule(self, rule: Rule, *, save: bool = True) -> None:
        """Add or update a rule."""
        if "rules" not in self._data:
            self._data["rules"] = {}
        self._data["rules"][rule.id] = rule.to_dict()
        self._cache_rules = None
        if rule.independent:
            self._enable_in_scenarios(rule.id)
        if save:
            await self.async_save()

    async def async_remove_rule(self, rule_id: str) -> None:
        """Remove a rule and clean up scenario references."""
        if rule_id in self._data.get("rules", {}):
            del self._data["rules"][rule_id]
            self._cache_rules = None
            self._enable_in_scenarios(rule_id)
            await self.async_save()

    def _enable_in_scenarios(self, rule_id: str) -> None:
        """Forget the scenarios where a rule was switched off."""
        for scenario_data in self._data.get("scenarios", {}).values():
            disabled = scenario_data.get("rules_disabled", [])
            if rule_id in disabled:
                disabled.remove(rule_id)
                self._cache_scenarios = None

    async def async_rename_rule(self, old_id: str, new_id: str, *, save: bool = True) -> bool:
        """Move a rule to a new id, keeping its position and references.

        Scenario rules_disabled entries follow the new id. Returns False
        (nothing changed) when old_id is unknown or new_id is already taken.
        """
        rules = self._data.get("rules", {})
        if old_id not in rules or old_id == new_id or new_id in rules:
            return False
        # Rebuild the dict so the rule keeps its place in the order
        self._data["rules"] = {
            (new_id if key == old_id else key): value for key, value in rules.items()
        }
        self._data["rules"][new_id]["id"] = new_id
        for scenario_data in self._data.get("scenarios", {}).values():
            disabled = scenario_data.get("rules_disabled")
            if isinstance(disabled, list) and old_id in disabled:
                scenario_data["rules_disabled"] = [
                    new_id if rid == old_id else rid for rid in disabled
                ]
        self._cache_rules = None
        self._cache_scenarios = None
        if save:
            await self.async_save()
        return True

    def rule_order(self, project_id: str) -> list[str]:
        """Rule ids of a project, highest priority first (ties by id), as evaluated."""
        rules = {
            rid: data for rid, data in self._data.get("rules", {}).items()
            if data.get("project_id") == project_id
        }

        def key(rid: str) -> tuple[bool, float, str]:
            try:
                prio = float(rules[rid].get("priority") or 0)
            except (TypeError, ValueError):
                prio = 0.0
            return (not rules[rid].get("independent"), -prio, rid)

        return sorted(rules, key=key)

    def renumber_priorities(self, ordered_ids: list[str]) -> None:
        """Give priorities from the list order (one project): first = highest.

        The rules independent of the scenario always come first.
        """
        rules = self._data.get("rules", {})
        ordered_ids = sorted(ordered_ids, key=lambda rid: not rules[rid].get("independent"))
        total = len(ordered_ids)
        for idx, rid in enumerate(ordered_ids):
            rules[rid]["priority"] = (total - idx) * 10
        self._cache_rules = None

    async def async_duplicate_rule(self, rule_id: str, new_id: str, name: str) -> bool:
        """Copy a rule right below the original, active.

        The copy keeps every setting (conditions, actions, scenarios, safety)
        and is switched off in the same scenarios as the original. Returns
        False when rule_id is unknown or new_id is already taken.
        """
        rules = self._data.get("rules", {})
        if rule_id not in rules or new_id in rules:
            return False
        order = self.rule_order(rules[rule_id]["project_id"])
        copy_data = copy.deepcopy(rules[rule_id])
        copy_data.update({"id": new_id, "name": name, "enabled": True})
        rules[new_id] = copy_data
        order.insert(order.index(rule_id) + 1, new_id)
        self.renumber_priorities(order)
        for scenario_data in self._data.get("scenarios", {}).values():
            disabled = scenario_data.get("rules_disabled")
            if isinstance(disabled, list) and rule_id in disabled and new_id not in disabled:
                disabled.append(new_id)
        self._cache_scenarios = None
        await self.async_save()
        return True

    async def async_add_scenario(self, scenario: Scenario, *, save: bool = True) -> None:
        """Add or update a scenario.

        A new scenario is added to the scenario list of every rule of its
        project (deselect them per rule).
        """
        if "scenarios" not in self._data:
            self._data["scenarios"] = {}
        is_new = scenario.id not in self._data["scenarios"]
        self._data["scenarios"][scenario.id] = scenario.to_dict()
        self._cache_scenarios = None
        if is_new:
            for rule_data in self._data.get("rules", {}).values():
                ids = rule_data.get("scenario_ids")
                if rule_data.get("project_id") != scenario.project_id:
                    continue
                if isinstance(ids, list) and scenario.id not in ids:
                    ids.append(scenario.id)
            self._cache_rules = None
        if save:
            await self.async_save()

    async def async_remove_scenario(self, scenario_id: str) -> None:
        """Remove a scenario (never the active one: the caller checked it)."""
        if scenario_id in self._data.get("scenarios", {}):
            del self._data["scenarios"][scenario_id]
            self._cache_scenarios = None
            for project_data in self._data.get("projects", {}).values():
                _drop_scenario_choices(project_data, lambda sid: sid != scenario_id)
            self._cache_projects = None
            for rule_data in self._data.get("rules", {}).values():
                ids = rule_data.get("scenario_ids")
                if isinstance(ids, list) and scenario_id in ids:
                    ids.remove(scenario_id)
                    self._disable_if_no_scenario(rule_data)
            self._cache_rules = None
            await self.async_save()

    def get_raw_data(self) -> dict[str, Any]:
        """Get raw data (deep copy to prevent race conditions)."""
        return copy.deepcopy(self._data)

    def get_export_data(
        self, project_ids: list[str] | None = None, *, general: bool = True
    ) -> dict[str, Any]:
        """Configuration for a backup: complete, or some projects only.

        project_ids: projects to export (None: all; KeyError when unknown).
        Without the general configuration, the channels used by the projects
        only have a name and a type.

        Unlike the raw store, every global setting is written with its
        effective value (defaults included) and every entry in its full
        normalised form, so a restore reproduces exactly what is in use
        even when a setting was never saved or a field added later.

        Runtime state (safety latches, handled rules) is not exported.
        """
        chosen = set(self.projects if project_ids is None else project_ids)
        for project_id in chosen - set(self.projects):
            raise KeyError(project_id)
        data: dict[str, Any] = {}
        if general:
            for key in GLOBAL_SETTING_KEYS:
                data[key] = getattr(self, key)
        if project_ids is not None and not chosen:
            # No section: importing this file never removes the projects
            return data
        data["projects"] = {
            key: {**project.to_dict(), "active_scenario_id": self.active_scenario_of(key)}
            for key, project in self.projects.items() if key in chosen
        }
        for section, entries in (("rules", self.rules), ("scenarios", self.scenarios)):
            data[section] = {
                key: entry.to_dict() for key, entry in entries.items()
                if entry.project_id in chosen
            }
        if not general:
            used = used_channels(data["rules"].values(), data["projects"].values())
            data["notification_channels"] = [
                channel_stub(c) for c in self.notification_channels if c["id"] in used
            ]
        return data

    async def async_import_data(
        self, data: dict[str, Any], on_replaced: Callable[[], None] | None = None
    ) -> None:
        """Replace the whole configuration by the one of a file.

        Raises ValueError (TargetConflictError when two projects claim the
        same target) and leaves the current configuration untouched.

        on_replaced is called as soon as the configuration is replaced,
        before any await: no evaluation can run in between.
        """
        # Refuse files that are not a Project Rules export (with projects): any YAML
        # mapping (e.g. secrets.yaml) or a file without projects would
        # silently replace the whole configuration with empty sections.
        if isinstance(data, dict) and "projects" not in data:
            raise ValueError("Import data is not a Project Rules configuration (no 'projects' found)")
        data = self._parse_import(data)
        if not has_general_settings(data):
            # File of some projects: its channels only have a name and a type
            self._import_channels(data, data, update=False)

        # Preserve global settings not present in import data
        for gkey in GLOBAL_SETTING_KEYS:
            if gkey in NULLABLE_SETTING_KEYS and gkey in data:
                continue  # explicit value (including None) wins
            if data.get(gkey) is not None:
                continue
            # Only carry over settings that actually exist locally; copying
            # an absent key would store None and override the getter default
            # (e.g. enabled=None silently disabled all automation).
            if self._data.get(gkey) is not None:
                data[gkey] = self._data[gkey]
            else:
                data.pop(gkey, None)

        # Safety latches stay those of this installation. The handled rules
        # do not: see CommandExecutor.reset()
        if SAFETY_LATCH_KEY in self._data:
            data[SAFETY_LATCH_KEY] = self._data[SAFETY_LATCH_KEY]
        # So do the former ids its automations use
        keep_former_scenarios(data, self._data.get(FORMER_SCENARIOS_KEY))

        self._data = data
        self._complete_rule_scenarios()
        self._invalidate_cache()
        if on_replaced is not None:
            on_replaced()
        await self.async_save()

    async def async_import_selection(
        self,
        data: dict[str, Any],
        project_ids: list[str],
        *,
        general: bool,
        on_replaced: Callable[[set[str], set[str]], None] | None = None,
    ) -> None:
        """Add or replace some projects of a file, the others stay untouched.

        general: take the global settings and the channels too. Errors as
        async_import_data, also for a target or a name of another project.
        on_replaced receives the projects and their targets, before and after.
        """
        if not isinstance(data, dict):
            raise ValueError("Import data must be a dictionary")
        chosen = set(project_ids)
        general = general and has_general_settings(data)
        if not chosen and not general:
            raise ValueError("Nothing to import")
        data = self._parse_import(_only_projects(data, chosen))
        missing = chosen - set(data["projects"])
        if missing:
            raise ValueError(f"Project '{min(missing)}' is not in the file")
        self._check_other_projects(data, chosen)

        merged = self._without_projects(chosen)
        for key in GLOBAL_SETTING_KEYS if general else ():
            if key != "notification_channels" and key in data and (
                data[key] is not None or key in NULLABLE_SETTING_KEYS
            ):
                merged[key] = data[key]
        self._import_channels(data, merged, update=general)
        # A replaced project keeps its place in the list
        merged["projects"] = {**self._data.get("projects", {}), **data["projects"]}
        for section in ("rules", "scenarios"):
            merged[section].update(data[section])
        # Former ids: those of the file, then those of this installation
        local = merged.pop(FORMER_SCENARIOS_KEY, None)
        keep_former_scenarios(merged, data.get(FORMER_SCENARIOS_KEY))
        keep_former_scenarios(merged, local)

        targets = {t for t, owner in self.targets.items() if owner in chosen}
        self._data = merged
        self._complete_rule_scenarios()
        self._invalidate_cache()
        targets |= {t for t, owner in self.targets.items() if owner in chosen}
        if on_replaced is not None:
            on_replaced(chosen, targets)
        await self.async_save()

    def _check_other_projects(self, data: dict[str, Any], chosen: set[str]) -> None:
        """Refuse imported projects that clash with the projects that stay."""
        others = {pid: project for pid, project in self.projects.items() if pid not in chosen}
        for project_data in data["projects"].values():
            if any(same_name(project_data["name"], other.name) for other in others.values()):
                raise ValueError(f"Duplicate project name '{project_data['name']}'")
        for rule_data in data["rules"].values():
            for target_id in Rule.from_dict(rule_data).target_ids:
                owner = others.get(self.targets.get(target_id, ""))
                if owner is not None:
                    name = data["projects"][rule_data["project_id"]]["name"]
                    raise TargetConflictError(f"{target_id}: {owner.name} / {name}")
        # Only with ids written by hand: they start with their project
        for section in ("rules", "scenarios"):
            for key in data[section]:
                current = self._data.get(section, {}).get(key)
                if isinstance(current, dict) and current.get("project_id") not in chosen:
                    raise ValueError(f"The id '{key}' is used by another project")

    def _without_projects(self, project_ids: set[str]) -> dict[str, Any]:
        """Copy of the store without the rules, the scenarios and the state of projects.

        The safety latches are kept, as for a complete import.
        """
        data = dict(self._data)
        gone: set[str] = set()
        for section in ("rules", "scenarios"):
            entries = self._data.get(section, {})
            removed = {
                key for key, entry in entries.items()
                if isinstance(entry, dict) and entry.get("project_id") in project_ids
            }
            gone |= removed if section == "rules" else set()
            data[section] = {k: v for k, v in entries.items() if k not in removed}
        targets = {t for t, owner in self.targets.items() if owner in project_ids}
        for key, dropped in (
            (NOTIFY_SINCE_KEY, gone), (RULE_SINCE_KEY, targets),
            (SCENARIO_SINCE_KEY, project_ids), (SCENARIO_CHOICE_KEY, project_ids),
        ):
            if isinstance(data.get(key), dict):
                data[key] = {k: v for k, v in data[key].items() if k not in dropped}
        if isinstance(data.get(NOTIFIED_RULES_KEY), list):
            data[NOTIFIED_RULES_KEY] = [r for r in data[NOTIFIED_RULES_KEY] if r not in gone]
        return data

    def _import_channels(
        self, data: dict[str, Any], into: dict[str, Any], *, update: bool
    ) -> None:
        """Add the channels of an imported configuration to the local ones.

        Without update, only those its projects use. Its rules and projects
        then name the local channels.
        """
        rules, projects = data["rules"].values(), data["projects"].values()
        imported = data.get("notification_channels") or []
        if not update:
            used = used_channels(rules, projects)
            imported = [c for c in imported if c["id"] in used]
        channels, ids = merge_channels(self.notification_channels, imported, update=update)
        replace_channels(rules, projects, ids)
        into["notification_channels"] = channels

    def _parse_import(self, data: dict[str, Any]) -> dict[str, Any]:
        """Configuration of a file, checked and normalised (ValueError when refused)."""
        if not isinstance(data, dict):
            raise ValueError("Import data must be a dictionary")

        for key in _REQUIRED_DICT_KEYS:
            if key in data and not isinstance(data[key], dict):
                raise ValueError(f"Import data key '{key}' must be a dictionary")

        # Only configuration keys are taken from the file (deep copy to
        # prevent external mutation); unknown or internal keys are dropped.
        unknown_keys = sorted(str(key) for key in data if key not in _CONFIG_TOP_KEYS)
        if unknown_keys:
            _LOGGER.warning("Import: ignoring unknown keys %s", ", ".join(unknown_keys))
        data = copy.deepcopy({k: v for k, v in data.items() if k in _CONFIG_TOP_KEYS})

        # Ensure required keys exist
        for key in _REQUIRED_DICT_KEYS:
            data.setdefault(key, {})
        _convert_declared_targets(data, _declared_targets(data["projects"]))
        self._parse_import_projects(data)
        # Unlike other invalid values, never imported without: a rule would
        # silently lose what it does
        for key, raw in data["rules"].items():
            if isinstance(raw, dict):
                try:
                    parse_actions(raw.get("actions"))
                    parse_entity_ids(raw.get("hold_ids"))
                except ValueError as err:
                    raise ValueError(f"Rule '{raw.get('name', key)}': {err}") from err

        # File of a version without rules independent of the scenario
        mark_independent_rules(data)
        _normalize_entries(data)
        # File of a version whose ids did not hold the project
        convert_ids(data)
        self._reconcile_import_references(data)

        _coerce_settings(data)
        try:
            json_bytes(data)
        except (TypeError, ValueError) as err:
            # Taken, it would block every save from then on
            raise ValueError(f"a value cannot be saved: {err}") from err
        return data

    @staticmethod
    def _parse_import_projects(data: dict[str, Any]) -> None:
        """Normalise the imported projects (in place).

        Unlike rules and scenarios an invalid project is never skipped:
        everything it holds would be lost with it.
        """
        projects: dict[str, Any] = {}
        for key, raw in data["projects"].items():
            try:
                project = Project.from_dict(raw)
            except (KeyError, TypeError, ValueError, AttributeError) as err:
                raise ValueError(f"Invalid project '{key}': {err}") from err
            if project.id in projects:
                raise ValueError(f"Duplicate project id '{project.id}'")
            if any(same_name(project.name, other["name"]) for other in projects.values()):
                raise ValueError(f"Duplicate project name '{project.name}'")
            projects[project.id] = project.to_dict()
        data["projects"] = projects

    def _reconcile_import_references(self, data: dict[str, Any]) -> None:
        """Make the references between imported entries consistent (in place).

        A rule or scenario of an unknown project, a project without scenario
        and a target used by several projects are refused. Other unknown
        references are dropped; a rule left without any of its scenarios is
        disabled.
        """
        projects = data["projects"]
        targets: dict[str, str] = {}
        rules, scenarios = data["rules"], data["scenarios"]

        for section in (rules, scenarios):
            for entry in section.values():
                if entry["project_id"] not in projects:
                    raise ValueError(
                        f"'{entry['name']}' refers to unknown project '{entry['project_id']}'"
                    )

        members: dict[str, dict[str, Any]] = {pid: {} for pid in projects}
        for scenario_id, scenario_data in scenarios.items():
            siblings = members[scenario_data["project_id"]]
            if any(same_name(scenario_data["name"], s["name"]) for s in siblings.values()):
                raise ValueError(f"Duplicate scenario name '{scenario_data['name']}' in a project")
            siblings[scenario_id] = scenario_data
            scenario_data["rules_disabled"] = [
                r for r in scenario_data["rules_disabled"]
                if r in rules and rules[r]["project_id"] == scenario_data["project_id"]
            ]
        for project_id, project_data in projects.items():
            if not members[project_id]:
                raise ValueError(f"Project '{project_data['name']}' has no scenario")
            if project_data["active_scenario_id"] not in members[project_id]:
                project_data["active_scenario_id"] = next(iter(members[project_id]))
            _drop_scenario_choices(project_data, lambda sid, own=members[project_id]: sid in own)

        for rule_data in rules.values():
            project_id = rule_data["project_id"]
            for target_id in Rule.from_dict(rule_data).target_ids:
                owner = targets.setdefault(target_id, project_id)
                if owner != project_id:
                    names = [projects[p]["name"] for p in (owner, project_id)]
                    raise TargetConflictError(f"{target_id}: {' / '.join(names)}")
            ids = rule_data.get("scenario_ids")
            if isinstance(ids, list) and ids:
                rule_data["scenario_ids"] = [s for s in ids if s in members[project_id]]
                self._disable_if_no_scenario(rule_data)

    # ------------------------------------------------------------------
    # Runtime state (see the *_KEY constants): kept in the store with the
    # configuration, never exported
    # ------------------------------------------------------------------

    def read_state[T](self, key: str, kind: type[T]) -> T | None:
        """A runtime state, None when absent or damaged (other type)."""
        value = self._data.get(key)
        return value if isinstance(value, kind) else None

    def write_state(self, key: str, value: Any) -> None:
        """Replace a runtime state (None: remove it), saved when it changed.

        value must not be an object already read from the store.
        """
        if self._data.get(key) == value:
            return
        if value is None:
            del self._data[key]
        else:
            self._data[key] = value
        self.schedule_save()

    def state_dict(self, key: str) -> dict[str, Any]:
        """A runtime state to change in place, then schedule_save(). Created when absent or damaged."""
        if self.read_state(key, dict) is None:
            self._data[key] = {}
        return self._data[key]

    def schedule_save(self) -> None:
        """Schedule a debounced save through the HA Store.

        Multiple rapid updates are batched into a single write after
        SAVE_DEBOUNCE_DELAY seconds. Unlike a hand-rolled task, the Store
        also writes pending data when Home Assistant stops.
        """
        self._store.async_delay_save(lambda: self._data, SAVE_DEBOUNCE_DELAY)


class ActivityLogStorage:
    """Persistent activity log with automatic 3-day retention."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, LOG_STORAGE_KEY)
        self._legacy_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, LEGACY_LOG_STORAGE_KEY
        )
        self._entries: list[dict[str, Any]] = []
        self._save_lock = asyncio.Lock()

    async def async_load(self) -> None:
        """Load log entries from storage."""
        data = await self._store.async_load()
        if data is None:
            data = await _async_take_over_legacy(self._store, self._legacy_store)
        if data and isinstance(data.get("entries"), list):
            self._entries = data["entries"]
        else:
            self._entries = []
        self._cleanup_old_entries()

    def _cleanup_old_entries(self) -> None:
        """Remove entries older than LOG_RETENTION_DAYS."""
        cutoff = dt_util.now().timestamp() - (LOG_RETENTION_DAYS * 86400)
        self._entries = [e for e in self._entries if e.get("ts", 0) > cutoff]

    def add_entry(
        self,
        event_type: str,
        target_id: str | None = None,
        message: str = "",
        data: dict[str, Any] | None = None,
        project: tuple[str, str] | None = None,
    ) -> None:
        """Add a log entry and schedule debounced save.

        project: id and current name, kept to show the entries of a project
        deleted since. None: the entry concerns every project.
        """
        self._cleanup_old_entries()
        entry: dict[str, Any] = {
            "ts": dt_util.now().timestamp(),
            "type": event_type,
            "target_id": target_id,
            "message": message,
            "project_id": project[0] if project else None,
            "project_name": project[1] if project else None,
        }
        if data:
            entry["data"] = data
        self._entries.append(entry)
        self._schedule_save()

    def add_projects(
        self, find: Callable[[str | None, dict[str, Any]], tuple[str, str] | None]
    ) -> None:
        """Add their project to the entries written before they had one."""
        for entry in self._entries:
            if "project_id" not in entry:
                project = find(entry.get("target_id"), entry.get("data") or {})
                entry["project_id"], entry["project_name"] = project or (None, None)

    async def async_clear(self) -> None:
        """Clear all log entries and save immediately."""
        self._entries = []
        async with self._save_lock:
            await self._store.async_save({"entries": self._entries})

    async def async_save(self) -> None:
        """Save log entries to storage immediately.

        Supersedes any pending delayed save so the in-memory state wins.
        """
        async with self._save_lock:
            await self._store.async_save({"entries": self._entries})

    def get_entries(
        self,
        event_type: str | None = None,
        project_id: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Get log entries, newest first, with optional filters.

        With a project, the entries that concern every project (Home
        Assistant stopping) are kept for context.
        """
        self._cleanup_old_entries()
        entries = self._entries
        if event_type:
            entries = [e for e in entries if e.get("type") == event_type]
        if project_id:
            entries = [e for e in entries if e.get("project_id") in (project_id, None)]
        return list(reversed(entries))[:limit]

    def _schedule_save(self) -> None:
        """Schedule a debounced save through the HA Store."""
        self._store.async_delay_save(
            lambda: {"entries": self._entries}, SAVE_DEBOUNCE_DELAY
        )
