"""Rule evaluation engine for Project Rules."""
from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from time import monotonic
from time import time as wall_time
from typing import TYPE_CHECKING, Any

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.util import dt as dt_util

from . import ha_condition as hac
from .const import STABLE_SINCE_KEY
from .models import Condition, ConditionType, Rule, RuleMatch
from .sun import (
    SUN_EVENT_DAWN,
    SUN_EVENT_DUSK,
    get_dawn_time,
    get_dusk_time,
    get_sun_event_time,
    get_sun_position,
    get_sunrise_time,
    get_sunset_time,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .storage import RulesStorage

_LOGGER = logging.getLogger(__name__)

# Minimum delay before a failed ha_condition compilation is retried (a
# transient failure at startup must recover, a truly invalid one must not be
# recompiled on every refresh).
HA_CONDITION_RETRY_INTERVAL = 60  # seconds

# Age beyond which a remembered hysteresis state (threshold deadband) is no
# longer trusted: about 10x the default update interval (60 s). A condition
# that was not evaluated for that long (e.g. its rule was skipped) starts
# again from the hard boundary instead of a state from hours ago.
HYSTERESIS_STATE_MAX_AGE = 600  # seconds

_UNAVAILABLE_STATES = ("unavailable", "unknown")

_WEATHER_MAP: dict[str, set[str]] = {
    "sunny": {"sunny", "clear", "clear-night"},
    "clear": {"clear", "clear-night"},
    "cloudy": {"cloudy", "fog", "hazy", "overcast", "partlycloudy", "partly-cloudy"},
    "rainy": {"rainy", "pouring", "lightning", "lightning-rainy", "hail"},
    "snowy": {"snowy", "snowy-rainy"},
    "windy": {"windy", "windy-variant", "exceptional"},
}


# Conditions whose result changes with the clock relative to a sun event
_SUN_TIME_TYPES = frozenset({
    ConditionType.TIME_AFTER_SUNRISE, ConditionType.TIME_AFTER_SUNSET,
    ConditionType.TIME_BEFORE_SUNRISE, ConditionType.TIME_BEFORE_SUNSET,
    ConditionType.TIME_AFTER_DAWN, ConditionType.TIME_BEFORE_DAWN,
    ConditionType.TIME_AFTER_DUSK, ConditionType.TIME_BEFORE_DUSK,
})
_SUN_EVENTS = (SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET, SUN_EVENT_DAWN, SUN_EVENT_DUSK)


def _finite(value: Any) -> float:
    """float() that also refuses "nan" and "inf" (ValueError)."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"not a finite number: {value!r}")
    return number


def _clock(value: Any, default_second: int) -> tuple[int, int, int] | None:
    """(hour, minute, second) of an "HH:MM[:SS]" text, None when invalid."""
    try:
        parts = str(value).split(":")
        clock = time(int(parts[0]), int(parts[1]),
                     int(parts[2]) if len(parts) > 2 else default_second)
    except (ValueError, IndexError):
        return None
    return clock.hour, clock.minute, clock.second


def _offset(condition: Condition) -> int | None:
    """Minutes before / after a sun event, None when misconfigured."""
    try:
        return int(condition.params.get("offset", 0))
    except (TypeError, ValueError):
        return None


def _local_at(day: datetime, hour: int, minute: int, second: int) -> float:
    """Timestamp of a local clock time on the day of `day`."""
    start = dt_util.start_of_local_day(day)
    return start.replace(hour=hour, minute=minute, second=second).timestamp()


def _condition_signature(condition: Condition) -> str:
    """Identity of a condition's settings: editing it restarts its duration."""
    return json.dumps(
        [condition.type, condition.params, condition.negate], sort_keys=True, default=str
    )


def _stable_owner(rule_id: str) -> str:
    """Rule id of a duration; the lines of a scenario selection share theirs.

    Their id ends with their place ("@sel:<project>:<index>"): moving a line
    must not start its duration again.
    """
    return rule_id.rpartition(":")[0] if rule_id.startswith("@sel:") else rule_id


class RuleEngine:
    """Evaluate rules and determine the winning rule of each target."""

    def __init__(self, hass: HomeAssistant, storage: RulesStorage) -> None:
        """Initialize rule engine."""
        self.hass = hass
        self.storage = storage
        # Hysteresis state for threshold comparisons, keyed by
        # (sensor_id, threshold, above, hysteresis) so it survives rule edits
        # and is shared only by genuinely identical checks.
        self._threshold_states: dict[tuple[str, float, bool, float], bool] = {}
        # monotonic() of the last update of each _threshold_states entry: an
        # entry older than HYSTERESIS_STATE_MAX_AGE is ignored, then purged.
        self._threshold_stamps: dict[tuple[str, float, bool, float], float] = {}
        self._threshold_purged_at = monotonic()
        # Compiled native HA conditions, keyed by hac.config_key(config)
        self._ha_compiled: dict[str, hac.CompiledCondition] = {}
        # monotonic() of the last failed compilation per key (for retries)
        self._ha_failed_at: dict[str, float] = {}
        # Condition errors already logged with a traceback (once each)
        self._condition_errors_logged: set[str] = set()
        # Stability durations: monotonic() since which a condition with
        # for_minutes has been met without interruption, keyed by
        # (rule id, condition signature) -- neither the targets nor the place
        # of the condition, which change nothing to it. Saved in the store: a
        # restart does not make them start again.
        self._stable_since: dict[tuple[str, str], float] = {}
        self._stable_seen: dict[tuple[str, str], float] = {}
        # monotonic() at which each running duration is reached
        self._stable_due: dict[tuple[str, str], float] = {}
        self._stable_purged_at = monotonic()
        # A condition not evaluated for longer than this (rule outside the
        # active scenario, disabled...) may have changed meanwhile: its
        # duration restarts. Set by the coordinator from its scan interval.
        self.stable_max_gap = 180.0
        # True during the startup grace period (set by the coordinator):
        # entities may not be loaded yet, an unmet condition keeps its
        # running duration until the states have settled.
        self.settling = False
        # Result of the rules already evaluated in the current cycle (see
        # one_cycle), None outside a cycle
        self._cycle_results: dict[str, bool] | None = None

    @contextmanager
    def one_cycle(self) -> Iterator[None]:
        """Evaluate each rule once, whatever its number of targets.

        No await inside: the states must not change meanwhile.
        """
        self._cycle_results = {}
        try:
            yield
        finally:
            self._cycle_results = None

    def _log_condition_error(self, condition: Condition, err: Exception) -> None:
        """Log a failing condition once with its traceback, then at debug level.

        The same error would otherwise fill the log every cycle for every target.
        """
        key = f"{condition.type}:{type(err).__name__}:{err}"
        if key in self._condition_errors_logged:
            _LOGGER.debug("Error evaluating condition %s: %s", condition.type, err)
            return
        if len(self._condition_errors_logged) > 200:
            self._condition_errors_logged.clear()
        self._condition_errors_logged.add(key)
        _LOGGER.error("Error evaluating condition %s: %s", condition.type, err, exc_info=err)

    def forget_missing_rules(self) -> None:
        """Drop the stability timers of deleted rules: a new one may reuse the id.

        Those of the scenario selection ("@..." keys) are left to the regular
        purge.
        """
        rules = self.storage.rules
        for key in [k for k in self._stable_since if k[0] not in rules and not k[0].startswith("@")]:
            self._forget_stable(key)

    def evaluate(self, target_id: str, *, safety_only: bool = False) -> RuleMatch | None:
        """Evaluate the rules of a target and return the winning one.

        safety_only=True considers safety rules only (automation disabled).

        Only the rules of the project owning the target are considered, in
        the active scenario of that project. Among matching rules those
        independent of the scenario come first, then the highest priority
        wins, ties broken by rule id. The safety flag never changes that order: it only lets a rule act
        while the automation is disabled.

        Returns None if no rule matches. A winning "do nothing" rule is
        returned with no_action set: the lower rules are ignored.
        """
        project_id = self.storage.targets.get(target_id)
        if project_id is None:
            return None
        active_scenario = self.storage.active_scenario_of(project_id)
        matching_rules: list[Rule] = []

        for rule in self.storage.rules.values():
            if not rule.enabled:
                continue

            if safety_only and not rule.safety:
                continue

            if not self.rule_applies_to(rule, target_id):
                continue

            if not self._rule_active_in_scenario(rule, active_scenario):
                continue

            if self._evaluate_conditions(rule):
                matching_rules.append(rule)

        if not matching_rules:
            _LOGGER.debug(
                "[%s] No %srule matched", target_id, "safety " if safety_only else ""
            )
            return None

        winner = min(matching_rules, key=lambda rule: rule.order)
        _LOGGER.debug(
            "[%s] Rule '%s' wins (P%d%s%s)",
            target_id, winner.name, winner.priority,
            ", safety" if winner.safety else "",
            ", no action" if winner.no_action else "",
        )
        return RuleMatch(
            rule_id=winner.id,
            rule_name=winner.name,
            safety=winner.safety,
            no_action=winner.no_action,
        )

    def selection_matches(self, rule: Rule) -> bool:
        """Whether an automatic scenario selection entry has its conditions met."""
        return self._evaluate_conditions(rule)

    def rule_matches(self, rule: Rule) -> bool:
        """Whether a rule without target is active: in its scenario, conditions met.

        Such a rule only notifies; the caller checks its enabled flags.
        """
        scenario = self.storage.active_scenario_of(rule.project_id)
        return self._rule_active_in_scenario(rule, scenario) and self._evaluate_conditions(rule)

    # ------------------------------------------------------------------
    # Native Home Assistant conditions
    # ------------------------------------------------------------------

    def ha_compiled(self, condition: Condition) -> hac.CompiledCondition | None:
        """Return the compiled form of an ha_condition (None if not prepared)."""
        return self._ha_compiled.get(hac.config_key(condition.params.get("config")))

    async def async_prepare_ha_conditions(
        self, conditions: list[Condition] | None = None
    ) -> bool:
        """Compile the ha_conditions of all rules (or the given ones).

        Compilation is async in Home Assistant, evaluation is sync: rules are
        compiled here before each update cycle, then evaluated cheaply.
        Unused compiled entries are dropped when preparing all rules.
        Returns True if the set of referenced entities changed.
        """
        before = self.ha_condition_entities()
        if conditions is None:
            conditions = [
                c for rule in [*self.storage.rules.values(), *self.storage.selection_rules()]
                for c in rule.conditions
                if c.type == ConditionType.HA_CONDITION
            ]
            wanted = {hac.config_key(c.params.get("config")) for c in conditions}
            for key in list(self._ha_compiled):
                if key not in wanted:
                    self._ha_compiled.pop(key).unload()
                    self._ha_failed_at.pop(key, None)
        for cond in conditions:
            if cond.type != ConditionType.HA_CONDITION:
                continue
            # One broken condition must never stop the others from compiling
            try:
                await self._async_prepare_one(cond)
            except Exception as err:  # noqa: BLE001
                config = cond.params.get("config")
                _LOGGER.warning("Cannot compile Home Assistant condition %s: %s", config, err)
                key = hac.config_key(config)
                self._ha_compiled[key] = hac.CompiledCondition(
                    error=str(err), error_code="invalid"
                )
                self._ha_failed_at[key] = monotonic()
        return self.ha_condition_entities() != before

    async def _async_prepare_one(self, cond: Condition) -> None:
        """Compile one ha_condition (or refresh its template entities)."""
        config = cond.params.get("config")
        key = hac.config_key(config)
        compiled = self._ha_compiled.get(key)
        if compiled is not None:
            failed_at = self._ha_failed_at.get(key)
            if failed_at is None:
                # Valid: templates may reference other entities now (e.g.
                # {{ states(states('input_text.x')) }}), re-read them so the
                # coordinator listens to the right entities.
                hac.refresh_template_entities(self.hass, compiled)
                return
            # Failed compilations are retried after a delay (the failed
            # entry stays cached meanwhile so the panel sees the error).
            if monotonic() - failed_at < HA_CONDITION_RETRY_INTERVAL:
                return
        compiled = await hac.async_compile(self.hass, config)
        if compiled.error:
            _LOGGER.debug("Invalid Home Assistant condition %s: %s", config, compiled.error)
            self._ha_failed_at[key] = monotonic()
        else:
            self._ha_failed_at.pop(key, None)
        # Compiled twice at once (cycle and preview): the first one is released
        previous = self._ha_compiled.get(key)
        self._ha_compiled[key] = compiled
        if previous is not None:
            previous.unload()

    def unload(self) -> None:
        """Release what the compiled conditions listen to."""
        for compiled in self._ha_compiled.values():
            compiled.unload()
        self._ha_compiled.clear()

    def ha_condition_entities(self) -> set[str]:
        """Entities referenced by the compiled Home Assistant conditions."""
        entities: set[str] = set()
        for compiled in self._ha_compiled.values():
            entities |= compiled.entities
        return entities

    def ha_condition_status(self, condition: Condition) -> dict[str, Any] | None:
        """Validation status of an ha_condition for the panel."""
        if condition.type != ConditionType.HA_CONDITION:
            return None
        compiled = self.ha_compiled(condition)
        if compiled is None:
            return {"valid": False, "error": None, "error_code": "pending"}
        return {
            "valid": compiled.valid,
            "error": compiled.error,
            "error_code": compiled.error_code,
        }

    def rule_applies_to(self, rule: Rule, target_id: str) -> bool:
        """Check if a rule applies to a target (always one of its project)."""
        return (
            self.storage.targets.get(target_id) == rule.project_id
            and target_id in rule.target_ids
        )

    def _rule_active_in_scenario(self, rule: Rule, scenario_id: str | None) -> bool:
        """Check if rule is active in the active scenario of its project.

        A rule is active in a scenario when it belongs to it (its
        scenario_ids) and is not switched off in the scenario's
        rules_disabled list. A safety rule is active in every scenario, and
        so is a rule independent of the scenario.
        """
        if rule.safety or rule.independent:
            return True
        scenario = self.storage.scenarios.get(scenario_id) if scenario_id else None
        if scenario is None:
            return True
        # The rule must belong to the scenario (None = all scenarios) ...
        if rule.scenario_ids is not None and scenario_id not in rule.scenario_ids:
            return False
        # ... and not be switched off inside it
        return rule.id not in scenario.rules_disabled

    def _evaluate_conditions(self, rule: Rule) -> bool:
        """Whether the conditions of a rule are met (once per cycle, see one_cycle)."""
        results = self._cycle_results
        if results is None:
            return self._combine_conditions(rule)
        if rule.id not in results:
            results[rule.id] = self._combine_conditions(rule)
        return results[rule.id]

    def _combine_conditions(self, rule: Rule) -> bool:
        """Evaluate all conditions of a rule.

        Conditions are organised in groups. Inside a group they are combined
        with the group's operator (group_operators), the groups themselves
        with the rule's condition_operator -- e.g. (A or B) and (C or D).
        With a single group only its own operator applies. Empty groups are
        ignored; a condition can be negated (NOT).
        """
        groups = rule.condition_groups()
        if not groups:
            return True

        # Evaluate every condition first (no short-circuit) so the
        # hysteresis state of each threshold condition stays current.
        evaluated = [
            (op, [self._evaluate_stable(rule, c) for c in members]) for op, members in groups
        ]

        def group_result(op: str, results: list[bool]) -> bool:
            return any(results) if op == "or" else all(results)

        if len(evaluated) == 1:
            return group_result(*evaluated[0])
        group_results = [group_result(op, results) for op, results in evaluated]
        return any(group_results) if rule.condition_operator == "or" else all(group_results)

    def _evaluate_stable(self, rule: Rule, condition: Condition) -> bool:
        """Evaluate a condition (with NOT), then apply its stability duration.

        With for_minutes, the condition only counts once its result has been
        met without interruption for that long; it stops counting as soon as
        it is no longer met (same as the "for:" of a native HA condition).
        """
        met = self._evaluate_final(condition, project_id=rule.project_id)
        minutes = condition.for_minutes
        if not minutes:
            return met
        key = (_stable_owner(rule.id), _condition_signature(condition))
        now = monotonic()
        self._purge_stable_states(now)
        if not met:
            if self.settling and key in self._stable_since:
                self._stable_seen[key] = now
            else:
                self._forget_stable(key)
            return False
        seen = self._stable_seen.get(key)
        if seen is not None and now - seen > self.stable_max_gap:
            self._stable_since.pop(key, None)
        if key not in self._stable_since:
            self._stable_since[key] = now
            self._persist_stable()
        since = self._stable_since[key]
        self._stable_seen[key] = now
        self._stable_due[key] = since + minutes * 60
        return now - since >= minutes * 60

    def _forget_stable(self, key: tuple[str, str]) -> None:
        self._stable_seen.pop(key, None)
        self._stable_due.pop(key, None)
        if self._stable_since.pop(key, None) is not None:
            self._persist_stable()

    def rename_rule(self, old_id: str, new_id: str) -> None:
        """Follow a rule id rename: its running durations go on."""
        renamed = False
        for states in (self._stable_since, self._stable_seen, self._stable_due):
            for key in [k for k in states if k[0] == old_id]:
                states[(new_id, *key[1:])] = states.pop(key)
                renamed = True
        if renamed:
            self._persist_stable()

    def _persist_stable(self) -> None:
        """Write the start of the running durations (wall clock) into the store."""
        offset = wall_time() - monotonic()
        self.storage.write_state(STABLE_SINCE_KEY, [
            [*key, round(since + offset, 1)] for key, since in self._stable_since.items()
        ])

    def restore_stable(self) -> None:
        """Resume the durations running before the restart.

        The time Home Assistant was stopped counts: the condition is assumed
        to have stayed met, which the first evaluations after the startup
        grace period confirm (an unmet condition starts its duration again).
        """
        stored = self.storage.read_state(STABLE_SINCE_KEY, list) or []
        now, offset = monotonic(), wall_time() - monotonic()
        for item in stored:
            try:
                # Until 0.1.11: [rule id, target, condition index, signature, since]
                rule_id, *_old, signature, since = item
                key = (_stable_owner(str(rule_id)), str(signature))
                start = float(since) - offset
            except (TypeError, ValueError):
                continue  # damaged entry: that duration starts again
            self._stable_since[key] = min(start, now, self._stable_since.get(key, now))
            self._stable_seen[key] = now

    def _purge_stable_states(self, now: float) -> None:
        """Drop stability timers no longer evaluated (edited or removed rule)."""
        if now - self._stable_purged_at < 600:
            return
        self._stable_purged_at = now
        limit = max(600.0, self.stable_max_gap)
        for key in [k for k, seen in self._stable_seen.items() if now - seen > limit]:
            self._forget_stable(key)

    def _evaluate_final(
        self, condition: Condition, *, update_state: bool = True, project_id: str | None = None
    ) -> bool:
        """Evaluate a condition including its NOT flag.

        project_id: project of the rule, whose other rules bound the daytime
        windows (see _configured_offsets).

        A negated condition is only met when its input is actually known:
        an unavailable sensor must not turn "NOT rain" into "met".
        """
        if not condition.negate:
            return self._evaluate_condition(
                condition, update_state=update_state, project_id=project_id
            )
        return self._evaluate_tristate(
            condition, update_state=update_state, project_id=project_id
        ) is False

    def _evaluate_tristate(
        self, condition: Condition, *, update_state: bool = True, project_id: str | None = None
    ) -> bool | None:
        """Evaluate a condition (without NOT): True/False, or None when unknown.

        Unknown = the input cannot be read, the condition is misconfigured
        (missing or non-numeric threshold/offset), the evaluation raised, or
        the native HA condition failed to evaluate.
        """
        if condition.type == ConditionType.HA_CONDITION:
            return hac.evaluate_tristate(self.hass, self.ha_compiled(condition))
        if not self._params_valid(condition):
            _LOGGER.debug("Condition %s misconfigured: %s", condition.type, condition.params)
            return None
        try:
            result = self._dispatch_condition(
                condition, update_state=update_state, project_id=project_id
            )
        except Exception as err:  # noqa: BLE001
            self._log_condition_error(condition, err)
            return None
        if not self._input_available(condition):
            return None
        return result

    @staticmethod
    def _params_valid(condition: Condition) -> bool:
        """Whether a condition's own parameters can be evaluated.

        The evaluators return False on invalid parameters; for a negated
        condition that would read as "met", so _evaluate_tristate reports
        such a condition as unknown instead (NOT is then not met either).
        Mirrors the parsing done by the evaluators.
        """
        params = condition.params

        def is_number(value: Any) -> bool:
            try:
                _finite(value)
            except (TypeError, ValueError):
                return False
            return True

        match condition.type:
            case ConditionType.NUMERIC_STATE:
                return is_number(params.get("value")) and is_number(
                    params.get("hysteresis") or 0
                )
            case ConditionType.TEMPERATURE_ABOVE | ConditionType.TEMPERATURE_BELOW:
                temp = params.get("temperature")
                return is_number(temp if temp is not None else params.get("value", 0))
            case ConditionType.SUN_ELEVATION_ABOVE | ConditionType.SUN_ELEVATION_BELOW:
                elev = params.get("elevation")
                return is_number(elev if elev is not None else params.get("value", 0))
            case (
                ConditionType.TIME_AFTER_SUNRISE | ConditionType.TIME_BEFORE_SUNRISE
                | ConditionType.TIME_AFTER_SUNSET | ConditionType.TIME_BEFORE_SUNSET
                | ConditionType.TIME_AFTER_DAWN | ConditionType.TIME_BEFORE_DAWN
                | ConditionType.TIME_AFTER_DUSK | ConditionType.TIME_BEFORE_DUSK
            ):
                try:
                    int(params.get("offset", 0))
                except (TypeError, ValueError):
                    return False
                return True
            case ConditionType.STATE_IS:
                return params.get("state") is not None
            case ConditionType.WEATHER_IS:
                # Nothing chosen: with NOT, it would always be met
                weather = params.get("weather")
                return bool(weather if isinstance(weather, list) else weather or params.get("states"))
            case ConditionType.TIME_BETWEEN:
                start = params.get("start_time") or params.get("start", "00:00")
                end = params.get("end_time") or params.get("end", "23:59")
                return _clock(start, 0) is not None and _clock(end, 59) is not None
            case _:
                return True

    def _input_available(self, condition: Condition) -> bool:  # noqa: C901
        """Whether the value a condition reads is currently known."""
        params = condition.params
        match condition.type:
            case ConditionType.STATE_IS:
                entity_id = params.get("entity_id") or params.get("entity")
                if not entity_id:
                    return False
                if str(params.get("state")) in _UNAVAILABLE_STATES:
                    # Checking for "unavailable" itself: any existing state is known
                    return self.hass.states.get(entity_id) is not None
                return self._read_state(entity_id) is not None
            case ConditionType.NUMERIC_STATE:
                entity_id = params.get("entity_id") or params.get("entity")
                return self._read_float_state(entity_id) is not None
            case ConditionType.TEMPERATURE_ABOVE | ConditionType.TEMPERATURE_BELOW:
                sensor_id = params.get("sensor") or self.storage.outdoor_temp_sensor
                return self._read_float_state(sensor_id) is not None
            case ConditionType.WEATHER_IS:
                return self._read_state(params.get("entity") or self.storage.weather_entity) is not None
            case ConditionType.WORKDAY:
                return self._read_state(params.get("entity_id") or self.storage.workday_sensor) is not None
            case ConditionType.SUN_ELEVATION_ABOVE | ConditionType.SUN_ELEVATION_BELOW:
                return get_sun_position(self.hass) is not None
            case ConditionType.TIME_BEFORE_SUNRISE:
                return get_sunrise_time(self.hass) is not None
            case ConditionType.TIME_AFTER_SUNSET:
                return get_sunset_time(self.hass) is not None
            case ConditionType.TIME_BEFORE_DAWN:
                return get_dawn_time(self.hass) is not None
            case ConditionType.TIME_AFTER_DUSK:
                return get_dusk_time(self.hass) is not None
            # Daytime windows need both of today's events
            case ConditionType.TIME_AFTER_SUNRISE | ConditionType.TIME_BEFORE_SUNSET:
                return (
                    get_sunrise_time(self.hass) is not None
                    and get_sunset_time(self.hass) is not None
                )
            case ConditionType.TIME_AFTER_DAWN | ConditionType.TIME_BEFORE_DUSK:
                return (
                    get_dawn_time(self.hass) is not None
                    and get_dusk_time(self.hass) is not None
                )
            case ConditionType.HA_CONDITION:
                compiled = self.ha_compiled(condition)
                return compiled is not None and compiled.checker is not None
            case _:
                return True

    def _evaluate_condition(
        self, condition: Condition, *, update_state: bool = True, project_id: str | None = None
    ) -> bool:
        """Evaluate a single condition.

        update_state=False keeps threshold hysteresis state untouched, so the
        rule editor's live preview cannot shift the runtime deadband.
        Errors count as not met.
        """
        try:
            return self._dispatch_condition(
                condition, update_state=update_state, project_id=project_id
            )
        except Exception as err:  # noqa: BLE001
            self._log_condition_error(condition, err)
            return False

    def _dispatch_condition(  # noqa: C901
        self, condition: Condition, *, update_state: bool = True, project_id: str | None = None
    ) -> bool:
        """Run the evaluator of a condition type (may raise)."""
        match condition.type:
            case ConditionType.SUN_ELEVATION_ABOVE:
                return self._eval_sun_elevation(condition, above=True)
            case ConditionType.SUN_ELEVATION_BELOW:
                return self._eval_sun_elevation(condition, above=False)
            case ConditionType.TEMPERATURE_ABOVE:
                return self._eval_temp_threshold(
                    condition, above=True, update_state=update_state
                )
            case ConditionType.TEMPERATURE_BELOW:
                return self._eval_temp_threshold(
                    condition, above=False, update_state=update_state
                )
            case ConditionType.TIME_BETWEEN:
                return self._eval_time_between(condition)
            case ConditionType.TIME_AFTER_SUNRISE:
                return self._eval_time_after_morning_event(
                    condition, get_sunrise_time, get_sunset_time,
                    ConditionType.TIME_AFTER_SUNSET, project_id,
                )
            case ConditionType.TIME_AFTER_SUNSET:
                return self._eval_time_after_evening_event(
                    condition, get_sunset_time, get_sunrise_time, SUN_EVENT_SUNSET
                )
            case ConditionType.TIME_BEFORE_SUNRISE:
                return self._eval_time_before_morning_event(
                    condition, get_sunrise_time, get_sunset_time
                )
            case ConditionType.TIME_BEFORE_SUNSET:
                return self._eval_time_before_evening_event(
                    condition, get_sunset_time, get_sunrise_time,
                    ConditionType.TIME_BEFORE_SUNRISE, project_id,
                )
            case ConditionType.TIME_AFTER_DAWN:
                return self._eval_time_after_morning_event(
                    condition, get_dawn_time, get_dusk_time,
                    ConditionType.TIME_AFTER_DUSK, project_id,
                )
            case ConditionType.TIME_BEFORE_DAWN:
                return self._eval_time_before_morning_event(
                    condition, get_dawn_time, get_dusk_time
                )
            case ConditionType.TIME_AFTER_DUSK:
                return self._eval_time_after_evening_event(
                    condition, get_dusk_time, get_dawn_time, SUN_EVENT_DUSK
                )
            case ConditionType.TIME_BEFORE_DUSK:
                return self._eval_time_before_evening_event(
                    condition, get_dusk_time, get_dawn_time,
                    ConditionType.TIME_BEFORE_DAWN, project_id,
                )
            case ConditionType.STATE_IS:
                return self._eval_state_is(condition)
            case ConditionType.NUMERIC_STATE:
                return self._eval_numeric_state(
                    condition, update_state=update_state
                )
            case ConditionType.WEATHER_IS:
                return self._eval_weather_is(condition)
            case ConditionType.DAY_OF_WEEK:
                return self._eval_day_of_week(condition)
            case ConditionType.WORKDAY:
                return self._eval_workday(condition)
            case ConditionType.HA_CONDITION:
                return hac.evaluate(self.hass, self.ha_compiled(condition))
            case _:
                _LOGGER.warning("Unknown condition type: %s", condition.type)
                return False

    def preview_condition(
        self, condition: Condition, project_id: str | None = None
    ) -> dict[str, Any]:
        """Evaluate a condition for the rule editor's live preview.

        Returns whether the condition currently matches plus the raw,
        language-neutral actual value (the panel localizes it).

        Side-effect free: the hysteresis state is never touched.
        """
        try:
            matched = self._evaluate_final(
                condition, update_state=False, project_id=project_id
            )
            actual, kind = self._preview_actual(condition)
            return {"evaluable": True, "matched": matched, "actual": actual, "kind": kind}
        except Exception as err:  # noqa: BLE001 -- the preview must never raise
            _LOGGER.debug("preview_condition(%s) failed: %s", condition.type, err)
            return {"evaluable": True, "matched": False, "actual": None, "kind": None}

    def _preview_actual(self, condition: Condition) -> tuple[Any, str | None]:
        """Return (actual_value, kind) for a condition's current reading."""
        t = condition.type
        if t == ConditionType.HA_CONDITION:
            reading = hac.simple_reading(self.hass, condition.params.get("config"))
            return reading, ("ha_reading" if reading else None)
        if t in (ConditionType.SUN_ELEVATION_ABOVE, ConditionType.SUN_ELEVATION_BELOW):
            position = get_sun_position(self.hass)
            return (round(position[1], 1) if position else None), "elevation"
        if t in (ConditionType.TEMPERATURE_ABOVE, ConditionType.TEMPERATURE_BELOW):
            sensor_id = condition.params.get("sensor") or self.storage.outdoor_temp_sensor
            return self._read_float_state(sensor_id), "temp"
        if t == ConditionType.TIME_BETWEEN:
            return dt_util.now().strftime("%H:%M"), "time"
        if t in (
            ConditionType.TIME_AFTER_SUNRISE, ConditionType.TIME_BEFORE_SUNRISE,
            ConditionType.TIME_AFTER_SUNSET, ConditionType.TIME_BEFORE_SUNSET,
            ConditionType.TIME_AFTER_DAWN, ConditionType.TIME_BEFORE_DAWN,
            ConditionType.TIME_AFTER_DUSK, ConditionType.TIME_BEFORE_DUSK,
        ):
            return self._preview_sun_time(condition), "sun_time"
        if t == ConditionType.NUMERIC_STATE:
            entity_id = condition.params.get("entity_id") or condition.params.get("entity")
            return self._read_float_state(entity_id), "numeric"
        if t == ConditionType.STATE_IS:
            entity_id = condition.params.get("entity_id") or condition.params.get("entity")
            return self._read_state(entity_id), "state"
        if t == ConditionType.WEATHER_IS:
            entity_id = condition.params.get("entity") or self.storage.weather_entity
            return self._read_state(entity_id), "weather"
        if t == ConditionType.DAY_OF_WEEK:
            codes = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
            return codes[dt_util.now().weekday()], "day"
        if t == ConditionType.WORKDAY:
            entity_id = condition.params.get("entity_id") or self.storage.workday_sensor
            return self._read_state(entity_id), "workday"
        return None, None

    def _preview_sun_time(self, condition: Condition) -> str | None:
        """Compute the threshold clock time (sun event + offset) as HH:MM."""
        value = condition.type.value
        if "dawn" in value:
            event_fn = get_dawn_time
        elif "dusk" in value:
            event_fn = get_dusk_time
        elif "sunrise" in value:
            event_fn = get_sunrise_time
        else:
            event_fn = get_sunset_time
        event_time = event_fn(self.hass)
        if event_time is None:
            return None
        target = dt_util.as_local(dt_util.utc_from_timestamp(event_time + (_offset(condition) or 0) * 60))
        return target.strftime("%H:%M")

    def _read_state(self, entity_id: str | None) -> str | None:
        """Return an entity's raw state string, or None if missing/unavailable."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        return state.state

    def _read_float_state(self, entity_id: str | None) -> float | None:
        """Return an entity's numeric state rounded to 1 decimal, or None.

        "nan" and "inf" are as unreadable as "unavailable".
        """
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        try:
            return round(_finite(state.state), 1)
        except (ValueError, TypeError):
            return None

    def _eval_sun_elevation(self, condition: Condition, *, above: bool) -> bool:
        """Evaluate sun elevation above/below threshold."""
        elev = condition.params.get("elevation")
        threshold = elev if elev is not None else condition.params.get("value", 0)
        try:
            threshold = _finite(threshold)
        except (ValueError, TypeError):
            return False
        position = get_sun_position(self.hass)
        if position is None:
            return False
        return position[1] > threshold if above else position[1] < threshold

    def _eval_temp_threshold(
        self, condition: Condition, *, above: bool, update_state: bool = True
    ) -> bool:
        """Evaluate outdoor temperature above/below threshold.

        Applies a hysteresis deadband around the threshold so a sensor
        hovering at the boundary does not flip the rule on every reading:
        - above: turns true above threshold + h, false below threshold - h
        - below: mirrored

        On first evaluation (no prior state, e.g. after a restart) the hard
        boundary is used -- the band must not bias the initial reading in
        either direction.
        """
        sensor_id = condition.params.get("sensor") or self.storage.outdoor_temp_sensor
        temp_val = condition.params.get("temperature")
        threshold = temp_val if temp_val is not None else condition.params.get("value", 0)

        if not sensor_id:
            return False

        state = self.hass.states.get(sensor_id)
        if state is None:
            return False

        try:
            temp = _finite(state.state)
            threshold = _finite(threshold)
        except (ValueError, TypeError):
            return False

        return self._threshold_with_hysteresis(
            sensor_id, temp, threshold, above=above, update_state=update_state,
        )

    def _threshold_with_hysteresis(
        self,
        sensor_id: str,
        value: float,
        threshold: float,
        *,
        above: bool,
        update_state: bool,
        hysteresis: float | None = None,
    ) -> bool:
        """Compare value against threshold with a hysteresis deadband.

        State is keyed by (sensor_id, threshold, above, h) so it survives rule
        edits and is shared by conditions that are truly identical. The buffer
        belongs in the key: two conditions may read the same entity with
        the same threshold but different buffers, and a shared bool would let them overwrite each other.
        hysteresis=None falls back to the global setting (degrees) -- callers
        working in other units must pass their own value.

        A state older than HYSTERESIS_STATE_MAX_AGE (the condition was not
        evaluated for a while) is ignored like a missing one: the hard
        boundary decides, not a result remembered from hours ago.
        """
        h = self.storage.threshold_hysteresis if hysteresis is None else hysteresis
        key = (sensor_id, threshold, above, h)
        now = monotonic()
        prev = self._threshold_states.get(key)
        if prev is not None and now - self._threshold_stamps.get(key, 0.0) > HYSTERESIS_STATE_MAX_AGE:
            prev = None

        if prev is None or h <= 0:
            result = value > threshold if above else value < threshold
        elif above:
            result = value > (threshold - h) if prev else value > (threshold + h)
        else:
            result = value < (threshold + h) if prev else value < (threshold - h)

        if update_state:
            self._threshold_states[key] = result
            self._threshold_stamps[key] = now
            self._purge_threshold_states(now)
        return result

    def _purge_threshold_states(self, now: float) -> None:
        """Drop expired hysteresis states (at most once per max age)."""
        if now - self._threshold_purged_at < HYSTERESIS_STATE_MAX_AGE:
            return
        self._threshold_purged_at = now
        for key in list(self._threshold_states):
            if now - self._threshold_stamps.get(key, 0.0) > HYSTERESIS_STATE_MAX_AGE:
                self._threshold_states.pop(key, None)
                self._threshold_stamps.pop(key, None)

    def _clock_conditions(self) -> list[Condition]:
        """Conditions of the enabled rules and of the automatic selections."""
        rules = [rule for rule in self.storage.rules.values() if rule.enabled]
        for project in self.storage.projects.values():
            rules += project.selection_rules()
        return [cond for rule in rules for cond in rule.conditions]

    def next_time_change(self, now: float) -> float | None:
        """Next moment (timestamp) a condition may change with the clock alone.

        Between two scans (60 s) the rules are only evaluated again when a
        tracked entity changes: without this, "from 06:00", "after sunset" or
        a stability duration could take effect up to a minute late. The
        moments returned may include some where nothing changes (a few spare
        evaluations): fixed times, sun events plus every configured offset
        (the daytime windows are widened by the offsets of other conditions),
        midnight (calendar conditions, "today's" sun events) and the end of
        the stability durations running. Native HA conditions keep the scan.
        """
        today = dt_util.now()
        days = (today, today + timedelta(days=1))
        candidates = [dt_util.start_of_local_day(days[1]).timestamp()]
        # Stability durations still running: reached in (due - monotonic) s
        clock = monotonic()
        candidates += [now + due - clock for due in self._stable_due.values() if due > clock]
        offsets: set[int] = set()
        for cond in self._clock_conditions():
            if cond.type == ConditionType.TIME_BETWEEN:
                params = cond.params
                start = _clock(params.get("start_time") or params.get("start", "00:00"), 0)
                end = _clock(params.get("end_time") or params.get("end", "23:59"), 59)
                for day in days:
                    if start:  # its seconds are ignored (_eval_time_between)
                        candidates.append(_local_at(day, start[0], start[1], 0))
                    if end:  # the whole end second is included: false after it
                        candidates.append(_local_at(day, *end) + 1)
            elif cond.type in _SUN_TIME_TYPES:
                offset = _offset(cond)
                if offset is not None:
                    offsets.add(offset)
        if offsets:
            offsets.add(0)
            for event in _SUN_EVENTS:
                for day_offset in (0, 1):
                    event_time = get_sun_event_time(self.hass, event, day_offset)
                    if event_time is not None:
                        candidates += [event_time + offset * 60 for offset in offsets]
        future = [moment for moment in candidates if moment > now]
        return min(future) if future else None

    def _eval_time_between(self, condition: Condition) -> bool:
        """Evaluate time_between condition."""
        start_str = condition.params.get("start_time") or condition.params.get("start", "00:00")
        end_str = condition.params.get("end_time") or condition.params.get("end", "23:59")

        start_clock, end_clock = _clock(start_str, 0), _clock(end_str, 59)
        if start_clock is None or end_clock is None:
            return False
        start_time = time(start_clock[0], start_clock[1])
        # End time includes seconds for full-minute coverage
        end_time = time(*end_clock)

        # Whole seconds: the end second is included up to its last fraction, so
        # that "22:00-23:59" and "00:00-06:59" leave no gap at 23:59:59.x
        now = dt_util.now().time().replace(microsecond=0)

        # Same start and end (HH:MM) means all day
        if (start_time.hour, start_time.minute) == (end_time.hour, end_time.minute):
            return True

        if start_time <= end_time:
            return start_time <= now <= end_time
        else:
            return now >= start_time or now <= end_time

    def _sun_moment(self, condition: Condition, event_fn) -> float | None:
        """Today's sun event + offset (timestamp), None when unknown or misconfigured."""
        offset, event_time = _offset(condition), event_fn(self.hass)
        return None if offset is None or event_time is None else event_time + offset * 60

    def _eval_time_after_sun_event(self, condition: Condition, event_fn) -> bool:
        """Whether today's sun event + offset has passed."""
        moment = self._sun_moment(condition, event_fn)
        return moment is not None and dt_util.now().timestamp() >= moment

    def _eval_time_before_sun_event(self, condition: Condition, event_fn) -> bool:
        """Whether today's sun event + offset is still to come.

        Offset -60 of time_before_sunset means "until 60 min before sunset".
        """
        moment = self._sun_moment(condition, event_fn)
        return moment is not None and dt_util.now().timestamp() < moment

    def _eval_time_after_evening_event(
        self, condition: Condition, evening_fn, morning_fn, event: str
    ) -> bool:
        """time_after_sunset / time_after_dusk: from (event + offset) until the morning event.

        Comparing against today's evening event only made the condition turn
        false at midnight, so a night rule stopped matching (and a
        lower-priority rule could take over) in the middle of the night. After
        midnight it stays true until today's sunrise / dawn as long as
        yesterday's event (sunset / dusk) + offset has passed.
        """
        if self._eval_time_after_sun_event(condition, evening_fn):
            return True
        offset = _offset(condition)
        morning, yesterday = morning_fn(self.hass), get_sun_event_time(self.hass, event, -1)
        if offset is None or morning is None or yesterday is None:
            return False
        return yesterday + offset * 60 <= dt_util.now().timestamp() < morning

    def _eval_time_before_morning_event(
        self, condition: Condition, morning_fn, evening_fn
    ) -> bool:
        """time_before_sunrise / time_before_dawn, spanning the night.

        Mirror of time_after_sunset / time_after_dusk: true from the evening
        event (sunset / dusk) until the next morning event + offset, not only
        between midnight and the morning event.
        """
        if _offset(condition) is None:
            return False  # misconfigured: never met, also in the evening
        if self._eval_time_before_sun_event(condition, morning_fn):
            return True
        evening = evening_fn(self.hass)
        return evening is not None and dt_util.now().timestamp() >= evening

    def _configured_offsets(
        self, condition_type: ConditionType, project_id: str | None
    ) -> list[int]:
        """Offsets (minutes) of the conditions of this type in the enabled rules.

        Only the rules of the project count: projects never affect each other.
        Read from storage on each call (a few rules, cheap): always in step
        with the configured rules.
        """
        offsets: list[int] = []
        for rule in self.storage.rules.values():
            if not rule.enabled or rule.project_id != project_id:
                continue
            offsets += [
                offset for cond in rule.conditions
                if cond.type == condition_type and (offset := _offset(cond)) is not None
            ]
        return offsets

    def _eval_time_after_morning_event(
        self, condition: Condition, morning_fn, evening_fn,
        closing_type: ConditionType, project_id: str | None,
    ) -> bool:
        """time_after_sunrise / time_after_dawn: a daytime window.

        True from (today's morning event + offset) until today's evening
        event (sunset / dusk) EXTENDED by the largest positive offset of the
        night condition taking over (closing_type: time_after_sunset /
        time_after_dusk) in the enabled rules of the project. Without it, a closing rule
        "after dusk +15" left 15 minutes where neither matched and a
        low-priority fallback rule won. Without positive offsets it ends at
        the evening event: the exact complement of time_before_sunrise /
        time_before_dawn. Staying true until midnight overlapped the night
        conditions in the evening. Unknown events (polar day/night) give
        False, reported as unknown for NOT.
        """
        if not self._eval_time_after_sun_event(condition, morning_fn):
            return False
        evening = evening_fn(self.hass)
        if evening is None:
            return False
        extension = max([0, *self._configured_offsets(closing_type, project_id)])
        return dt_util.now().timestamp() < evening + extension * 60

    def _eval_time_before_evening_event(
        self, condition: Condition, evening_fn, morning_fn,
        night_type: ConditionType, project_id: str | None,
    ) -> bool:
        """time_before_sunset / time_before_dusk: a daytime window.

        True from today's morning event (sunrise / dawn) until (today's
        evening event + offset). The start is brought FORWARD by the largest
        negative offset of the night condition ending in the morning
        (night_type: time_before_sunrise / time_before_dawn) in the enabled
        rules of the project, so "before sunrise -15" followed by this condition leaves no
        gap. Without negative offsets it starts at the morning event: the
        exact complement of time_after_sunset / time_after_dusk. Being true
        from midnight overlapped the night conditions before sunrise.
        Unknown events (polar day/night) give False, reported as unknown
        for NOT.
        """
        if not self._eval_time_before_sun_event(condition, evening_fn):
            return False
        morning = morning_fn(self.hass)
        if morning is None:
            return False
        lead = -min([0, *self._configured_offsets(night_type, project_id)])
        return dt_util.now().timestamp() >= morning - lead * 60

    def _eval_state_is(self, condition: Condition) -> bool:
        """Evaluate state_is condition."""
        entity_id = condition.params.get("entity_id") or condition.params.get("entity")
        expected_state = condition.params.get("state")

        if not entity_id or expected_state is None:
            return False

        state = self.hass.states.get(entity_id)
        if state is None:
            return False

        return state.state == str(expected_state)

    def _eval_numeric_state(
        self, condition: Condition, *, update_state: bool = True
    ) -> bool:
        """Evaluate numeric_state condition.

        Compares any numeric entity (illuminance, humidity, power, price)
        against a value. Unlike temperature_above/below the deadband is not
        the global degree-based setting -- the sensor's unit is unknown, so
        the buffer comes from the condition itself (0 = off).
        """
        entity_id = condition.params.get("entity_id") or condition.params.get("entity")
        raw_value = condition.params.get("value")
        if not entity_id or raw_value is None:
            return False

        state = self.hass.states.get(entity_id)
        if state is None:
            return False

        try:
            current = _finite(state.state)
            threshold = _finite(raw_value)
            hysteresis = _finite(condition.params.get("hysteresis") or 0)
        except (ValueError, TypeError):
            return False

        above = str(condition.params.get("operator", "above")) != "below"
        return self._threshold_with_hysteresis(
            entity_id, current, threshold,
            above=above, update_state=update_state, hysteresis=hysteresis,
        )

    def _eval_weather_is(self, condition: Condition) -> bool:
        """Evaluate weather_is condition.

        Checks if current weather matches expected conditions.
        Supports: sunny, cloudy, rainy, snowy, windy, clear
        """
        # Panel sends "weather" as string or list, legacy uses "states" list
        weather_val = condition.params.get("weather")
        if isinstance(weather_val, list):
            expected_states = weather_val
        elif weather_val:
            expected_states = [weather_val]
        else:
            expected_states = condition.params.get("states", [])
        if isinstance(expected_states, str):
            expected_states = [expected_states]

        weather_entity = condition.params.get("entity") or self.storage.weather_entity
        if not weather_entity:
            return False

        state = self.hass.states.get(weather_entity)
        if state is None:
            return False

        current_weather = state.state.lower()

        for raw_expected in expected_states:
            expected = raw_expected.lower()
            mapped = _WEATHER_MAP.get(expected, set())
            if current_weather in mapped or expected == current_weather:
                return True

        return False

    def _eval_day_of_week(self, condition: Condition) -> bool:
        """Evaluate day_of_week condition."""
        days = condition.params.get("days", [])
        if not days:
            return True  # No restriction = any day
        day_map = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
        today = dt_util.now().weekday()
        return any(day_map.get(d.lower(), -1) == today for d in days)

    def _eval_workday(self, condition: Condition) -> bool:
        """Evaluate workday condition."""
        entity_id = condition.params.get("entity_id") or self.storage.workday_sensor
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unavailable", "unknown"):
            return False
        expected = condition.params.get("state") or "on"
        return state.state == expected
