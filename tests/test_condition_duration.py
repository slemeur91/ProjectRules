"""Stability duration of the integration's own conditions ("Depuis au moins (min)")."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from custom_components.project_rules import engine as engine_mod
from custom_components.project_rules.const import STABLE_SINCE_KEY
from custom_components.project_rules.engine import RuleEngine
from custom_components.project_rules.engine import _condition_signature as _sig
from custom_components.project_rules.models import (
    Condition,
    ConditionType,
    Rule,
)
from custom_components.project_rules.storage import RulesStorage

TARGET = "light.salon"


def _cond(minutes=10, ctype=ConditionType.WEATHER_IS, negate=False):
    return Condition(type=ctype, params={"weather": ["sunny"], "for_minutes": minutes}, negate=negate)


def _rule(*conds):
    return Rule(project_id="p", id="r1", name="R", conditions=list(conds))


@pytest.fixture
def engine():
    eng = RuleEngine(MagicMock(), MagicMock())
    eng.stable_max_gap = 10**6  # one evaluation per step below
    return eng


@pytest.fixture
def clock():
    now = [1000.0]
    with patch.object(engine_mod, "monotonic", side_effect=lambda: now[0]):
        yield now


class TestModel:
    def test_zero_not_stored(self) -> None:
        cond = Condition.from_dict({"type": "weather_is", "params": {"for_minutes": 0}})
        assert "for_minutes" not in cond.to_dict()["params"]
        assert cond.for_minutes == 0

    def test_time_conditions_have_none(self) -> None:
        cond = Condition.from_dict({"type": "time_between", "params": {"for_minutes": 5}})
        assert "for_minutes" not in cond.params and cond.for_minutes == 0


class TestEngine:
    def test_counts_only_after_the_duration(self, engine, clock) -> None:
        rule = _rule(_cond(10))
        with patch.object(engine, "_evaluate_final", return_value=True):
            assert engine._evaluate_conditions(rule) is False
            clock[0] += 9 * 60
            assert engine._evaluate_conditions(rule) is False
            clock[0] += 60
            assert engine._evaluate_conditions(rule) is True

    def test_stops_at_once_and_restarts(self, engine, clock) -> None:
        rule = _rule(_cond(5))
        final = MagicMock(return_value=True)
        with patch.object(engine, "_evaluate_final", final):
            engine._evaluate_conditions(rule)
            clock[0] += 300
            assert engine._evaluate_conditions(rule) is True
            final.return_value = False
            assert engine._evaluate_conditions(rule) is False
            final.return_value = True
            clock[0] += 60
            assert engine._evaluate_conditions(rule) is False

    def test_without_duration_immediate(self, engine, clock) -> None:
        with patch.object(engine, "_evaluate_final", return_value=True):
            assert engine._evaluate_conditions(_rule(_cond(0))) is True
        assert engine._stable_since == {}

    def test_not_applies_to_the_inverted_result(self, engine, clock) -> None:
        rule = _rule(_cond(5, negate=True))
        # weather is NOT sunny (False before NOT) -> met, after 5 min only
        with patch.object(engine, "_evaluate_tristate", return_value=False):
            assert engine._evaluate_conditions(rule) is False
            clock[0] += 300
            assert engine._evaluate_conditions(rule) is True

    def test_editing_the_condition_restarts(self, engine, clock) -> None:
        cond = _cond(5)
        rule = _rule(cond)
        with patch.object(engine, "_evaluate_final", return_value=True):
            engine._evaluate_conditions(rule)
            clock[0] += 300
            cond.params["weather"] = ["cloudy"]
            assert engine._evaluate_conditions(rule) is False

    def test_place_of_the_condition_changes_nothing(self, engine, clock) -> None:
        first, timed = _cond(0, ctype=ConditionType.STATE_IS), _cond(5)
        with patch.object(engine, "_evaluate_final", return_value=True):
            engine._evaluate_conditions(_rule(first, timed))
            clock[0] += 300
            assert engine._evaluate_conditions(_rule(timed, first)) is True
            assert engine._evaluate_conditions(_rule(timed)) is True
            # Other settings: another condition
            assert engine._evaluate_conditions(_rule(_cond(4))) is False

    def test_moved_selection_line_goes_on(self, engine, clock) -> None:
        def line(project: str, index: int) -> Rule:
            rule = _rule(_cond(5))
            rule.id = f"@sel:{project}:{index}"
            return rule

        with patch.object(engine, "_evaluate_final", return_value=True):
            engine._evaluate_conditions(line("p", 1))
            clock[0] += 300
            assert engine._evaluate_conditions(line("p", 0)) is True
            assert engine._evaluate_conditions(line("q", 0)) is False

    def test_once_per_cycle(self, engine) -> None:
        rule = _rule(_cond(0), _cond(0))
        with patch.object(engine, "_evaluate_final", return_value=True) as final:
            with engine.one_cycle():
                assert engine._evaluate_conditions(rule) and engine._evaluate_conditions(rule)
            assert final.call_count == 2
            engine._evaluate_conditions(rule)
            assert final.call_count == 4


def test_deleted_rule_and_stale_timers(engine, clock) -> None:
    rule = _rule(_cond(5))
    with patch.object(engine, "_evaluate_final", return_value=True):
        engine._evaluate_conditions(rule)
    engine.storage.rules = {"r1": rule}
    engine.forget_missing_rules()
    assert len(engine._stable_since) == 1
    engine.storage.rules = {}
    engine.forget_missing_rules()
    assert engine._stable_since == {}
    engine._stable_purged_at = clock[0]
    engine.stable_max_gap = 180.0
    with patch.object(engine, "_evaluate_final", return_value=True):
        engine._evaluate_conditions(rule)
        clock[0] += 1200
        engine._evaluate_conditions(_rule(_cond(5, ctype=ConditionType.STATE_IS)))
    assert len(engine._stable_since) == 1


def test_kept_and_clamped() -> None:
    for raw, expected in (("5", 5), (99999, 1440), (-3, 0), ("x", 0)):
        cond = Condition.from_dict({"type": "state_is", "params": {"for_minutes": raw}})
        assert cond.for_minutes == expected
        assert Condition.from_dict(cond.to_dict()).for_minutes == expected


def test_rounded() -> None:
    assert Condition.from_dict({"type": "weather_is", "params": {"for_minutes": 2.6}}).for_minutes == 3
    assert "for_minutes" not in Condition.from_dict({"type": "weather_is", "params": {"for_minutes": 0.2}}).params


def test_restarts_after_a_gap_in_evaluation(engine, clock) -> None:
    """Rule left out a while (other scenario, disabled): the duration restarts."""
    engine.stable_max_gap = 180.0
    rule = _rule(_cond(5))
    with patch.object(engine, "_evaluate_final", return_value=True):
        engine._evaluate_conditions(rule)
        clock[0] += 120
        engine._evaluate_conditions(rule)
        clock[0] += 240  # not evaluated for 4 min (> 3 min)
        assert engine._evaluate_conditions(rule) is False
        clock[0] += 300
        assert engine._evaluate_conditions(rule) is False  # 5 min without check again
        for _ in range(5):
            clock[0] += 60
            met = engine._evaluate_conditions(rule)
        assert met is True


class TestRestart:
    """Durations running before a restart go on from where they were."""

    @pytest.fixture
    def clocks(self):
        # monotonic restarts from a low value after a restart, the wall clock not
        clock = {"mono": 1000.0, "wall": 1_800_000_000.0}
        with patch.object(engine_mod, "monotonic", side_effect=lambda: clock["mono"]), \
                patch.object(engine_mod, "wall_time", side_effect=lambda: clock["wall"]):
            yield clock

    @staticmethod
    def _engine(data: dict) -> RuleEngine:
        with patch("custom_components.project_rules.storage.Store"):
            storage = RulesStorage(MagicMock())
        storage._data = data
        storage.schedule_save = MagicMock()
        eng = RuleEngine(MagicMock(), storage)
        eng.stable_max_gap = 180.0
        return eng

    @staticmethod
    def _advance(clock: dict, seconds: float) -> None:
        clock["mono"] += seconds
        clock["wall"] += seconds

    def test_started_duration_is_saved_and_dropped(self, clocks) -> None:
        data: dict = {}
        eng = self._engine(data)
        rule = _rule(_cond(10))
        final = MagicMock(return_value=True)
        with patch.object(eng, "_evaluate_final", final):
            eng._evaluate_conditions(rule)
            [entry] = data[STABLE_SINCE_KEY]
            assert entry == ["r1", _sig(_cond(10)), clocks["wall"]]
            eng.storage.schedule_save.assert_called()
            final.return_value = False
            eng._evaluate_conditions(rule)
        assert data[STABLE_SINCE_KEY] == []

    def test_duration_goes_on_after_a_restart(self, clocks) -> None:
        data: dict = {}
        rule = _rule(_cond(10))
        before = self._engine(data)
        with patch.object(before, "_evaluate_final", return_value=True):
            before._evaluate_conditions(rule)
        # 6 minutes later Home Assistant stops, and is back 2 minutes later
        self._advance(clocks, 8 * 60)
        clocks["mono"] = 50.0
        after = self._engine(data)
        after.restore_stable()
        with patch.object(after, "_evaluate_final", return_value=True):
            assert after._evaluate_conditions(rule) is False
            self._advance(clocks, 119)
            assert after._evaluate_conditions(rule) is False
            self._advance(clocks, 1)
            assert after._evaluate_conditions(rule) is True

    def test_unmet_while_settling_keeps_the_duration(self, clocks) -> None:
        data = {STABLE_SINCE_KEY: [["r1", TARGET, 0, _sig(_cond(10)), clocks["wall"] - 300]]}
        eng = self._engine(data)
        eng.restore_stable()
        rule = _rule(_cond(10))
        final = MagicMock(return_value=False)
        with patch.object(eng, "_evaluate_final", final):
            eng.settling = True  # sensor not loaded yet
            assert eng._evaluate_conditions(rule) is False
            eng.settling = False
            final.return_value = True
            self._advance(clocks, 150)
            assert eng._evaluate_conditions(rule) is False
            self._advance(clocks, 150)
            assert eng._evaluate_conditions(rule) is True
            # Settled: an unmet condition starts again
            final.return_value = False
            eng._evaluate_conditions(rule)
        assert data[STABLE_SINCE_KEY] == []

    def test_damaged_entries_are_ignored(self, clocks) -> None:
        sig = _sig(_cond(10))
        data = {STABLE_SINCE_KEY: [["r1", TARGET, 0, sig, "x"], ["r1"], "bad",
                                   # Saved until 0.1.11, per target: the oldest one
                                   ["r1", "light.b", 0, sig, clocks["wall"] - 20],
                                   ["r1", TARGET, 0, sig, clocks["wall"] - 60],
                                   ["r2", sig, clocks["wall"] - 30]]}
        eng = self._engine(data)
        eng.restore_stable()
        assert eng._stable_since == {
            ("r1", sig): clocks["mono"] - 60, ("r2", sig): clocks["mono"] - 30}

    def test_nothing_stored(self, clocks) -> None:
        eng = self._engine({})
        eng.restore_stable()
        assert eng._stable_since == {}

    def test_rule_rename_keeps_the_duration(self, clocks) -> None:
        data: dict = {}
        eng = self._engine(data)
        with patch.object(eng, "_evaluate_final", return_value=True):
            eng._evaluate_conditions(_rule(_cond(10)))
            eng.rename_rule("r1", "r2")
            assert data[STABLE_SINCE_KEY][0][0] == "r2"
            self._advance(clocks, 120)
            renamed = Rule(project_id="p", id="r2", name="R", conditions=[_cond(10)])
            assert eng._evaluate_conditions(renamed) is False
            for _ in range(4):
                self._advance(clocks, 120)
                eng._evaluate_conditions(renamed)
            assert eng._evaluate_conditions(renamed) is True
