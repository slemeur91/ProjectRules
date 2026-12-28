"""Sensors and settings that give "nan" or "inf": as unreadable as "unavailable"."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from custom_components.project_rules.engine import RuleEngine
from custom_components.project_rules.models import Condition, ConditionType
from custom_components.project_rules.sun import get_sun_position

SENSOR = "sensor.x"
NOT_FINITE = ("nan", "inf", "-inf", "NaN", "Infinity")


def _numeric(operator: str = "above", value=10, **params) -> Condition:
    return Condition(type=ConditionType.NUMERIC_STATE, params={
        "entity_id": SENSOR, "operator": operator, "value": value, **params})


def _temperature(kind: ConditionType, value=10) -> Condition:
    return Condition(type=kind, params={"sensor": SENSOR, "temperature": value})


def _elevation(kind: ConditionType, value=10) -> Condition:
    return Condition(type=kind, params={"elevation": value})


def _all(value=10) -> list[Condition]:
    return [
        _numeric("above", value), _numeric("below", value),
        _temperature(ConditionType.TEMPERATURE_ABOVE, value),
        _temperature(ConditionType.TEMPERATURE_BELOW, value),
        _elevation(ConditionType.SUN_ELEVATION_ABOVE, value),
        _elevation(ConditionType.SUN_ELEVATION_BELOW, value),
    ]


@pytest.fixture
def states() -> dict:
    return {}


@pytest.fixture
def engine(states) -> RuleEngine:
    hass, storage = MagicMock(), MagicMock()
    hass.states.get = states.get
    storage.threshold_hysteresis = 0.5
    storage.rules = {}
    return RuleEngine(hass, storage)


def _set(states: dict, reading) -> None:
    states[SENSOR] = MagicMock(state=str(reading))
    states["sun.sun"] = MagicMock(attributes={"azimuth": 180, "elevation": reading})


def _met(engine: RuleEngine, condition: Condition, *, negate: bool) -> bool:
    condition.negate = negate
    return engine._evaluate_final(condition, project_id="p")


@pytest.mark.parametrize("negate", [False, True])
@pytest.mark.parametrize("reading", NOT_FINITE)
def test_reading(engine, states, reading, negate) -> None:
    _set(states, reading)
    assert [_met(engine, c, negate=negate) for c in _all()] == [False] * 6
    assert engine._threshold_states == {}


@pytest.mark.parametrize("negate", [False, True])
@pytest.mark.parametrize("setting", NOT_FINITE)
def test_setting(engine, states, setting, negate) -> None:
    _set(states, 20)
    conditions = [*_all(setting), _numeric(hysteresis=setting)]
    assert [_met(engine, c, negate=negate) for c in conditions] == [False] * 7
    assert engine._threshold_states == {}


def test_hysteresis_kept_over_an_unreadable_value(engine, states) -> None:
    condition = _numeric(hysteresis=2)
    _set(states, 13)
    assert _met(engine, condition, negate=False)
    _set(states, "nan")
    assert not _met(engine, condition, negate=False)
    _set(states, 9)  # still inside the margin
    assert _met(engine, condition, negate=False)


def test_position_of_the_sun(states) -> None:
    hass = MagicMock()
    hass.states.get = states.get
    for azimuth, elevation in ((float("nan"), 10), (180, "inf")):
        states["sun.sun"] = MagicMock(attributes={"azimuth": azimuth, "elevation": elevation})
        assert get_sun_position(hass) is None


@pytest.mark.parametrize("reading", NOT_FINITE)
def test_live_value(engine, states, reading) -> None:
    _set(states, reading)
    assert engine.preview_condition(_numeric())["actual"] is None
