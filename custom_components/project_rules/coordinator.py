"""Data update coordinator for Project Rules."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from datetime import timedelta
from time import monotonic
from typing import TYPE_CHECKING, Any

from homeassistant.components.logbook import async_log_entry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import i18n
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOG_EVENT_RULE,
    LOG_EVENT_SCENARIO,
    LOG_EVENT_STATUS,
    NOTIFIED_RULES_KEY,
    NOTIFY_SINCE_KEY,
    REFRESH_COOLDOWN,
    RULE_SINCE_KEY,
    SCENARIO_CHOICE_KEY,
    SCENARIO_SINCE_KEY,
    SIGNAL_DATA_UPDATED,
    STARTUP_GRACE_PERIOD,
)
from .engine import RuleEngine
from .executor import CommandExecutor
from .latch import LatchMixin
from .models import SCENARIO_MODE_AUTO, Rule, RuleMatch
from .notify import Notifier, default_text
from .storage import ActivityLogStorage, RulesStorage
from .sun import SUN_ENTITY_ID
from .target_notify import TargetNotices

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# Delay after a time condition boundary before evaluating (seconds)
TIME_CHANGE_MARGIN = 0.2


def _wall_now() -> float:
    """Wall clock (timestamp): the time Home Assistant was stopped counts."""
    return dt_util.utcnow().timestamp()


def _since_ts(entry: Any) -> float | None:
    """Start timestamp of a NOTIFY_SINCE_KEY entry, None when malformed."""
    if (
        isinstance(entry, list) and len(entry) == 2
        and all(isinstance(x, int | float) and not isinstance(x, bool) for x in entry)
    ):
        return float(entry[0])
    return None


class RulesCoordinator(LatchMixin, DataUpdateCoordinator[dict[str, Any]]):
    """Coordinate rule evaluation.

    Each cycle tells which rule wins for each target; the executor sends the
    commands of the rules that start to win.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        storage: RulesStorage,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
        config_entry: ConfigEntry | None = None,
    ) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
            config_entry=config_entry,
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=REFRESH_COOLDOWN, immediate=True
            ),
        )
        self.storage = storage
        self.engine = RuleEngine(hass, storage)
        self.engine.stable_max_gap = max(180.0, 3.0 * scan_interval)
        self.executor = CommandExecutor(self)
        self.notifier = Notifier(self)
        # Targets changed outside their rule, and taken back (grouped)
        self.target_notices = TargetNotices(self)
        # Projects whose scenario was just changed by the automatic selection
        self._auto_switched: set[str] = set()
        # Integration version shown in the panel, set by async_setup_api()
        self.version: str = "0"
        self.log_storage: ActivityLogStorage | None = None
        self._tracked_entities: set[str] = set()
        self._unsub_state_change: list[Any] = []
        self._unsub_update_listener: Any = None
        self._unsub_ha_stop: Any = None
        self._unsub_grace_end: Any = None
        self._unsub_time_change: Any = None
        # Next start notification sent after a delay (see _schedule_notify_delay)
        self._unsub_notify_delay: Any = None
        # Home Assistant is shutting down: integrations disconnect and report
        # false states (a media player "off"), so nothing is evaluated
        self._ha_stopping: bool = False
        # The entry is being unloaded, or Home Assistant stopped
        self._closing: bool = False
        self._last_matching_rules: dict[str, str | None] = {}
        # Active scenario of each project at the previous update
        self._last_scenarios: dict[str, str | None] = {}
        # Targets held by a safety rule with manual re-arm (target -> rule id)
        self._safety_latched: dict[str, str] = {}
        self._startup_time: float = monotonic()

    async def async_setup(self) -> None:
        """Set up the coordinator."""
        await self.storage.async_load()
        self._restore_latches()
        self.executor.restore()
        self.engine.restore_stable()
        self._setup_state_tracking()
        self._unsub_update_listener = self.async_add_listener(self._fire_update_event)
        self._unsub_ha_stop = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._async_on_ha_stop
        )
        # Commands may start right after the grace period (+1 s: just past it)
        self._unsub_grace_end = async_call_later(
            self.hass, STARTUP_GRACE_PERIOD + 1, self._async_on_grace_end
        )

    @callback
    def _async_on_grace_end(self, _now: Any) -> None:
        self._unsub_grace_end = None
        self._schedule_refresh()

    @callback
    def _async_on_ha_stop(self, _event: Event) -> None:
        """Suspend the evaluation until Home Assistant restarts."""
        self._unsub_ha_stop = None  # fired once: nothing left to remove
        self._ha_stopping = True
        self.executor.suspend()
        self._closing = True
        # Not a background task: Home Assistant waits for it before stopping
        self.hass.async_create_task(self.target_notices.async_flush(), f"{DOMAIN}_flush")
        _LOGGER.info("Home Assistant is stopping: rule evaluation suspended")
        self._log(LOG_EVENT_STATUS, None, "Home Assistant stopping: rule evaluation suspended",
                  {"key": "ha_stopping"})

    @callback
    def _fire_update_event(self) -> None:
        """Notify panel subscriptions (WebSocket) of data changes."""
        async_dispatcher_send(self.hass, SIGNAL_DATA_UPDATED)

    @property
    def in_startup_grace(self) -> bool:
        """Whether the startup grace period (sensor stabilisation) is running."""
        return (monotonic() - self._startup_time) < STARTUP_GRACE_PERIOD

    # ------------------------------------------------------------------
    # State tracking
    # ------------------------------------------------------------------

    def _entities_to_track(self) -> set[str]:
        """Entities whose changes may change the result of a rule."""
        entities: set[str] = {SUN_ENTITY_ID}
        for ref in (
            self.storage.outdoor_temp_sensor,
            self.storage.weather_entity,
            self.storage.workday_sensor,
        ):
            if ref:
                entities.add(ref)
        for rule in [*self.storage.rules.values(), *self.storage.selection_rules()]:
            for condition in rule.conditions:
                # The panel stores entities under "entity_id" (state_is,
                # numeric_state, workday); "sensor"/"entity" are also read.
                for key in ("sensor", "entity", "entity_id"):
                    ref = condition.params.get(key)
                    if isinstance(ref, str) and ref:
                        entities.add(ref)
        # Entities referenced by native Home Assistant conditions (incl. templates),
        # and by the templates of the actions (a new value is sent again)
        return entities | self.engine.ha_condition_entities() | self.executor.template_entities()

    def _setup_state_tracking(self) -> None:
        """Listen to the entities that are not tracked yet."""
        new_entities = self._entities_to_track() - self._tracked_entities
        if not new_entities:
            return
        self._unsub_state_change.append(
            async_track_state_change_event(
                self.hass, list(new_entities), self._async_on_state_change
            )
        )
        self._tracked_entities.update(new_entities)

    def _clear_state_tracking(self) -> None:
        """Remove every state listener."""
        for unsub in self._unsub_state_change:
            unsub()
        self._unsub_state_change.clear()
        self._tracked_entities.clear()

    def refresh_state_tracking(self) -> None:
        """Rebuild the tracking and drop stale runtime state after a config change."""
        self._clear_state_tracking()
        targets = set(self.storage.target_ids)
        for target_id in set(self._last_matching_rules) - targets:
            self._last_matching_rules.pop(target_id)
        since = self.storage.read_state(RULE_SINCE_KEY, dict) or {}
        self.storage.write_state(RULE_SINCE_KEY, {t: entry for t, entry in since.items() if t in targets} or None)
        self.engine.forget_missing_rules()
        self._forget_latches_except(targets)
        self.executor.forget_targets_except(targets)
        self._setup_state_tracking()

    @callback
    def _async_on_state_change(self, _event: Event) -> None:
        """Re-evaluate the rules when a tracked entity changes."""
        if not self._ha_stopping:
            self._schedule_refresh()

    @callback
    def _schedule_refresh(self) -> None:
        """Request a debounced refresh from a callback.

        The task belongs to the config entry, so it is cancelled on unload
        instead of outliving the coordinator.
        """
        self.async_create_task(self.async_request_refresh(), f"{DOMAIN}_refresh")

    def async_create_task(
        self, coro: Coroutine[Any, Any, None], name: str
    ) -> asyncio.Task[None]:
        """Run a coroutine in the background, until the entry is unloaded."""
        # Closing: the tasks of the entry are cancelled, those awaited here are not
        if self.config_entry is None or self._closing:
            return self.hass.async_create_background_task(coro, name, eager_start=False)
        return self.config_entry.async_create_background_task(
            self.hass, coro, name, eager_start=False
        )

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        """Find the winning rule of each target."""
        if self._ha_stopping:
            return self.data or self._empty_result()
        # Compile native Home Assistant conditions (async) so the rule
        # evaluation below can run them synchronously; track new entities.
        try:
            if await self.engine.async_prepare_ha_conditions():
                self._setup_state_tracking()
        except Exception:
            _LOGGER.exception("Failed to prepare Home Assistant conditions")
        if self._closing:
            # Unloaded meanwhile: release what was just compiled and followed
            self._clear_state_tracking()
            self.engine.unload()
            return self.data or self._empty_result()

        in_grace = self.in_startup_grace
        self.engine.settling = in_grace
        if not in_grace:
            self._select_scenarios()
        self._log_scenario_changes()

        result = self._empty_result()
        projects = self.storage.projects
        with self.engine.one_cycle():
            matches = {
                target_id: self.engine.evaluate(
                    target_id,
                    # Automation or project off: only safety rules are considered
                    safety_only=not (
                        self.storage.enabled and projects[self.storage.targets[target_id]].enabled
                    ),
                )
                for target_id in self.storage.target_ids
            }
        for target_id in self.storage.target_ids:
            project_id = self.storage.targets[target_id]
            match, rearm_blocked = self._apply_safety_latch(target_id, matches[target_id], in_grace)
            if match is not None:
                result["active_rules"].setdefault(match.rule_id, []).append(target_id)
            self._log_rule_change(target_id, match)
            if not in_grace:
                self.executor.process(target_id, match)
            result["targets"][target_id] = {
                "project_id": project_id,
                "rule_id": match.rule_id if match else None,
                "rule_name": match.rule_name if match else None,
                "safety": bool(match and match.safety),
                "no_action": bool(match and match.no_action),
                "safety_latched": self._safety_latched.get(target_id),
                "rearm_blocked": rearm_blocked,
                "since": self._since_iso(RULE_SINCE_KEY, target_id),
            }
        self._schedule_time_change()
        if not in_grace:
            # Before end_cycle(): the first cycle after an import only records
            self._notify_rule_changes(result["active_rules"])
            self.executor.end_cycle()
        return result

    def _schedule_time_change(self) -> None:
        """Evaluate again right when a time-of-day condition may change."""
        self._cancel_time_change()
        try:
            moment = self.engine.next_time_change(dt_util.utcnow().timestamp())
        except Exception:
            _LOGGER.exception("Failed to compute the next time condition change")
            return
        if moment is None:
            return
        # Just past the moment: the conditions compare with ">=" / "<"
        when = dt_util.utc_from_timestamp(moment + TIME_CHANGE_MARGIN)
        self._unsub_time_change = async_track_point_in_utc_time(
            self.hass, self._async_on_time_change, when
        )

    @callback
    def _async_on_time_change(self, _now: Any) -> None:
        self._unsub_time_change = None
        if not self._ha_stopping:
            self._schedule_refresh()

    def _cancel_time_change(self) -> None:
        if self._unsub_time_change:
            self._unsub_time_change()
            self._unsub_time_change = None

    # ------------------------------------------------------------------
    # Automatic scenario selection
    # ------------------------------------------------------------------

    def _select_scenarios(self) -> None:
        """Activate the scenario chosen by the automatic selection of each project.

        The first entry whose conditions are met wins, else the default
        scenario. Only a new choice is applied: a scenario chosen by hand
        meanwhile stays until the selection chooses another one. Projects
        switched off (or the whole automation) choose nothing.
        """
        storage = self.storage
        if not storage.enabled:
            return
        choices = storage.state_dict(SCENARIO_CHOICE_KEY)
        for project_id, project in storage.projects.items():
            if project.scenario_mode != SCENARIO_MODE_AUTO or not project.enabled:
                continue
            own = storage.scenarios_of(project_id)
            wanted: str | None = None
            # Every entry is evaluated: their stability durations keep counting
            for rule, choice in zip(project.selection_rules(), project.scenario_selection, strict=True):
                if self.engine.selection_matches(rule) and wanted is None and choice.scenario_id in own:
                    wanted = choice.scenario_id
            if wanted is None and project.default_scenario_id in own:
                wanted = project.default_scenario_id
            if wanted is None or choices.get(project_id) == wanted:
                continue
            choices[project_id] = wanted
            storage.schedule_save()
            if storage.active_scenario_of(project_id) != wanted:
                _LOGGER.info("[%s] Scenario chosen automatically: %s", project.name, wanted)
                storage.set_active_scenario(wanted)
                self._auto_switched.add(project_id)

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------

    def _frozen(self, rule: Rule) -> bool:
        """Rule switched off, or of a project switched off (or of the
        switched-off automation) unless it is a safety rule."""
        project = self.storage.projects.get(rule.project_id)
        return project is None or not rule.enabled or (
            not rule.safety and not (self.storage.enabled and project.enabled)
        )

    def _acting_rules(self, active_rules: dict[str, list[str]], previous: set[str]) -> set[str]:
        """Rules acting now: winning a target, or matching without any target.

        A frozen rule (see _frozen) keeps its previous state: switching
        something off notifies nothing.
        """
        storage = self.storage
        acting = {rid for rid in active_rules if rid in storage.rules}
        for rule_id, rule in storage.rules.items():
            if rule.project_id not in storage.projects:
                continue
            if self._frozen(rule):
                acting.discard(rule_id)
                if rule_id in previous:
                    acting.add(rule_id)
                continue
            if rule.notify and not rule.target_ids and self.engine.rule_matches(rule):
                acting.add(rule_id)
        return acting

    def _notify_rule_changes(self, active_rules: dict[str, list[str]]) -> None:
        """Notify the rules that start or stop acting (see Rule.notify).

        A start notification with a delay is sent once the rule has acted
        that long without a break; the end is always notified right away.
        """
        storage = self.storage
        stored = storage.read_state(NOTIFIED_RULES_KEY, list)
        previous = set(stored or ())
        acting = self._acting_rules(active_rules, previous)
        storage.write_state(NOTIFIED_RULES_KEY, sorted(acting))
        since = storage.state_dict(NOTIFY_SINCE_KEY)
        if stored is None:
            since.clear()
        now = _wall_now()
        # Configuration just imported or store without this state: record only
        if stored is not None and not self.executor.in_baseline(None):
            for rule_id in sorted(acting - previous):
                if self.executor.in_baseline(storage.rules[rule_id].project_id):
                    continue
                since[rule_id] = [now, 0]
                self._notify_rule(
                    storage.rules[rule_id], True, active_rules.get(rule_id, []),
                    [n for n in storage.rules[rule_id].notify if n["on_start"] and not n["start_delay"]],
                )
            for rule_id in sorted(previous - acting):
                rule = storage.rules.get(rule_id)
                started = since.get(rule_id)
                if rule is not None:
                    self._notify_rule(
                        rule, False, rule.target_ids, [n for n in rule.notify if n["on_end"]],
                        _since_ts(started),
                    )
        for rule_id in [rid for rid in since if rid not in acting or not _since_ts(since[rid])]:
            del since[rule_id]
        self._notify_delayed(since, active_rules, now)
        if acting - previous or previous - acting:
            storage.schedule_save()

    def _notify_delayed(self, since: dict[str, Any], active_rules: dict[str, list[str]], now: float) -> None:
        """Send the start notifications whose delay is over, then wait for the next."""
        self._cancel_notify_delay()
        upcoming: list[float] = []
        for rule_id, entry in since.items():
            rule = self.storage.rules[rule_id]
            delays = [n["start_delay"] for n in rule.notify if n["on_start"] and n["start_delay"] > entry[1]]
            if not delays:
                continue
            if self._frozen(rule):
                # Switched off meanwhile: these are dropped, not sent later
                entry[1] = max(delays)
                self.storage.schedule_save()
                continue
            due = [d for d in delays if entry[0] + d * 60 <= now]
            if due:
                self._notify_rule(
                    rule, True, active_rules.get(rule_id, []),
                    [n for n in rule.notify if n["on_start"] and n["start_delay"] in due],
                )
                entry[1] = max(due)
                self.storage.schedule_save()
            upcoming += [entry[0] + d * 60 for d in delays if d not in due]
        if upcoming:
            when = dt_util.utc_from_timestamp(min(upcoming) + TIME_CHANGE_MARGIN)
            self._unsub_notify_delay = async_track_point_in_utc_time(
                self.hass, self._async_on_notify_delay, when
            )

    @callback
    def _async_on_notify_delay(self, _now: Any) -> None:
        self._unsub_notify_delay = None
        if not self._ha_stopping:
            self._schedule_refresh()

    def _cancel_notify_delay(self) -> None:
        if self._unsub_notify_delay:
            self._unsub_notify_delay()
            self._unsub_notify_delay = None

    def _notify_rule(
        self, rule: Rule, started: bool, targets: list[str],
        notifications: list[dict[str, Any]], since: float | None = None,
    ) -> None:
        """Send notifications of a rule; since: start of the rule, for {minutes} at the end."""
        if not notifications:
            return
        values = {
            **self._notify_values(rule, targets),
            "minutes": "" if since is None else str(round((_wall_now() - since) / 60)),
        }
        for notify in notifications:
            message = notify["message"] if started else (notify["message_end"] or notify["message"])
            if started:
                values = {**values, "minutes": str(notify["start_delay"])}
            elif since is None and "{minutes}" in message:
                # Start not seen (acting before an import or an update): no
                # duration to give, the default text is used instead
                message = ""
            self.notifier.send(
                notify["channels"],
                notify["title"] or default_text(self, "notify_title"),
                message or default_text(self, "notify_rule_start" if started else "notify_rule_end"),
                values,
                {"rule_id": rule.id, "rule_name": rule.name, "moment": "start" if started else "end"},
            )

    def _notify_values(self, rule: Rule, targets: list[str]) -> dict[str, str]:
        """{placeholders} common to every notification of a rule."""
        project = self.storage.projects.get(rule.project_id)
        scenario = self.storage.scenarios.get(self.storage.active_scenario_of(rule.project_id) or "")
        return {
            "project": project.name if project else "",
            "scenario": scenario.name if scenario else "",
            "rule": rule.name,
            "targets": self.notifier.entity_names(targets),
        }

    @callback
    def notify_target(self, rule_id: str, moment: str, target_id: str, info: dict[str, Any]) -> None:
        """A target was changed outside its rule ("change") or taken back ("resume")."""
        if not self._closing:
            self.target_notices.add(rule_id, moment, target_id, info)

    def notify_rule_moment(
        self, rule: Rule, moment: str, targets: list[str],
        notifications: list[dict[str, Any]], message_key: str, values: dict[str, str],
    ) -> list[asyncio.Task[Any]]:
        """Send the notifications of a rule for its targets (see target_notify)."""
        tasks: list[asyncio.Task[Any]] = []
        values = {**self._notify_values(rule, targets), "minutes": "", **values}
        for notify in notifications:
            tasks += self.notifier.send(
                notify["channels"],
                notify["title"] or default_text(self, "notify_title"),
                notify.get(message_key) or default_text(self, f"notify_rule_{moment}"),
                values,
                {"rule_id": rule.id, "rule_name": rule.name, "moment": moment},
            )
        return tasks

    def _empty_result(self) -> dict[str, Any]:
        """Result of a cycle without any target."""
        return {"targets": {}, "active_rules": {}}

    def get_active_rules(self) -> dict[str, list[str]]:
        """Currently winning rules: {rule_id: [target ids]}."""
        return (self.data or {}).get("active_rules", {})

    def get_live_targets(self) -> dict[str, dict[str, Any]]:
        """Live result of each target (see _async_update_data)."""
        return (self.data or {}).get("targets", {})

    def rename_rule_references(self, old_id: str, new_id: str) -> None:
        """Follow a rule id rename in runtime state (no spurious rule change)."""
        for mapping in (self._last_matching_rules, self._safety_latched):
            for key, value in mapping.items():
                if value == old_id:
                    mapping[key] = new_id
        self._persist_latches()
        self.engine.rename_rule(old_id, new_id)
        self.executor.rename_rule(old_id, new_id)
        self.target_notices.rename_rule(old_id, new_id)
        notified = self.storage.read_state(NOTIFIED_RULES_KEY, list) or []
        if old_id in notified:
            self.storage.write_state(
                NOTIFIED_RULES_KEY, sorted(new_id if rid == old_id else rid for rid in notified)
            )
        for entry in (self.storage.read_state(RULE_SINCE_KEY, dict) or {}).values():
            if isinstance(entry, list) and entry and entry[0] == old_id:
                entry[0] = new_id
        since = self.storage.read_state(NOTIFY_SINCE_KEY, dict) or {}
        if old_id in since:
            since[new_id] = since.pop(old_id)
        self.storage.schedule_save()
        for live in self.get_live_targets().values():
            for key in ("rule_id", "safety_latched"):
                if live.get(key) == old_id:
                    live[key] = new_id
        active = self.get_active_rules()
        if old_id in active:
            active[new_id] = active.pop(old_id)

    # ------------------------------------------------------------------
    # Activity log and logbook
    # ------------------------------------------------------------------

    def _log(
        self, event_type: str, target_id: str | None = None,
        message: str = "", data: dict[str, Any] | None = None,
    ) -> None:
        """Add an activity log entry if log_storage is available."""
        if self.log_storage:
            self.log_storage.add_entry(
                event_type, target_id, message, data, self.find_project(target_id, data or {})
            )

    def find_project(
        self, target_id: str | None, data: dict[str, Any]
    ) -> tuple[str, str] | None:
        """Project (id, name) of a log entry: its own, its rule's or its target's."""
        rule = self.storage.rules.get(data.get("rule_id") or "")
        project_id = (
            data.get("project_id") or (rule.project_id if rule else None)
            or self.storage.targets.get(target_id or "")
        )
        project = self.storage.projects.get(project_id or "")
        return (project.id, project.name) if project else None

    def _logbook(self, message: str) -> None:
        """Write an entry to the HA logbook when enabled in settings."""
        if not self.storage.logbook_enabled:
            return
        async_log_entry(
            self.hass, i18n.text(self.hass, "logbook_name"), message, domain=DOMAIN
        )

    def _log_scenario_changes(self) -> None:
        """Log the projects whose active scenario changed.

        Checked once per update, so every way of switching (select entity,
        service, panel, import) is covered. The first update after startup,
        or after the creation of a project, only records its scenario.
        """
        storage = self.storage
        previous = self._last_scenarios
        self._last_scenarios = {pid: storage.active_scenario_of(pid) for pid in storage.projects}
        auto, self._auto_switched = self._auto_switched, set()
        self._record_since(SCENARIO_SINCE_KEY, self._last_scenarios)

        def name(scenario_id: str) -> str:
            scenario = storage.scenarios.get(scenario_id)
            return scenario.name if scenario else scenario_id

        for project_id, current in self._last_scenarios.items():
            old = previous.get(project_id)
            if old is None or current is None or old == current:
                continue
            project = storage.projects[project_id].name
            _LOGGER.info("[%s] Scenario changed: %s -> %s", project, old, current)
            self._log(LOG_EVENT_SCENARIO, None, f"{project}: {name(old)} -> {name(current)}",
                      {"key": "scenario_change", "project": project, "project_id": project_id,
                       "from": name(old), "to": name(current), "from_id": old, "to_id": current,
                       "auto": project_id in auto})
            self._logbook(i18n.text(
                self.hass, "scenario_changed", project=project, scenario=name(current)
            ))
            notify = storage.projects[project_id].notify
            if notify and not self.executor.in_baseline(project_id):
                self.notifier.send(
                    notify["channels"],
                    notify["title"] or default_text(self, "notify_title"),
                    notify["message"] or default_text(self, "notify_scenario"),
                    {"project": project, "scenario": name(current), "previous": name(old)},
                    {"project_id": project_id, "moment": "scenario"},
                )

    def _record_since(
        self, key: str, current: dict[str, str | None], *, prune: bool = True
    ) -> None:
        """Record when each item got its current value (kept across restarts).

        prune: current holds every item, the others are forgotten.
        """
        since = self.storage.state_dict(key)
        changed = False
        if prune:
            for item in set(since) - set(current):
                since.pop(item)
                changed = True
        now = _wall_now()
        for item, value in current.items():
            entry = since.get(item)
            if value is None:
                changed = since.pop(item, None) is not None or changed
            elif not (isinstance(entry, list) and len(entry) == 2 and entry[0] == value):
                since[item] = [value, now]
                changed = True
        if changed:
            self.storage.schedule_save()

    def _since_iso(self, key: str, item: str) -> str | None:
        """When an item got its current value (ISO), None when unknown."""
        entry = (self.storage.read_state(key, dict) or {}).get(item)
        if not (isinstance(entry, list) and len(entry) == 2):
            return None
        try:
            return dt_util.utc_from_timestamp(float(entry[1])).isoformat()
        except (TypeError, ValueError, OverflowError, OSError):
            return None

    def scenario_since(self, project_id: str) -> str | None:
        """Since when a project has its active scenario (ISO)."""
        return self._since_iso(SCENARIO_SINCE_KEY, project_id)

    def _log_rule_change(self, target_id: str, match: RuleMatch | None) -> None:
        """Write a new winning rule of a target to the activity log."""
        rule_id = match.rule_id if match else None
        # Every cycle, so an entry left from before a restart is corrected
        # too; not during the startup grace, whose winners may only last
        # until the entities are back (the stored start would be lost)
        if not self.in_startup_grace:
            self._record_since(RULE_SINCE_KEY, {target_id: rule_id}, prune=False)
        if rule_id == self._last_matching_rules.get(target_id):
            return
        self._last_matching_rules[target_id] = rule_id
        if match is None:
            return
        self._log(LOG_EVENT_RULE, target_id, match.rule_name,
                  {"key": "rule_no_action" if match.no_action else "rule",
                   "rule_id": match.rule_id, "rule_name": match.rule_name})

    @callback
    def async_sync_entities(self) -> None:
        """Align devices and entities with the projects (added, renamed, removed)."""
        if self.config_entry is not None:
            from .entities import async_sync_registries  # entities imports this module

            async_sync_registries(self.hass, self.config_entry, self.storage)
        # The platforms add the entities of new projects
        self.async_update_listeners()

    async def async_shutdown(self) -> None:
        """Shut down coordinator."""
        if self._unsub_update_listener:
            self._unsub_update_listener()
            self._unsub_update_listener = None
        if self._unsub_ha_stop:
            self._unsub_ha_stop()
            self._unsub_ha_stop = None
        if self._unsub_grace_end:
            self._unsub_grace_end()
            self._unsub_grace_end = None
        self._cancel_time_change()
        self._cancel_notify_delay()
        self._closing = True
        # Base class: cancel the scheduled refresh and shut the debouncer
        # down, so no refresh can run any more.
        await super().async_shutdown()
        self._clear_state_tracking()
        await self.executor.async_stop()
        self.engine.unload()
        # Once nothing acts any more: this may take a few seconds
        await self.target_notices.async_flush()
        # Supersede pending debounced saves to prevent data loss
        try:
            await self.storage.async_save()
            if self.log_storage:
                await self.log_storage.async_save()
        except Exception:  # noqa: BLE001 -- the unload must go on
            _LOGGER.warning("Failed to flush pending save during shutdown")
