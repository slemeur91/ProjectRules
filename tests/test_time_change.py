"""Evaluation right when a time-of-day condition changes (not up to 60 s late)."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.util import dt as dt_util

from custom_components.project_rules import coordinator as coordinator_mod
from custom_components.project_rules import engine as engine_mod
from custom_components.project_rules.const import STARTUP_GRACE_PERIOD
from custom_components.project_rules.coordinator import TIME_CHANGE_MARGIN, RulesCoordinator
from custom_components.project_rules.engine import RuleEngine
from custom_components.project_rules.models import Condition, ConditionType, Project, Rule, Scenario
from custom_components.project_rules.sun import get_sunset_time
from tests.helpers import PARIS, _astral_hass, act

TARGET = "light.salon"


def _rule(rule_id: str, *conditions: Condition, enabled: bool = True) -> Rule:
    return Rule(project_id="p", id=rule_id, name=rule_id, conditions=list(conditions),
                actions=act(TARGET), enabled=enabled)


def _between(start: str, end: str) -> Condition:
    return Condition(type=ConditionType.TIME_BETWEEN, params={"start_time": start, "end_time": end})


@pytest.fixture
def hass():
    return _astral_hass(*PARIS)


def _engine(hass, *rules: Rule, projects: dict | None = None) -> RuleEngine:
    storage = MagicMock()
    storage.rules = {rule.id: rule for rule in rules}
    storage.projects = projects or {}
    return RuleEngine(hass, storage)


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=dt_util.get_default_time_zone())


def _next(engine: RuleEngine, now: datetime) -> datetime | None:
    with patch("homeassistant.util.dt.now", return_value=now):
        moment = engine.next_time_change(now.timestamp())
    return None if moment is None else dt_util.as_local(dt_util.utc_from_timestamp(moment))


def _met(engine: RuleEngine, condition: Condition, when: float) -> bool:
    now = dt_util.as_local(dt_util.utc_from_timestamp(when))
    with patch("homeassistant.util.dt.now", return_value=now):
        return engine._evaluate_condition(condition, project_id="p")


class TestNextTimeChange:
    def test_start_of_a_window(self, hass) -> None:
        engine = _engine(hass, _rule("r", _between("06:00", "22:00")))
        assert _next(engine, _at("2026-12-04T05:30:10")) == _at("2026-12-04T06:00:00")

    def test_end_of_a_window_is_the_end_of_its_minute(self, hass) -> None:
        # "until 22:00" includes 22:00:59
        cond = _between("06:00", "22:00")
        engine = _engine(hass, _rule("r", cond))
        moment = _next(engine, _at("2026-12-04T21:00:00"))
        assert moment == _at("2026-12-04T22:01:00")
        # Up to the last fraction of the end second
        assert _met(engine, cond, moment.timestamp() - 0.001)
        assert not _met(engine, cond, moment.timestamp() + TIME_CHANGE_MARGIN)

    def test_tomorrow_after_the_last_boundary(self, hass) -> None:
        engine = _engine(hass, _rule("r", _between("23:30", "23:45")))
        # Midnight comes first (calendar conditions, "today's" sun events)
        assert _next(engine, _at("2026-12-04T23:50:00")) == _at("2026-12-05T00:00:00")

    def test_without_time_condition_only_midnight(self, hass) -> None:
        engine = _engine(hass, _rule("r"))
        assert _next(engine, _at("2026-12-04T10:00:00")) == _at("2026-12-05T00:00:00")

    def test_disabled_rules_are_ignored(self, hass) -> None:
        engine = _engine(hass, _rule("r", _between("11:00", "12:00"), enabled=False))
        assert _next(engine, _at("2026-12-04T10:00:00")) == _at("2026-12-05T00:00:00")

    def test_invalid_time_is_ignored(self, hass) -> None:
        engine = _engine(hass, _rule("r", _between("xx", "11:00")))
        assert _next(engine, _at("2026-12-04T10:00:00")) == _at("2026-12-04T11:01:00")

    @pytest.mark.parametrize(("first", "second", "change"), [
        (("22:00", "23:59"), ("00:00", "06:59"), "2026-12-05T00:00:00"),
        (("08:00", "11:59"), ("12:00", "14:00"), "2026-12-04T12:00:00"),
    ])
    def test_no_gap_between_two_windows(self, hass, first, second, change) -> None:
        one, two = _between(*first), _between(*second)
        engine = _engine(hass, _rule("a", one), _rule("b", two))
        change = _at(change).timestamp()
        for ago in (1.5, 1, 0.8, 0.001):
            assert _met(engine, one, change - ago) and not _met(engine, two, change - ago)
        assert not _met(engine, one, change) and _met(engine, two, change)
        # The next evaluation is not in the last second either
        before = dt_util.as_local(dt_util.utc_from_timestamp(change - 30))
        assert _next(engine, before).timestamp() == change

    def test_selection_conditions_count(self, hass) -> None:
        project = MagicMock()
        project.selection_rules.return_value = [_rule("sel", _between("11:00", "12:00"))]
        engine = _engine(hass, projects={"p": project})
        assert _next(engine, _at("2026-12-04T10:00:00")) == _at("2026-12-04T11:00:00")

    def test_sun_event_with_offset(self, hass) -> None:
        cond = Condition(type=ConditionType.TIME_AFTER_SUNSET, params={"offset": 30})
        engine = _engine(hass, _rule("r", cond))
        now = _at("2026-12-04T16:30:00")  # Paris sunset is around 16:55
        with patch("homeassistant.util.dt.now", return_value=now):
            sunset = get_sunset_time(hass)
        moment = _next(engine, now)
        # The sunset itself first (offset 0 always added), then sunset + 30 min
        assert moment.timestamp() == pytest.approx(sunset)
        later = _next(engine, moment + (_at("2026-12-04T00:00:01") - _at("2026-12-04T00:00:00")))
        assert later.timestamp() == pytest.approx(sunset + 30 * 60)
        assert not _met(engine, cond, later.timestamp() - 0.5)
        assert _met(engine, cond, later.timestamp() + TIME_CHANGE_MARGIN)


def _weather(minutes: int) -> Condition:
    return Condition(type=ConditionType.WEATHER_IS,
                     params={"weather": ["sunny"], "for_minutes": minutes})


class TestStabilityDeadline:
    """The end of a "for at least N min" duration is evaluated on time."""

    @pytest.fixture
    def clock(self):
        now = [5000.0]
        with patch.object(engine_mod, "monotonic", side_effect=lambda: now[0]):
            yield now

    def test_end_of_a_running_duration(self, hass, clock) -> None:
        rule = _rule("r", _weather(10))
        engine = _engine(hass, rule)
        engine.stable_max_gap = 10**6  # one evaluation per step below
        start = _at("2026-12-04T10:00:00")
        with patch.object(engine, "_evaluate_final", return_value=True):
            assert engine._evaluate_conditions(rule) is False
            assert _next(engine, start) == _at("2026-12-04T10:10:00")
            # 4 min later: still 6 min to go
            clock[0] += 240
            assert _next(engine, _at("2026-12-04T10:04:00")) == _at("2026-12-04T10:10:00")
            clock[0] += 360
            assert engine._evaluate_conditions(rule) is True
        # Reached: nothing left to wait for but midnight
        assert _next(engine, _at("2026-12-04T10:10:00")) == _at("2026-12-05T00:00:00")

    def test_interrupted_duration_is_dropped(self, hass, clock) -> None:
        rule = _rule("r", _weather(10))
        engine = _engine(hass, rule)
        final = MagicMock(return_value=True)
        with patch.object(engine, "_evaluate_final", final):
            engine._evaluate_conditions(rule)
            final.return_value = False
            assert engine._evaluate_conditions(rule) is False
        assert _next(engine, _at("2026-12-04T10:00:00")) == _at("2026-12-05T00:00:00")

    def test_deleted_rule_is_dropped(self, hass, clock) -> None:
        rule = _rule("r", _weather(10))
        engine = _engine(hass, rule)
        with patch.object(engine, "_evaluate_final", return_value=True):
            engine._evaluate_conditions(rule)
        engine.storage.rules = {}
        engine.forget_missing_rules()
        assert _next(engine, _at("2026-12-04T10:00:00")) == _at("2026-12-05T00:00:00")


@pytest.fixture
def coordinator(hass):
    storage = MagicMock()
    storage.enabled = True
    storage.rules = {}
    storage.projects = {"p": Project(id="p", name="P", active_scenario_id="day")}
    storage.scenarios = {"day": Scenario(id="day", name="Day", project_id="p")}
    storage.target_ids = []
    storage._data = {}
    storage.notification_channels = []
    with patch("custom_components.project_rules.coordinator.DataUpdateCoordinator.__init__"):
        coord = RulesCoordinator(hass, storage)
    coord.hass = hass
    coord.data = None
    coord.config_entry = None
    coord.async_request_refresh = AsyncMock()
    coord._startup_time -= STARTUP_GRACE_PERIOD + 1
    return coord


class TestCoordinatorWakeUp:
    @pytest.mark.asyncio
    async def test_each_cycle_schedules_the_next_change(self, coordinator, monkeypatch) -> None:
        unsubs: list[MagicMock] = []
        calls: list[tuple] = []

        def track(_hass, action, when):
            calls.append((action, when))
            unsubs.append(MagicMock())
            return unsubs[-1]

        monkeypatch.setattr(coordinator_mod, "async_track_point_in_utc_time", track)
        monkeypatch.setattr(coordinator, "_select_scenarios", lambda: None)
        coordinator.engine.next_time_change = MagicMock(return_value=1000.0)
        await coordinator._async_update_data()
        action, when = calls[-1]
        assert when.timestamp() == pytest.approx(1000.0 + TIME_CHANGE_MARGIN)

        # A new cycle replaces the timer
        await coordinator._async_update_data()
        assert unsubs[0].called and not unsubs[1].called

        # The timer asks for an evaluation
        with patch.object(coordinator, "_schedule_refresh") as refresh:
            action(None)
        refresh.assert_called_once()
        assert coordinator._unsub_time_change is None

    @pytest.mark.asyncio
    async def test_engine_error_keeps_the_scan(self, coordinator, monkeypatch) -> None:
        track = MagicMock()
        monkeypatch.setattr(coordinator_mod, "async_track_point_in_utc_time", track)
        monkeypatch.setattr(coordinator, "_select_scenarios", lambda: None)
        coordinator.engine.next_time_change = MagicMock(side_effect=RuntimeError)
        await coordinator._async_update_data()
        track.assert_not_called()

    def test_no_refresh_while_stopping(self, coordinator) -> None:
        coordinator._ha_stopping = True
        with patch.object(coordinator, "_schedule_refresh") as refresh:
            coordinator._async_on_time_change(None)
        refresh.assert_not_called()


@pytest.mark.asyncio
async def test_engine_settles_with_the_grace_period(coordinator, monkeypatch) -> None:
    monkeypatch.setattr(coordinator_mod, "async_track_point_in_utc_time", MagicMock())
    monkeypatch.setattr(coordinator, "_select_scenarios", lambda: None)
    coordinator._startup_time += STARTUP_GRACE_PERIOD + 1  # back in the grace period
    await coordinator._async_update_data()
    assert coordinator.engine.settling is True
    coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
    await coordinator._async_update_data()
    assert coordinator.engine.settling is False
