"""Sending the commands of the winning rules.

The commands of a rule are sent once to a target, when the rule starts to
win it. While the same rule keeps winning nothing is sent again, so manual
changes are respected -- except when a template of the data now gives
another value (e.g. a setpoint read from an input_number): the commands are
then sent again. Nothing is sent when no rule wins any more, nor while a
template has no value (its entity is unavailable): sent once it has one.

Each target has at most one job. A new winner supersedes the job: the
command being sent is awaited (it may already have taken effect), the
remaining ones are dropped, then the new commands start.

Check of the state (settings verify_*): some time after the last command,
the state of the target is compared with what the commands should give
(verify.py). Nothing moved: the commands were lost, they are sent again
(at most MAX_RESENDS times). A cover, a valve or slats that moved towards the
position asked and stopped a few percent from it is accepted, then followed
from there (verify.near_stop). The target has what the commands sent just before asked
(another rule took over before their check): the new commands were lost too.
Something else moved: the target was changed
outside the rule (by hand or by another automation), and it is left outside
the rule (settings manual_pause_*, "paused" in the code): the winners are
only recorded, until the rule takes it back (time, another rule, back to the
expected state, a safety rule, or "Resume"); the current winner is then
applied. After the check, the target stays followed: a later change outside
the rule leaves it outside too, and coming back from "unavailable" in the
wrong state sends again. Both moments may be notified (coordinator
notify_target).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, Event, State, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from .commands import (
    Command,
    ValueNotReady,
    async_service_problem,
    has_templates,
    render_command,
    template_entities,
)
from .const import (
    BASELINE_PROJECTS_KEY,
    DOMAIN,
    HANDLED_RULES_KEY,
    LOG_EVENT_COMMAND,
    PAUSE_MODE_DURATION,
    PAUSE_MODE_FIRST,
    PAUSE_MODE_RULE,
    PAUSED_TARGETS_KEY,
)
from .models import RuleMatch
from .verify import (
    Check,
    asked_by,
    expected_checks,
    mismatches,
    near_stop,
    transition_time,
    value_of,
)

if TYPE_CHECKING:
    from .coordinator import RulesCoordinator

_LOGGER = logging.getLogger(__name__)

# A failed command is sent again this many times, after this delay (seconds)
MAX_RETRIES = 2
RETRY_DELAY = 60
# A command without answer for this long counts as failed (seconds): it must
# not block the target forever
COMMAND_TIMEOUT = 30
# Commands found not applied are sent again this many times
MAX_RESENDS = 2
# Commands sent earlier and not checked (another rule took over): their effect
# is still recognized this long after (seconds), for the last few sendings
EARLIER_MAX_AGE = 600
MAX_EARLIER = 5

STATUS_RUNNING = "running"
STATUS_WAITING = "waiting"
# A template of the data has no value for now
STATUS_VALUE_WAITING = "value_waiting"
STATUS_RETRY = "retry"
STATUS_FAILED = "failed"
STATUS_PAUSED = "paused"
STATUS_UNCONFIRMED = "unconfirmed"
# Ends of the time outside the rule that may give the target back to its rule
_RESUME_REASONS = ("timeout", "match", "resumed")


def _now() -> float:
    """Current time (timestamp), for the pauses."""
    return dt_util.utcnow().timestamp()


def _plain(value: Any) -> Any:
    """A value the panel can receive as it is (JSON)."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return str(value)


def _readable(state: State | None) -> bool:
    """Whether the state of a target can be compared."""
    return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


# Still moving (covers, valves): compared once it stops
_MOVING = frozenset({"opening", "closing"})


def _settled(state: State | None) -> bool:
    """Whether the state of a target is readable and no longer moving."""
    return _readable(state) and state.state not in _MOVING


@dataclass(slots=True, eq=False)
class Job:
    """Commands being sent to a target."""

    target_id: str
    rule_id: str
    commands: list[Command]
    # Next command to send, and failures of that command
    index: int = 0
    failures: int = 0
    status: str = STATUS_RUNNING
    error: str | None = None
    superseded: bool = False
    context: Context = field(default_factory=Context)
    # Commands as sent (templates rendered), in order
    sent: list[Command] = field(default_factory=list)
    # Commands given to Home Assistant, even without answer: they may have
    # taken effect
    tried: list[Command] = field(default_factory=list)
    # Same for the sendings before this one that were not checked: [(when they
    # were replaced, commands)]. The lists are shared with their jobs: the
    # command being sent when a job is replaced is added at once
    earlier: list[tuple[float, list[Command]]] = field(default_factory=list)
    # Every command rendered at the last attempt (None: no template, or one
    # fails): once failed, sent again only when a value changes
    rendered: list[Command] | None = None
    # Ends a wait (superseded, or state change of the target)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    # Sending again commands found not applied (count)
    resends: int = 0
    # State of the target before the first command (to tell a lost command
    # from a manual change)
    before: State | None = None


@dataclass(slots=True, eq=False)
class Watch:
    """State expected on a target after its commands were sent."""

    rule_id: str
    checks: dict[str, Check]
    before: State | None
    resends: int = 0
    # As in Job
    tried: list[Command] = field(default_factory=list)
    earlier: list[tuple[float, list[Command]]] = field(default_factory=list)
    # False until the check after the delay found the expected state
    verified: bool = False
    cancel_timer: Callable[[], None] | None = None


class CommandExecutor:
    """Send the commands of the rules that start to win."""

    def __init__(self, coordinator: RulesCoordinator) -> None:
        """Initialize the executor."""
        self._coordinator = coordinator
        self._storage = coordinator.storage
        # Last winner seen for each target (None: no rule)
        self._winners: dict[str, str | None] = {}
        # Last winner whose commands need nothing more. Persisted: after a
        # restart the same winner sends nothing. None while a job is pending,
        # so that it starts again after a restart.
        self._handled: dict[str, str | None] = {}
        self._jobs: dict[str, Job] = {}
        # Rendered commands last sent to each target by its handled winner,
        # for the rules with templates: (rule id, commands)
        self._sent: dict[str, tuple[str, list[Command]]] = {}
        # Last task of each target, and every unfinished one (a superseded
        # task may still be sending a command)
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._running: set[asyncio.Task[None]] = set()
        # The next cycle only records the winners (configuration imported or
        # converted). Survives a restart: the store then has no handled rules.
        self._baseline = False
        # Same for some projects only (imported one by one); persisted
        self._baseline_projects: set[str] = set()
        self._stopped = False
        # Expected states being checked or followed, paused targets
        # (persisted: target id -> {rule_id, since, until, mode}), targets
        # whose commands were never found applied (target id -> rule id)
        self._watches: dict[str, Watch] = {}
        self._paused: dict[str, dict[str, Any]] = {}
        self._unconfirmed: dict[str, str] = {}
        # Unchecked commands of the last sending of each target, for the next one
        self._earlier: dict[str, list[tuple[float, list[Command]]]] = {}
        # Checks met by a stop beside the position asked, by key, per target
        self._stops: dict[str, dict[str, Check]] = {}
        self._state_unsubs: dict[str, Callable[[], None]] = {}
        self._pause_timers: dict[str, Callable[[], None]] = {}

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------

    def restore(self) -> None:
        """Load the winners handled before the restart."""
        stored = self._storage.read_state(HANDLED_RULES_KEY, dict)
        self._baseline = stored is None
        self._handled = {
            target_id: rule_id for target_id, rule_id in (stored or {}).items()
            if rule_id is None or isinstance(rule_id, str)
        }
        self._winners = dict(self._handled)
        self._baseline_projects = {
            p for p in self._storage.read_state(BASELINE_PROJECTS_KEY, list) or [] if isinstance(p, str)
        }
        for target_id, pause in (self._storage.read_state(PAUSED_TARGETS_KEY, dict) or {}).items():
            if isinstance(pause, dict) and isinstance(pause.get("rule_id"), str):
                self._paused[target_id] = dict(pause)
                self._track(target_id)
                self._schedule_pause_end(target_id)

    def _persist(self) -> None:
        """Write the handled winners into the store (debounced save)."""
        if self._baseline:
            return  # written by end_cycle()
        self._storage.write_state(HANDLED_RULES_KEY, dict(self._handled))

    def _set_handled(self, target_id: str, rule_id: str | None) -> None:
        self._handled[target_id] = rule_id
        self._persist()

    def in_baseline(self, project_id: str | None) -> bool:
        """Whether the next cycle only records the winners of a project (just imported)."""
        return self._baseline or project_id in self._baseline_projects

    def status(self, target_id: str) -> dict[str, Any] | None:
        """Unfinished or failed commands of a target, or its pause, for the panel."""
        pause = self._paused.get(target_id)
        if pause is not None:
            until = pause.get("until")
            return {
                "status": STATUS_PAUSED, "error": None, "rule_id": pause["rule_id"],
                "mode": pause.get("mode"),
                "until": dt_util.utc_from_timestamp(until).isoformat() if until else None,
            }
        job = self._jobs.get(target_id)
        if job is None:
            if target_id in self._unconfirmed:
                return {"status": STATUS_UNCONFIRMED, "error": None,
                        "rule_id": self._unconfirmed[target_id]}
            return None
        return {"status": job.status, "error": job.error, "rule_id": job.rule_id}

    def is_paused(self, target_id: str) -> bool:
        """Whether a target is paused after a manual change."""
        return target_id in self._paused

    def paused_targets(self) -> dict[str, dict[str, Any]]:
        """Paused targets: rule, mode and end (ISO, None until another rule wins)."""
        return {target_id: self.status(target_id) or {} for target_id in self._paused}

    def commands_for(self, rule_id: str, target_id: str) -> list[Command]:
        """Commands of a rule for a target (none for a "do nothing" rule)."""
        rule = self._storage.rules.get(rule_id)
        if rule is None or rule.no_action:
            return []
        return [action.command() for action in rule.actions if target_id in action.entity_ids]

    def forget_targets_except(self, keep: set[str]) -> None:
        """Drop the state of targets that no longer exist."""
        self._forget_targets((set(self._winners) | set(self._handled)) - keep)

    def _forget_targets(self, target_ids: set[str]) -> None:
        for target_id in target_ids:
            self._supersede(target_id)
            self._earlier.pop(target_id, None)
            self._stops.pop(target_id, None)
            self._winners.pop(target_id, None)
            self._handled.pop(target_id, None)
            self._sent.pop(target_id, None)
            self._unconfirmed.pop(target_id, None)
            self._drop_watch(target_id)
            if self._paused.pop(target_id, None) is not None:
                self._cancel_pause_timer(target_id)
                self._untrack_if_idle(target_id)
                self._persist_pauses()
        self._persist()

    def forget_rule(self, rule_id: str) -> None:
        """A rule was deleted: a new one may reuse its id."""
        for target_id, winner in list(self._winners.items()):
            if winner == rule_id:
                self._supersede(target_id)
                self._earlier.pop(target_id, None)
                self._drop_watch(target_id)
                self._unconfirmed.pop(target_id, None)
                self._winners[target_id] = None
                self._handled[target_id] = None
        self._persist()

    def rename_rule(self, old_id: str, new_id: str) -> None:
        """Follow a rule id rename (not a new winner)."""
        for mapping in (self._winners, self._handled):
            for target_id, rule_id in mapping.items():
                if rule_id == old_id:
                    mapping[target_id] = new_id
        for job in self._jobs.values():
            if job.rule_id == old_id:
                job.rule_id = new_id
        for target_id, (rule_id, commands) in list(self._sent.items()):
            if rule_id == old_id:
                self._sent[target_id] = (new_id, commands)
        for watch in self._watches.values():
            if watch.rule_id == old_id:
                watch.rule_id = new_id
        for target_id, rule_id in list(self._unconfirmed.items()):
            if rule_id == old_id:
                self._unconfirmed[target_id] = new_id
        renamed = False
        for pause in self._paused.values():
            if pause["rule_id"] == old_id:
                pause["rule_id"] = new_id
                renamed = True
        if renamed:
            self._persist_pauses()
        self._persist()

    @callback
    def reset(self) -> None:
        """Configuration replaced: the next winners send nothing.

        Called before anything else can run with the new configuration, which
        has no handled rules: a restart would not forget it either.
        """
        for target_id in list(self._jobs):
            self._supersede(target_id)
        self._earlier.clear()
        self._stops.clear()
        self._winners.clear()
        self._handled.clear()
        self._sent.clear()
        self._unconfirmed.clear()
        for target_id in list(self._watches):
            self._drop_watch(target_id)
        for target_id in list(self._paused):
            self._cancel_pause_timer(target_id)
        self._paused.clear()
        for unsub in self._state_unsubs.values():
            unsub()
        self._state_unsubs.clear()
        self._storage.write_state(PAUSED_TARGETS_KEY, None)
        self._baseline = True

    @callback
    def reset_projects(self, project_ids: set[str], target_ids: set[str]) -> None:
        """Some projects replaced: their next winners send nothing.

        target_ids: their targets, before and after. The others go on. Called
        like reset().
        """
        self._forget_targets(target_ids)
        self._baseline_projects |= project_ids
        self._storage.write_state(BASELINE_PROJECTS_KEY, sorted(self._baseline_projects))

    @callback
    def suspend(self) -> None:
        """Send nothing more (Home Assistant is stopping)."""
        self._stopped = True
        for job in self._jobs.values():
            job.wake.set()
        for watch in self._watches.values():
            if watch.cancel_timer is not None:
                watch.cancel_timer()
                watch.cancel_timer = None
        for target_id in list(self._pause_timers):
            self._cancel_pause_timer(target_id)
        for unsub in self._state_unsubs.values():
            unsub()
        self._state_unsubs.clear()

    async def async_stop(self) -> None:
        """Stop for good (unload)."""
        self.suspend()
        tasks = set(self._running)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)

    # ------------------------------------------------------------------
    # Winners
    # ------------------------------------------------------------------

    @callback
    def process(self, target_id: str, match: RuleMatch | None) -> None:
        """Handle the winner of a target; only a change sends commands."""
        rule_id = match.rule_id if match else None
        if self._stopped:
            return
        baseline = self.in_baseline(self._storage.targets.get(target_id))
        if target_id in self._paused and not baseline:
            self._process_paused(target_id, match)
            return
        if (
            not baseline
            and target_id in self._winners
            and self._winners[target_id] == rule_id
        ):
            if rule_id is not None:
                self._check_values(target_id, rule_id)
            return
        if rule_id is None or baseline:
            self._remember(target_id)
            self._supersede(target_id)
            self._drop_watch(target_id)
            self._unconfirmed.pop(target_id, None)
            self._winners[target_id] = rule_id
            self._set_handled(target_id, rule_id)
            return
        self._start(target_id, rule_id)

    def _rendered(self, rule_id: str, target_id: str) -> list[Command] | None:
        """Commands with their templates rendered now (None: none, or one fails)."""
        commands = self.commands_for(rule_id, target_id)
        if not any(has_templates(command.data) for command in commands):
            return None
        try:
            return [render_command(self._coordinator.hass, command) for command in commands]
        except ValueError:
            return None  # reported when the commands are sent

    def _check_values(self, target_id: str, rule_id: str) -> None:
        """Same winner: send again when a template now gives another value."""
        job = self._jobs.get(target_id)
        if job is not None:
            self._check_stopped_job(job)
            return
        if self._handled.get(target_id) != rule_id:
            return
        now = self._rendered(rule_id, target_id)
        if now is None:
            if not any(has_templates(c.data) for c in self.commands_for(rule_id, target_id)):
                self._sent.pop(target_id, None)
            # No value for now: the last one sent stays the reference, so
            # another value is sent when the template works again
            return
        previous = self._sent.get(target_id)
        if previous is None or previous[0] != rule_id:
            # Not sent by this run (restart, baseline): the current values
            # are the reference, nothing is sent
            self._sent[target_id] = (rule_id, now)
            return
        if now != previous[1]:
            self._log(target_id, rule_id, "value_changed", now)
            self._start(target_id, rule_id)

    def _check_stopped_job(self, job: Job) -> None:
        """Start again a job without value, or failed, when its values change."""
        if job.status not in (STATUS_VALUE_WAITING, STATUS_FAILED):
            return
        edited = self.commands_for(job.rule_id, job.target_id) != job.commands
        now = self._rendered(job.rule_id, job.target_id)
        if job.status == STATUS_VALUE_WAITING:
            again = edited or now is not None
        else:
            again = not edited and now is not None and now != job.rendered
        if again:
            self._start(job.target_id, job.rule_id, resends=job.resends)

    def template_entities(self) -> set[str]:
        """Entities read by the templates of the actions (to follow their changes)."""
        hass = self._coordinator.hass
        entities: set[str] = set()
        for rule in self._storage.rules.values():
            for action in rule.actions:
                if has_templates(action.data):
                    entities |= template_entities(hass, action.data)
        return entities

    @callback
    def end_cycle(self) -> None:
        """Every target was processed."""
        if self._baseline:
            self._baseline = False
            self._persist()
        if self._baseline_projects:
            self._baseline_projects.clear()
            self._storage.write_state(BASELINE_PROJECTS_KEY, None)

    @callback
    def execute(self, target_id: str, rule_id: str) -> None:
        """Send the commands of the current winner again (ends a pause)."""
        if not self._stopped:
            self._end_pause(target_id, "resumed", apply=False)
            self._start(target_id, rule_id)

    @callback
    def resume(self, target_id: str) -> bool:
        """End the pause of a target and apply its winner (False: not paused)."""
        if self._stopped or target_id not in self._paused:
            return False
        # Winner of the last cycle (the API refreshes just before)
        self._end_pause(target_id, "resumed")
        return True

    def _supersede(self, target_id: str) -> None:
        """End the job of a target, if any."""
        job = self._jobs.pop(target_id, None)
        if job is not None:
            job.superseded = True
            job.wake.set()

    def _remember(self, target_id: str) -> None:
        """Keep the unchecked commands of a sending about to be replaced."""
        source = self._jobs.get(target_id) or self._watches.get(target_id)
        if source is None:
            return  # nothing pending: what was kept before stays
        if isinstance(source, Watch) and source.verified:
            self._earlier.pop(target_id, None)
            return
        self._earlier[target_id] = [*source.earlier, (_now(), source.tried)][-MAX_EARLIER:]

    def _start(self, target_id: str, rule_id: str, resends: int = 0) -> None:
        """Send the commands of a rule to a target."""
        self._remember(target_id)
        self._supersede(target_id)
        self._drop_watch(target_id)
        self._unconfirmed.pop(target_id, None)
        self._winners[target_id] = rule_id
        commands = self.commands_for(rule_id, target_id)
        if not commands:
            self._set_handled(target_id, rule_id)
            return
        self._set_handled(target_id, None)
        oldest = _now() - EARLIER_MAX_AGE
        earlier = [entry for entry in self._earlier.pop(target_id, []) if entry[0] >= oldest]
        job = Job(target_id, rule_id, commands, resends=resends, earlier=earlier)
        self._jobs[target_id] = job
        previous = self._tasks.get(target_id)
        self._tasks[target_id] = task = self._coordinator.async_create_task(
            self._async_run(job, previous), f"{DOMAIN}_commands_{target_id}"
        )
        self._running.add(task)
        task.add_done_callback(lambda done: self._task_done(target_id, done))

    @callback
    def _task_done(self, target_id: str, task: asyncio.Task[None]) -> None:
        self._running.discard(task)
        if self._tasks.get(target_id) is task:
            self._tasks.pop(target_id)
        if not task.cancelled() and (err := task.exception()) is not None:
            _LOGGER.error("[%s] Unexpected error while sending commands", target_id, exc_info=err)

    # ------------------------------------------------------------------
    # Check of the state, pause after a manual change
    # ------------------------------------------------------------------

    def _track(self, target_id: str) -> None:
        """Follow the state changes of a target (checked or paused)."""
        if target_id not in self._state_unsubs and not self._stopped:
            self._state_unsubs[target_id] = async_track_state_change_event(
                self._coordinator.hass, [target_id], self._on_state
            )

    def _untrack_if_idle(self, target_id: str) -> None:
        if target_id not in self._watches and target_id not in self._paused:
            unsub = self._state_unsubs.pop(target_id, None)
            if unsub is not None:
                unsub()

    def _drop_watch(self, target_id: str) -> None:
        watch = self._watches.pop(target_id, None)
        if watch is not None:
            if watch.cancel_timer is not None:
                watch.cancel_timer()
            self._untrack_if_idle(target_id)

    def _watch(self, job: Job) -> None:
        """Commands sent: check the state of the target after the delay."""
        if not self._storage.verify_enabled:
            return
        checks = self._with_stops(job.target_id, expected_checks(job.sent))
        if not checks:
            return
        target_id = job.target_id
        watch = Watch(job.rule_id, checks, job.before, job.resends, job.tried, job.earlier)
        self._watches[target_id] = watch
        self._track(target_id)
        watch.cancel_timer = async_call_later(
            self._coordinator.hass,
            # A light still dimming is not a manual change
            self._storage.verify_delay + transition_time(job.sent),
            callback(lambda _now: self._verify(target_id, watch)),
        )

    def _with_stops(self, target_id: str, checks: dict[str, Check]) -> dict[str, Check]:
        """Checks, with the known stops of the target for the same values."""
        stops = self._stops.get(target_id, {})
        return {
            key: stop if (stop := stops.get(key)) is not None and stop.value == check.value else check
            for key, check in checks.items()
        }

    @callback
    def _verify(self, target_id: str, watch: Watch) -> None:
        """Delay over: compare the state with the expected one."""
        watch.cancel_timer = None
        if self._watches.get(target_id) is not watch or target_id in self._jobs or self._stopped:
            return
        if not self._storage.verify_enabled:
            self._drop_watch(target_id)
            return
        state = self._coordinator.hass.states.get(target_id)
        if not _settled(state):
            return  # checked when it comes back or stops (_on_state)
        before = watch.before if _readable(watch.before) else None
        # The end of what was sent just before is no manual change
        earlier = [expected_checks(commands) for _when, commands in watch.earlier]
        for check in mismatches(watch.checks, state):
            stop = near_stop(check, state, before)
            if stop and not any(asked_by(checks, check, state, before) for checks in earlier):
                watch.checks[check.key] = stop
                self._stops.setdefault(target_id, {})[check.key] = stop
        wrong = mismatches(watch.checks, state)
        if not wrong:
            watch.verified, watch.resends = True, 0
            return
        changed = [] if before is None else [
            check for check in wrong
            if value_of(state, check.key) != value_of(before, check.key)
        ]
        if any(
            not any(asked_by(checks, check, state, before) for checks in earlier)
            for check in changed
        ):
            self._manual_change(target_id, watch, state, wrong)
        else:
            self._resend(target_id, watch, "not_applied", state, wrong)

    @callback
    def _on_state(self, event: Event) -> None:
        """State change of a checked or paused target."""
        target_id = event.data["entity_id"]
        new: State | None = event.data.get("new_state")
        if self._stopped or target_id in self._jobs or not _settled(new):
            return
        if target_id in self._paused:
            self._resume_if_matching(target_id)
            return
        watch = self._watches.get(target_id)
        if watch is None:
            return
        if not self._storage.verify_enabled:
            self._drop_watch(target_id)
            return
        back = not _readable(event.data.get("old_state"))
        if not watch.verified:
            if watch.cancel_timer is not None:
                return  # not checked yet: the state may still move
            if not back:
                # The check was put off (still moving): done now
                self._verify(target_id, watch)
                return
        wrong = mismatches(watch.checks, new)
        if not wrong:
            watch.verified, watch.resends = True, 0
            return
        if back:
            # Back from unavailable in another state: it lost the commands
            self._resend(target_id, watch, "back_available", new, wrong)
        else:
            self._manual_change(target_id, watch, new, wrong)

    def _resend(
        self, target_id: str, watch: Watch, key: str, state: State | None, wrong: list[Check]
    ) -> None:
        """The commands did not take effect: send them again, a few times."""
        text = self._describe(state, wrong)
        if self._winners.get(target_id) != watch.rule_id:
            self._drop_watch(target_id)
            return
        if watch.resends >= MAX_RESENDS:
            self._drop_watch(target_id)
            self._unconfirmed[target_id] = watch.rule_id
            self._log_text(target_id, watch.rule_id, "not_applied_failed", text)
            self._coordinator.async_update_listeners()
            return
        self._log_text(target_id, watch.rule_id, key, text)
        self._start(target_id, watch.rule_id, resends=watch.resends + 1)

    def _pause_settings(self, target_id: str) -> tuple[str, int]:
        """Pause mode and length (minutes) of a target: its project, else the settings."""
        project = self._storage.projects.get(self._storage.targets.get(target_id, ""))
        override = project.manual_pause if project is not None else None
        if override:
            return override["mode"], override.get("minutes") or self._storage.manual_pause_minutes
        return self._storage.manual_pause_mode, self._storage.manual_pause_minutes

    def _manual_change(
        self, target_id: str, watch: Watch, state: State | None, wrong: list[Check]
    ) -> None:
        """The target was changed outside the rule: leave it outside for a while."""
        self._drop_watch(target_id)
        if self._winners.get(target_id) != watch.rule_id:
            return  # the rule no longer wins: nothing to leave
        text = self._describe(state, wrong)
        rule = self._storage.rules.get(watch.rule_id)
        if rule is None:
            return
        checks = {"state": state, "wrong": wrong}
        if rule.safety:
            # Respected until the next winner: a safety rule is never left
            self._log_text(target_id, watch.rule_id, "manual_change", text)
            self._coordinator.notify_target(rule.id, "change", target_id, {**checks, "mode": None})
            return
        mode, minutes = self._pause_settings(target_id)
        now = _now()
        until = now + minutes * 60 if mode in (PAUSE_MODE_DURATION, PAUSE_MODE_FIRST) else None
        self._paused[target_id] = {
            "rule_id": watch.rule_id, "since": now, "until": until, "mode": mode,
        }
        self._persist_pauses()
        self._track(target_id)
        self._schedule_pause_end(target_id)
        self._log_text(
            target_id, watch.rule_id, "manual_pause", text,
            until=dt_util.utc_from_timestamp(until).isoformat() if until else "",
        )
        self._coordinator.notify_target(
            rule.id, "change", target_id, {**checks, "mode": mode, "until": until}
        )
        self._coordinator.async_update_listeners()

    def _process_paused(self, target_id: str, match: RuleMatch | None) -> None:
        """Winner of a paused target: recorded, sent only when the pause ends."""
        pause = self._paused[target_id]
        rule_id = match.rule_id if match else None
        self._winners[target_id] = rule_id
        if match is not None and match.safety:
            self._end_pause(target_id, "safety")
        elif pause.get("mode") in (PAUSE_MODE_RULE, PAUSE_MODE_FIRST) and rule_id != pause["rule_id"]:
            self._end_pause(target_id, "rule")
        elif pause.get("until") is not None and _now() >= pause["until"]:
            self._end_pause(target_id, "timeout")
        else:
            self._resume_if_matching(target_id)

    def _expected_now(self, target_id: str, rule_id: str) -> dict[str, Check]:
        """Checks of the commands a rule would send now."""
        try:
            commands = [
                render_command(self._coordinator.hass, command)
                for command in self.commands_for(rule_id, target_id)
            ]
        except ValueError:
            return {}
        return self._with_stops(target_id, expected_checks(commands))

    def wrong_values(self, target_id: str, rule_id: str | None) -> list[dict[str, Any]]:
        """Values a rule asks now that the target does not have, for the panel."""
        state = self._coordinator.hass.states.get(target_id)
        if rule_id is None or not _readable(state):
            return []
        return [
            {"key": check.key, "value": _plain(check.value), "negate": check.negate}
            for check in mismatches(self._expected_now(target_id, rule_id), state)
        ]

    def _resume_if_matching(self, target_id: str) -> None:
        """End the pause when the target is back to what its winner wants."""
        rule_id = self._winners.get(target_id)
        if not self._storage.pause_resume_on_match or rule_id is None:
            return
        checks = self._expected_now(target_id, rule_id)
        state = self._coordinator.hass.states.get(target_id)
        # Moving, it may only pass by the expected value
        if checks and _settled(state) and not mismatches(checks, state):
            self._end_pause(target_id, "match", apply=False)
            # Nothing to send: followed again from here
            self._set_handled(target_id, rule_id)
            self._sent.pop(target_id, None)
            watch = Watch(rule_id, checks, state, verified=True)
            self._watches[target_id] = watch
            self._track(target_id)

    def _end_pause(self, target_id: str, reason: str, *, apply: bool = True) -> None:
        """End the pause of a target; apply: send the commands of its winner."""
        pause = self._paused.pop(target_id, None)
        if pause is None:
            return
        self._cancel_pause_timer(target_id)
        self._persist_pauses()
        self._log_text(target_id, pause["rule_id"], "pause_end", reason, reason=reason)
        self._untrack_if_idle(target_id)
        if reason in _RESUME_REASONS and self._winners.get(target_id) == pause["rule_id"]:
            # Taken back by the same rule (another rule notifies its own start)
            self._coordinator.notify_target(pause["rule_id"], "resume", target_id, {"reason": reason})
        if apply:
            rule_id = self._winners.get(target_id)
            if rule_id is None:
                self._set_handled(target_id, None)
            else:
                self._start(target_id, rule_id)
        self._coordinator.async_update_listeners()

    def _schedule_pause_end(self, target_id: str) -> None:
        self._cancel_pause_timer(target_id)
        until = self._paused[target_id].get("until")
        if until is None or self._stopped:
            return

        @callback
        def _expired(_now_dt: Any) -> None:
            # Ended by the next cycle (_process_paused), with the current
            # winner and after the startup delay
            self._pause_timers.pop(target_id, None)
            if target_id in self._paused and not self._stopped:
                self._coordinator.async_create_task(
                    self._coordinator.async_request_refresh(), f"{DOMAIN}_pause_end"
                )

        self._pause_timers[target_id] = async_call_later(
            self._coordinator.hass, max(0.0, until - _now()), _expired
        )

    def _cancel_pause_timer(self, target_id: str) -> None:
        cancel = self._pause_timers.pop(target_id, None)
        if cancel is not None:
            cancel()

    def _persist_pauses(self) -> None:
        self._storage.write_state(
            PAUSED_TARGETS_KEY, {target_id: dict(pause) for target_id, pause in self._paused.items()}
        )

    @staticmethod
    def _describe(state: State | None, wrong: list[Check]) -> str:
        """Expected and actual values, for the logs."""
        return ", ".join(
            f"{check.describe()} ({value_of(state, check.key)})" for check in wrong
        )

    # ------------------------------------------------------------------
    # Job
    # ------------------------------------------------------------------

    def _may_send(self, job: Job) -> bool:
        """Whether the job may still act, checked right before each command.

        The winner is only known as of the last cycle: whatever can forbid
        the command since then is checked again here.
        """
        if job.superseded or self._stopped:
            return False
        rule = self._storage.rules.get(job.rule_id)
        project = self._storage.projects.get(self._storage.targets.get(job.target_id, ""))
        if (
            rule is not None and project is not None
            and rule.enabled and not rule.no_action
            and self._coordinator.engine.rule_applies_to(rule, job.target_id)
            and (rule.safety or (self._storage.enabled and project.enabled))
        ):
            return True
        # The next cycle handles the target as a new winner
        self._remember(job.target_id)
        self._supersede(job.target_id)
        self._winners.pop(job.target_id, None)
        return False

    def _is_available(self, target_id: str) -> bool:
        state = self._coordinator.hass.states.get(target_id)
        return state is not None and state.state != STATE_UNAVAILABLE

    async def _async_run(self, job: Job, previous: asyncio.Task[None] | None) -> None:
        """Send the commands of a job, in order."""
        if previous is not None:
            # Superseded: it only finishes the command being sent
            await asyncio.wait({previous})
        while await self._async_ready(job):
            command = job.commands[job.index]
            job.rendered = self._rendered(job.rule_id, job.target_id)
            try:
                error = await async_service_problem(self._coordinator.hass, command.service)
            except Exception as err:  # noqa: BLE001 -- descriptions unreadable: not sent
                error = f"{command.service}: {str(err) or type(err).__name__}"
            if not self._may_send(job):
                return
            sent = command
            if error is None:
                try:
                    sent = render_command(self._coordinator.hass, command)
                except ValueNotReady:
                    # Kept in _jobs: started again by _check_values once the
                    # value is known (its entities are followed)
                    self._log(job.target_id, job.rule_id, "command_value_waiting", [command])
                    self._set_status(job, STATUS_VALUE_WAITING)
                    return
                except ValueError as err:
                    error = f"{command.service}: {err}"
            if error is None:
                if job.before is None:
                    job.before = self._coordinator.hass.states.get(job.target_id)
                job.tried.append(sent)
                error = await self._async_call(job, sent)
            if error is None:
                self._log(job.target_id, job.rule_id, "command_sent", [sent])
                del job.sent[job.index:]
                job.sent.append(sent)
                job.index += 1
                job.failures = 0
                job.error = None
                continue
            job.failures += 1
            job.error = error
            failed = job.failures > MAX_RETRIES
            self._log(job.target_id, job.rule_id,
                      "command_failed" if failed else "command_error", [command], error)
            if job.superseded:
                return
            if failed:
                # Kept in _jobs to show the error until the next winner
                self._set_status(job, STATUS_FAILED)
                self._set_handled(job.target_id, job.rule_id)
                return
            self._set_status(job, STATUS_RETRY)
            await self._async_sleep(job, RETRY_DELAY)
            if not job.superseded:
                # The rule may no longer win
                await self._coordinator.async_refresh()

    async def _async_ready(self, job: Job) -> bool:
        """Wait until the next command can be sent; False when the job ends."""
        while self._may_send(job):
            commands = self.commands_for(job.rule_id, job.target_id)
            if commands != job.commands:
                # Edited meanwhile: the old version is never sent
                job.commands, job.index, job.failures, job.error = commands, 0, 0, None
                job.sent.clear()
                job.earlier = [*job.earlier, (_now(), job.tried)][-MAX_EARLIER:]
                job.tried = []
            if job.index >= len(job.commands):
                self._supersede(job.target_id)
                self._set_handled(job.target_id, job.rule_id)
                if any(has_templates(command.data) for command in job.commands):
                    self._sent[job.target_id] = (job.rule_id, list(job.sent))
                else:
                    self._sent.pop(job.target_id, None)
                self._watch(job)
                self._coordinator.async_update_listeners()
                return False
            if self._is_available(job.target_id):
                self._set_status(job, STATUS_RUNNING)
                return True
            if job.status != STATUS_WAITING:
                self._log(job.target_id, job.rule_id, "command_waiting", job.commands[job.index:])
                self._set_status(job, STATUS_WAITING)
            await self._async_wait_available(job)
            if not job.superseded and not self._stopped:
                # The rule may no longer win
                await self._coordinator.async_refresh()
        return False

    async def _async_wait_available(self, job: Job) -> None:
        unsub = async_track_state_change_event(
            self._coordinator.hass, [job.target_id], callback(lambda _event: job.wake.set())
        )
        try:
            while not (job.superseded or self._stopped or self._is_available(job.target_id)):
                job.wake.clear()
                await job.wake.wait()
        finally:
            unsub()

    async def _async_sleep(self, job: Job, delay: float) -> None:
        """Wait for the delay, less when the job is superseded."""
        job.wake.clear()
        if job.superseded or self._stopped:
            return
        try:
            async with asyncio.timeout(delay):
                await job.wake.wait()
        except TimeoutError:
            pass

    async def _async_call(self, job: Job, command: Command) -> str | None:
        """Send one command to the target, return the error if any."""
        domain, _, service = command.service.partition(".")
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT):
                await self._coordinator.hass.services.async_call(
                    domain, service,
                    # The target comes last: nothing in the data can replace it
                    {**command.data, "entity_id": job.target_id},
                    blocking=True, context=job.context,
                )
        except TimeoutError:
            return f"no answer after {COMMAND_TIMEOUT} s"
        except Exception as err:  # noqa: BLE001 -- any integration error
            return str(err) or type(err).__name__
        return None

    def _set_status(self, job: Job, status: str) -> None:
        if job.status != status:
            job.status = status
            self._coordinator.async_update_listeners()

    def _log_text(
        self, target_id: str, rule_id: str, key: str, text: str, **extra: str
    ) -> None:
        """Write a check or pause event to the activity log."""
        rule = self._storage.rules.get(rule_id)
        _LOGGER.info("[%s] %s: %s", target_id, key, text)
        self._coordinator._log(
            LOG_EVENT_COMMAND, target_id, f"{key}: {text}",
            {"key": key, "rule_id": rule_id, "rule_name": rule.name if rule else rule_id,
             "commands": text, "error": "", **extra},
        )

    def _log(
        self, target_id: str, rule_id: str, key: str,
        commands: list[Command], error: str | None = None,
    ) -> None:
        """Write commands to the activity log."""
        rule = self._storage.rules.get(rule_id)
        text = " → ".join(str(command) for command in commands)
        if error:
            _LOGGER.warning("[%s] %s: %s (%s)", target_id, key, text, error)
        self._coordinator._log(
            LOG_EVENT_COMMAND, target_id, f"{key}: {text}{f' ({error})' if error else ''}",
            {"key": key, "rule_id": rule_id, "rule_name": rule.name if rule else rule_id,
             "commands": text, "error": error or ""},
        )
