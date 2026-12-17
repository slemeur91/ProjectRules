"""Tests for Project Rules rule engine."""
from __future__ import annotations

from datetime import time
from unittest.mock import MagicMock, patch

import pytest

from custom_components.project_rules.engine import RuleEngine
from custom_components.project_rules.models import Condition, ConditionType, Rule, RuleMatch, Scenario
from tests.helpers import act


class MockState:
    """Mock Home Assistant state object."""

    def __init__(self, state: str) -> None:
        """Initialize mock state."""
        self.state = state


@pytest.fixture
def mock_hass():
    """Create mock Home Assistant instance."""
    hass = MagicMock()
    hass.states = MagicMock()
    return hass


@pytest.fixture
def mock_storage():
    """Create mock storage instance."""
    storage = MagicMock()
    storage.targets = {"light.living_room": "p"}
    storage.active_scenario_of = MagicMock(return_value="everyday")
    storage.rules = {}
    storage.scenarios = {}
    storage.outdoor_temp_sensor = None
    storage.weather_entity = "weather.home"
    storage.threshold_hysteresis = 0.5
    return storage


@pytest.fixture
def engine(mock_hass, mock_storage):
    """Create rule engine instance."""
    return RuleEngine(mock_hass, mock_storage)


@pytest.fixture
def target_id():
    """Id of the evaluated target."""
    return "light.living_room"


class TestRuleEngine:
    """Tests for RuleEngine class."""

    def test_engine_creation(self, engine, mock_hass, mock_storage) -> None:
        """Test engine initialization."""
        assert engine.hass == mock_hass
        assert engine.storage == mock_storage

    def test_evaluate_no_rules(self, engine, target_id) -> None:
        """Test evaluation with no rules returns None."""
        result = engine.evaluate(target_id)
        assert result is None

    def test_evaluate_disabled_rule(
        self, engine, mock_storage, target_id
    ) -> None:
        """Test disabled rules are skipped."""
        rule = Rule(
            project_id="p",
            id="test_rule",
            name="Test Rule",
            enabled=False,
        )
        mock_storage.rules = {"test_rule": rule}

        result = engine.evaluate(target_id)
        assert result is None

    def test_evaluate_matching_rule(
        self, engine, mock_storage, target_id
    ) -> None:
        """Test matching rule returns the winning rule."""
        rule = Rule(
            project_id="p",
            id="test_rule",
            name="Test Rule",
            enabled=True,
            conditions=[],
            actions=act("light.living_room"),
        )
        mock_storage.rules = {"test_rule": rule}

        result = engine.evaluate(target_id)
        assert isinstance(result, RuleMatch)
        assert result.safety is False and result.no_action is False
        assert result.rule_id == "test_rule"
        assert result.rule_name == "Test Rule"

    def test_evaluate_priority_ordering(
        self, engine, mock_storage, target_id
    ) -> None:
        """Test higher priority rules take precedence."""
        low_priority = Rule(
            project_id="p",
            id="low",
            name="Low Priority",
            enabled=True,
            priority=5,
            actions=act("light.living_room"),
        )
        high_priority = Rule(
            project_id="p",
            id="high",
            name="High Priority",
            enabled=True,
            priority=15,
            actions=act("light.living_room"),
        )
        mock_storage.rules = {"low": low_priority, "high": high_priority}

        result = engine.evaluate(target_id)
        assert result.rule_id == "high"
        assert result.rule_name == "High Priority"

    def test_evaluate_no_match_returns_none_rule_id(
        self, engine, mock_storage, target_id
    ) -> None:
        """Test no matching rule returns None (no rule_id)."""
        result = engine.evaluate(target_id)
        assert result is None


class TestRuleApplies:
    """Tests for rule application logic."""

    def test_rule_applies_to_by_id(
        self, engine, target_id
    ) -> None:
        """Test rule applies when the target id matches."""
        rule = Rule(
            project_id="p",
            id="test",
            name="Test",
            actions=act("light.living_room"),
        )
        assert engine.rule_applies_to(rule, target_id) is True

    def test_rule_does_not_apply_to_another_target(self, engine, target_id) -> None:
        """Test rule with other targets does not apply."""
        rule = Rule(project_id="p", id="test", name="Test", actions=act("light.kitchen"))
        assert engine.rule_applies_to(rule, target_id) is False

    def test_rule_without_action_has_no_target(self, engine, target_id) -> None:
        """Even with conditions: there is no rule for every target."""
        rule = Rule(
            project_id="p", id="test", name="Test",
            conditions=[Condition(type=ConditionType.SUN_ELEVATION_ABOVE, params={"value": 0})],
        )
        assert rule.target_ids == []
        assert engine.rule_applies_to(rule, target_id) is False

    def test_do_nothing_rule_uses_its_own_entities(self) -> None:
        """The actions are kept, not used."""
        rule = Rule(
            project_id="p", id="test", name="Test", no_action=True,
            actions=act("light.a"), hold_ids=["light.b"],
        )
        assert rule.target_ids == ["light.b"]
        rule.no_action = False
        assert rule.target_ids == ["light.a"]


class TestScenarioLogic:
    """Tests for scenario-based rule activation."""

    def test_rule_disabled_in_scenario(
        self, engine, mock_storage
    ) -> None:
        """Test rule disabled by scenario."""
        scenario = Scenario(
            project_id="p",
            id="vacation",
            name="Vacation",
            rules_disabled=["test_rule"],
        )
        rule = Rule(project_id="p", id="test_rule", name="Test")
        mock_storage.scenarios = {"vacation": scenario}

        assert engine._rule_active_in_scenario(rule, "vacation") is False

    def test_rule_active_in_default_scenario(
        self, engine, mock_storage
    ) -> None:
        """Test rule active when no scenario restrictions."""
        rule = Rule(project_id="p", id="test_rule", name="Test")
        mock_storage.scenarios = {}

        assert engine._rule_active_in_scenario(rule, "everyday") is True


class TestConditionEvaluation:
    """Tests for condition evaluation."""

    def test_eval_temp_above_true(
        self, engine, mock_hass
    ) -> None:
        """Test temperature_above condition when true."""
        mock_hass.states.get.return_value = MockState("28.5")

        condition = Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"sensor": "sensor.outdoor", "value": 25},
        )
        result = engine._eval_temp_threshold(condition, above=True)
        assert result is True

    def test_eval_temp_above_false(
        self, engine, mock_hass
    ) -> None:
        """Test temperature_above condition when false."""
        mock_hass.states.get.return_value = MockState("20.0")

        condition = Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"sensor": "sensor.outdoor", "value": 25},
        )
        result = engine._eval_temp_threshold(condition, above=True)
        assert result is False

    def test_eval_temp_above_invalid_state(
        self, engine, mock_hass
    ) -> None:
        """Test temperature_above with invalid state returns false."""
        mock_hass.states.get.return_value = MockState("unavailable")

        condition = Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"sensor": "sensor.outdoor", "value": 25},
        )
        result = engine._eval_temp_threshold(condition, above=True)
        assert result is False

    def test_eval_temp_above_missing_sensor(
        self, engine, mock_hass
    ) -> None:
        """Test temperature_above with missing sensor returns false."""
        mock_hass.states.get.return_value = None

        condition = Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"sensor": "sensor.outdoor", "value": 25},
        )
        result = engine._eval_temp_threshold(condition, above=True)
        assert result is False

    def test_eval_temp_falls_back_to_outdoor_sensor(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test temperature condition uses global outdoor sensor as fallback."""
        mock_storage.outdoor_temp_sensor = "sensor.outdoor_global"
        mock_hass.states.get.return_value = MockState("30.0")

        condition = Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"value": 25},
        )
        result = engine._eval_temp_threshold(condition, above=True)
        assert result is True
        mock_hass.states.get.assert_called_with("sensor.outdoor_global")

    def test_eval_temp_no_sensor_at_all_returns_false(
        self, engine, mock_storage
    ) -> None:
        """Test temperature condition returns False when no sensor configured."""
        mock_storage.outdoor_temp_sensor = None

        condition = Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"value": 25},
        )
        result = engine._eval_temp_threshold(condition, above=True)
        assert result is False

    def test_eval_temp_below_true(
        self, engine, mock_hass
    ) -> None:
        """Test temperature_below condition when true."""
        mock_hass.states.get.return_value = MockState("15.0")

        condition = Condition(
            type=ConditionType.TEMPERATURE_BELOW,
            params={"sensor": "sensor.outdoor", "value": 20},
        )
        result = engine._eval_temp_threshold(condition, above=False)
        assert result is True

    def test_eval_state_is_true(
        self, engine, mock_hass
    ) -> None:
        """Test state_is condition when matching."""
        mock_hass.states.get.return_value = MockState("on")

        condition = Condition(
            type=ConditionType.STATE_IS,
            params={"entity": "binary_sensor.window", "state": "on"},
        )
        result = engine._eval_state_is(condition)
        assert result is True

    def test_eval_state_is_false(
        self, engine, mock_hass
    ) -> None:
        """Test state_is condition when not matching."""
        mock_hass.states.get.return_value = MockState("off")

        condition = Condition(
            type=ConditionType.STATE_IS,
            params={"entity": "binary_sensor.window", "state": "on"},
        )
        result = engine._eval_state_is(condition)
        assert result is False

    @patch("custom_components.project_rules.engine.dt_util")
    def test_eval_time_between_true(
        self, mock_dt_util, engine
    ) -> None:
        """Test time_between condition when in range."""
        mock_now = MagicMock()
        mock_now.time.return_value = time(12, 0)
        mock_dt_util.now.return_value = mock_now

        condition = Condition(
            type=ConditionType.TIME_BETWEEN,
            params={"start": "08:00", "end": "18:00"},
        )
        result = engine._eval_time_between(condition)
        assert result is True

    @patch("custom_components.project_rules.engine.dt_util")
    def test_eval_time_between_false(
        self, mock_dt_util, engine
    ) -> None:
        """Test time_between condition when outside range."""
        mock_now = MagicMock()
        mock_now.time.return_value = time(22, 0)
        mock_dt_util.now.return_value = mock_now

        condition = Condition(
            type=ConditionType.TIME_BETWEEN,
            params={"start": "08:00", "end": "18:00"},
        )
        result = engine._eval_time_between(condition)
        assert result is False

    @patch("custom_components.project_rules.engine.dt_util")
    def test_eval_time_between_overnight(
        self, mock_dt_util, engine
    ) -> None:
        """Test time_between with overnight range (e.g., 22:00-06:00)."""
        mock_now = MagicMock()
        mock_now.time.return_value = time(23, 0)
        mock_dt_util.now.return_value = mock_now

        condition = Condition(
            type=ConditionType.TIME_BETWEEN,
            params={"start": "22:00", "end": "06:00"},
        )
        result = engine._eval_time_between(condition)
        assert result is True


    @pytest.mark.parametrize("params", [
        {"start_time": "25:00", "end_time": "18:00"},
        {"start_time": "08:00", "end_time": "soir"},
        {"start_time": 8, "end_time": "18:00"},
    ])
    def test_unreadable_time_range_is_unknown(self, engine, params) -> None:
        """Neither met nor, with NOT, met: the range cannot be read."""
        condition = Condition(type=ConditionType.TIME_BETWEEN, params=params)
        assert engine._evaluate_final(condition) is False
        condition.negate = True
        assert engine._evaluate_final(condition) is False

    @patch("custom_components.project_rules.engine.dt_util")
    def test_emptied_times_are_the_whole_day(self, mock_dt_util, engine) -> None:
        mock_now = MagicMock()
        mock_now.time.return_value = time(3, 0)
        mock_dt_util.now.return_value = mock_now
        condition = Condition(type=ConditionType.TIME_BETWEEN, params={"start_time": "", "end_time": "04:00"})
        assert engine._eval_time_between(condition) is True


class TestWeatherCondition:
    """Tests for weather condition evaluation."""

    def test_eval_weather_sunny(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test weather condition for sunny."""
        mock_hass.states.get.return_value = MockState("sunny")

        condition = Condition(
            type=ConditionType.WEATHER_IS,
            params={"states": ["sunny"]},
        )
        result = engine._eval_weather_is(condition)
        assert result is True

    def test_eval_weather_clear_matches_sunny(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test clear weather matches sunny group."""
        mock_hass.states.get.return_value = MockState("clear")

        condition = Condition(
            type=ConditionType.WEATHER_IS,
            params={"states": ["sunny"]},
        )
        result = engine._eval_weather_is(condition)
        assert result is True

    def test_eval_weather_cloudy(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test weather condition for cloudy."""
        mock_hass.states.get.return_value = MockState("cloudy")

        condition = Condition(
            type=ConditionType.WEATHER_IS,
            params={"states": ["cloudy"]},
        )
        result = engine._eval_weather_is(condition)
        assert result is True

    def test_eval_weather_rainy(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test weather condition for rainy."""
        mock_hass.states.get.return_value = MockState("pouring")

        condition = Condition(
            type=ConditionType.WEATHER_IS,
            params={"states": ["rainy"]},
        )
        result = engine._eval_weather_is(condition)
        assert result is True

    def test_eval_weather_no_match(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test weather condition when no match."""
        mock_hass.states.get.return_value = MockState("windy")

        condition = Condition(
            type=ConditionType.WEATHER_IS,
            params={"states": ["sunny", "cloudy"]},
        )
        result = engine._eval_weather_is(condition)
        assert result is False

    def test_eval_weather_string_param(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """Test weather condition with string instead of list."""
        mock_hass.states.get.return_value = MockState("sunny")

        condition = Condition(
            type=ConditionType.WEATHER_IS,
            params={"states": "sunny"},
        )
        result = engine._eval_weather_is(condition)
        assert result is True


class TestConditionOperator:
    """Tests for condition operator logic (AND/OR)."""

    def test_and_operator_all_true(
        self, engine, mock_hass, target_id
    ) -> None:
        """Test AND operator: all conditions true -> True."""
        mock_hass.states.get.return_value = MockState("30.0")

        rule = Rule(
            project_id="p",
            id="test",
            name="Test",
            condition_operator="and",
            conditions=[
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 25},
                ),
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 20},
                ),
            ],
        )

        result = engine._evaluate_conditions(rule, target_id)
        assert result is True

    def test_and_operator_one_false(
        self, engine, mock_hass, target_id
    ) -> None:
        """Test AND operator: one condition false -> False."""
        mock_hass.states.get.return_value = MockState("22.0")

        rule = Rule(
            project_id="p",
            id="test",
            name="Test",
            condition_operator="and",
            conditions=[
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 20},
                ),
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 25},
                ),
            ],
        )

        result = engine._evaluate_conditions(rule, target_id)
        assert result is False

    def test_or_operator_one_true(
        self, engine, mock_hass, target_id
    ) -> None:
        """Test OR operator: one condition true -> True."""
        mock_hass.states.get.return_value = MockState("22.0")

        rule = Rule(
            project_id="p",
            id="test",
            name="Test",
            condition_operator="or",
            conditions=[
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 20},
                ),
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 25},
                ),
            ],
        )

        result = engine._evaluate_conditions(rule, target_id)
        assert result is True

    def test_or_operator_all_false(
        self, engine, mock_hass, target_id
    ) -> None:
        """Test OR operator: all conditions false -> False."""
        mock_hass.states.get.return_value = MockState("15.0")

        rule = Rule(
            project_id="p",
            id="test",
            name="Test",
            condition_operator="or",
            conditions=[
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 20},
                ),
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 25},
                ),
            ],
        )

        result = engine._evaluate_conditions(rule, target_id)
        assert result is False

    def test_default_operator_is_and(
        self, engine, mock_hass, target_id
    ) -> None:
        """Test default operator is AND when not specified."""
        mock_hass.states.get.return_value = MockState("22.0")

        rule = Rule(
            project_id="p",
            id="test",
            name="Test",
            conditions=[
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 20},
                ),
                Condition(
                    type=ConditionType.TEMPERATURE_ABOVE,
                    params={"sensor": "sensor.temp", "value": 25},
                ),
            ],
        )

        # Default is AND, so one false condition should fail
        result = engine._evaluate_conditions(rule, target_id)
        assert result is False

    def test_empty_conditions_returns_true(
        self, engine, target_id
    ) -> None:
        """Test empty conditions list returns True for both operators."""
        rule_and = Rule(
            project_id="p",
            id="test_and",
            name="Test AND",
            condition_operator="and",
            conditions=[],
        )
        rule_or = Rule(
            project_id="p",
            id="test_or",
            name="Test OR",
            condition_operator="or",
            conditions=[],
        )

        assert engine._evaluate_conditions(rule_and, target_id) is True
        assert engine._evaluate_conditions(rule_or, target_id) is True


class TestTimeAfterSunriseCondition:
    """Tests for time_after_sunrise condition evaluation."""

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunrise_time")
    def test_time_after_sunrise_true(
        self, mock_get_sunrise, mock_dt_util, engine
    ) -> None:
        """Test time_after_sunrise returns True when current time is past sunrise + offset."""
        sunrise_ts = 1_700_000_000.0
        mock_get_sunrise.return_value = sunrise_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunrise_ts + 3600.0

        condition = Condition(
            type=ConditionType.TIME_AFTER_SUNRISE,
            params={"offset": 30},
        )

        result = engine._eval_time_after_sun_event(condition, mock_get_sunrise)

        assert result is True

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunrise_time")
    def test_time_after_sunrise_false(
        self, mock_get_sunrise, mock_dt_util, engine
    ) -> None:
        """Test time_after_sunrise returns False when current time is before sunrise + offset."""
        sunrise_ts = 1_700_000_000.0
        mock_get_sunrise.return_value = sunrise_ts
        # 1 second before sunrise + 10-minute offset
        mock_dt_util.now.return_value.timestamp.return_value = sunrise_ts + 600.0 - 1

        condition = Condition(
            type=ConditionType.TIME_AFTER_SUNRISE,
            params={"offset": 10},
        )

        result = engine._eval_time_after_sun_event(condition, mock_get_sunrise)

        assert result is False

    @patch("custom_components.project_rules.engine.get_sunrise_time")
    def test_time_after_sunrise_no_sunrise(
        self, mock_get_sunrise, engine
    ) -> None:
        """Test time_after_sunrise returns False when sunrise time is unavailable."""
        mock_get_sunrise.return_value = None

        condition = Condition(
            type=ConditionType.TIME_AFTER_SUNRISE,
            params={"offset": 0},
        )

        result = engine._eval_time_after_sun_event(condition, mock_get_sunrise)

        assert result is False

    @patch("custom_components.project_rules.engine.get_sunrise_time")
    def test_time_after_sunrise_invalid_offset(
        self, mock_get_sunrise, engine
    ) -> None:
        """Test time_after_sunrise returns False when offset is non-numeric."""
        mock_get_sunrise.return_value = 1_700_000_000.0

        condition = Condition(
            type=ConditionType.TIME_AFTER_SUNRISE,
            params={"offset": "abc"},
        )

        result = engine._eval_time_after_sun_event(condition, mock_get_sunrise)

        assert result is False


class TestTimeAfterSunsetCondition:
    """Tests for time_after_sunset condition evaluation."""

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_after_sunset_true(
        self, mock_get_sunset, mock_dt_util, engine
    ) -> None:
        """Test time_after_sunset returns True when current time is past sunset + offset."""
        sunset_ts = 1_700_070_000.0
        mock_get_sunset.return_value = sunset_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunset_ts + 1800.0

        condition = Condition(
            type=ConditionType.TIME_AFTER_SUNSET,
            params={"offset": 15},
        )

        result = engine._eval_time_after_sun_event(condition, mock_get_sunset)

        assert result is True

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_after_sunset_false(
        self, mock_get_sunset, mock_dt_util, engine
    ) -> None:
        """Test time_after_sunset returns False when current time is before sunset + offset."""
        sunset_ts = 1_700_070_000.0
        mock_get_sunset.return_value = sunset_ts
        # 5 seconds before sunset + 30-minute offset
        mock_dt_util.now.return_value.timestamp.return_value = sunset_ts + 1800.0 - 5

        condition = Condition(
            type=ConditionType.TIME_AFTER_SUNSET,
            params={"offset": 30},
        )

        result = engine._eval_time_after_sun_event(condition, mock_get_sunset)

        assert result is False


class TestTimeBeforeSunsetCondition:
    """Tests for time_before_sunset condition evaluation."""

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_before_sunset_true(
        self, mock_get_sunset, mock_dt_util, engine
    ) -> None:
        """Test time_before_sunset returns True when current time is before sunset + offset.

        With offset=-60, the cutoff is 60 minutes before sunset. Two hours before
        sunset is still before the cutoff -> True.
        """
        sunset_ts = 1_700_070_000.0
        mock_get_sunset.return_value = sunset_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunset_ts - 7200.0

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNSET,
            params={"offset": -60},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunset)

        assert result is True

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_before_sunset_false_inside_cutoff(
        self, mock_get_sunset, mock_dt_util, engine
    ) -> None:
        """Test time_before_sunset returns False once cutoff is reached.

        With offset=-60, the cutoff is 60 min before sunset. 30 min before
        sunset is past the cutoff -> False.
        """
        sunset_ts = 1_700_070_000.0
        mock_get_sunset.return_value = sunset_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunset_ts - 1800.0

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNSET,
            params={"offset": -60},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunset)

        assert result is False

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_before_sunset_false_after_sunset(
        self, mock_get_sunset, mock_dt_util, engine
    ) -> None:
        """Test time_before_sunset returns False after sunset has passed."""
        sunset_ts = 1_700_070_000.0
        mock_get_sunset.return_value = sunset_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunset_ts + 3600.0

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNSET,
            params={"offset": 0},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunset)

        assert result is False

    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_before_sunset_no_sunset(
        self, mock_get_sunset, engine
    ) -> None:
        """Test time_before_sunset returns False when sunset time is unavailable."""
        mock_get_sunset.return_value = None

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNSET,
            params={"offset": -60},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunset)

        assert result is False

    @patch("custom_components.project_rules.engine.get_sunset_time")
    def test_time_before_sunset_invalid_offset(
        self, mock_get_sunset, engine
    ) -> None:
        """Test time_before_sunset returns False when offset is non-numeric."""
        mock_get_sunset.return_value = 1_700_070_000.0

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNSET,
            params={"offset": "abc"},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunset)

        assert result is False


class TestTimeBeforeSunriseCondition:
    """Tests for time_before_sunrise condition evaluation."""

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunrise_time")
    def test_time_before_sunrise_true(
        self, mock_get_sunrise, mock_dt_util, engine
    ) -> None:
        """Test time_before_sunrise returns True well before sunrise."""
        sunrise_ts = 1_700_000_000.0
        mock_get_sunrise.return_value = sunrise_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunrise_ts - 3600.0

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNRISE,
            params={"offset": -30},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunrise)

        assert result is True

    @patch("custom_components.project_rules.engine.dt_util")
    @patch("custom_components.project_rules.engine.get_sunrise_time")
    def test_time_before_sunrise_false_inside_cutoff(
        self, mock_get_sunrise, mock_dt_util, engine
    ) -> None:
        """Test time_before_sunrise returns False inside the cutoff window.

        With offset=-30, the cutoff is 30 min before sunrise. 10 min before
        sunrise is past the cutoff -> False.
        """
        sunrise_ts = 1_700_000_000.0
        mock_get_sunrise.return_value = sunrise_ts
        mock_dt_util.now.return_value.timestamp.return_value = sunrise_ts - 600.0

        condition = Condition(
            type=ConditionType.TIME_BEFORE_SUNRISE,
            params={"offset": -30},
        )

        result = engine._eval_time_before_sun_event(condition, mock_get_sunrise)

        assert result is False


class TestSunElevationCondition:
    """Tests for sun elevation above/below condition."""

    @patch("custom_components.project_rules.engine.get_sun_position")
    def test_sun_elevation_above_true(
        self, mock_get_sun, engine
    ) -> None:
        """Test sun_elevation_above returns True when elevation exceeds threshold."""
        mock_get_sun.return_value = (180.0, 45.0)  # azimuth, elevation

        condition = Condition(
            type=ConditionType.SUN_ELEVATION_ABOVE,
            params={"value": 30},
        )
        result = engine._eval_sun_elevation(condition, above=True)
        assert result is True

    @patch("custom_components.project_rules.engine.get_sun_position")
    def test_sun_elevation_above_false(
        self, mock_get_sun, engine
    ) -> None:
        """Test sun_elevation_above returns False when elevation is below threshold."""
        mock_get_sun.return_value = (180.0, 15.0)

        condition = Condition(
            type=ConditionType.SUN_ELEVATION_ABOVE,
            params={"value": 30},
        )
        result = engine._eval_sun_elevation(condition, above=True)
        assert result is False

    @patch("custom_components.project_rules.engine.get_sun_position")
    def test_sun_elevation_below_true(
        self, mock_get_sun, engine
    ) -> None:
        """Test sun_elevation_below returns True when elevation is below threshold."""
        mock_get_sun.return_value = (180.0, 10.0)

        condition = Condition(
            type=ConditionType.SUN_ELEVATION_BELOW,
            params={"value": 20},
        )
        result = engine._eval_sun_elevation(condition, above=False)
        assert result is True

    @patch("custom_components.project_rules.engine.get_sun_position")
    def test_sun_elevation_below_false(
        self, mock_get_sun, engine
    ) -> None:
        """Test sun_elevation_below returns False when elevation exceeds threshold."""
        mock_get_sun.return_value = (180.0, 35.0)

        condition = Condition(
            type=ConditionType.SUN_ELEVATION_BELOW,
            params={"value": 20},
        )
        result = engine._eval_sun_elevation(condition, above=False)
        assert result is False

    @patch("custom_components.project_rules.engine.get_sun_position")
    def test_sun_elevation_no_position(
        self, mock_get_sun, engine
    ) -> None:
        """Test sun elevation returns False when sun position is unavailable."""
        mock_get_sun.return_value = None

        condition = Condition(
            type=ConditionType.SUN_ELEVATION_ABOVE,
            params={"value": 10},
        )
        assert engine._eval_sun_elevation(condition, above=True) is False
        assert engine._eval_sun_elevation(condition, above=False) is False

    @patch("custom_components.project_rules.engine.get_sun_position")
    def test_sun_elevation_at_exact_threshold(
        self, mock_get_sun, engine
    ) -> None:
        """Test sun elevation at exact threshold returns False (strict > / <)."""
        mock_get_sun.return_value = (180.0, 30.0)

        condition = Condition(
            type=ConditionType.SUN_ELEVATION_ABOVE,
            params={"value": 30},
        )
        # 30 > 30 is False
        assert engine._eval_sun_elevation(condition, above=True) is False
        # 30 < 30 is False
        assert engine._eval_sun_elevation(condition, above=False) is False


class TestConditionExceptionHandling:
    """Tests for exception handling in condition evaluation."""

    def test_exception_is_not_met_even_negated(self, engine, mock_hass) -> None:
        """A failing evaluation is never met, NOT included."""
        mock_hass.states.get.side_effect = RuntimeError("boom")
        params = {"entity_id": "light.a", "state": "on"}
        for negate in (False, True):
            condition = Condition(type=ConditionType.STATE_IS, params=params, negate=negate)
            assert engine._evaluate_final(condition) is False


class TestDayOfWeekCondition:
    """Tests for day_of_week condition evaluation."""

    def test_matching_weekday(self, engine) -> None:
        """Test matching current weekday."""
        condition = Condition(
            type=ConditionType.DAY_OF_WEEK,
            params={"days": ["mon", "tue", "wed", "thu", "fri"]},
        )
        with patch("custom_components.project_rules.engine.dt_util") as mock_dt:
            mock_dt.now.return_value.weekday.return_value = 2  # Wednesday
            assert engine._eval_day_of_week(condition) is True

    def test_non_matching_weekday(self, engine) -> None:
        """Test non-matching weekday (Saturday not in workdays)."""
        condition = Condition(
            type=ConditionType.DAY_OF_WEEK,
            params={"days": ["mon", "tue", "wed", "thu", "fri"]},
        )
        with patch("custom_components.project_rules.engine.dt_util") as mock_dt:
            mock_dt.now.return_value.weekday.return_value = 5  # Saturday
            assert engine._eval_day_of_week(condition) is False

    def test_weekend_only(self, engine) -> None:
        """Test weekend-only condition."""
        condition = Condition(
            type=ConditionType.DAY_OF_WEEK,
            params={"days": ["sat", "sun"]},
        )
        with patch("custom_components.project_rules.engine.dt_util") as mock_dt:
            mock_dt.now.return_value.weekday.return_value = 6  # Sunday
            assert engine._eval_day_of_week(condition) is True

    def test_empty_days_matches_all(self, engine) -> None:
        """Test empty days list matches any day."""
        condition = Condition(
            type=ConditionType.DAY_OF_WEEK,
            params={"days": []},
        )
        assert engine._eval_day_of_week(condition) is True

    def test_missing_days_param_matches_all(self, engine) -> None:
        """Test missing days param matches any day."""
        condition = Condition(
            type=ConditionType.DAY_OF_WEEK,
            params={},
        )
        assert engine._eval_day_of_week(condition) is True

    def test_single_day(self, engine) -> None:
        """Test single day selection."""
        condition = Condition(
            type=ConditionType.DAY_OF_WEEK,
            params={"days": ["fri"]},
        )
        with patch("custom_components.project_rules.engine.dt_util") as mock_dt:
            mock_dt.now.return_value.weekday.return_value = 4  # Friday
            assert engine._eval_day_of_week(condition) is True
            mock_dt.now.return_value.weekday.return_value = 3  # Thursday
            assert engine._eval_day_of_week(condition) is False


class TestWorkdayCondition:
    """Tests for workday condition evaluation."""

    def test_workday_sensor_on(self, engine) -> None:
        """Test workday sensor in 'on' state."""
        engine.hass.states.get.return_value = MockState("on")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday"},
        )
        assert engine._eval_workday(condition) is True

    def test_workday_sensor_off(self, engine) -> None:
        """Test workday sensor in 'off' state (weekend/holiday)."""
        engine.hass.states.get.return_value = MockState("off")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday"},
        )
        assert engine._eval_workday(condition) is False

    def test_workday_state_off_matches_non_workday(self, engine) -> None:
        """Test workday condition with state=off matches non-workday."""
        engine.hass.states.get.return_value = MockState("off")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday", "state": "off"},
        )
        assert engine._eval_workday(condition) is True

    def test_workday_state_off_rejects_workday(self, engine) -> None:
        """Test workday condition with state=off rejects workday."""
        engine.hass.states.get.return_value = MockState("on")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday", "state": "off"},
        )
        assert engine._eval_workday(condition) is False

    def test_workday_state_on_explicit(self, engine) -> None:
        """Test workday condition with explicit state=on."""
        engine.hass.states.get.return_value = MockState("on")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday", "state": "on"},
        )
        assert engine._eval_workday(condition) is True

    def test_workday_sensor_unavailable(self, engine) -> None:
        """Test unavailable sensor returns False."""
        engine.hass.states.get.return_value = MockState("unavailable")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday"},
        )
        assert engine._eval_workday(condition) is False

    def test_workday_sensor_unknown(self, engine) -> None:
        """Test unknown sensor returns False."""
        engine.hass.states.get.return_value = MockState("unknown")
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday"},
        )
        assert engine._eval_workday(condition) is False

    def test_workday_sensor_not_found(self, engine) -> None:
        """Test missing sensor returns False."""
        engine.hass.states.get.return_value = None
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={"entity_id": "binary_sensor.workday"},
        )
        assert engine._eval_workday(condition) is False

    def test_workday_missing_entity_id(self, engine) -> None:
        """Test missing entity_id returns False."""
        condition = Condition(
            type=ConditionType.WORKDAY,
            params={},
        )
        assert engine._eval_workday(condition) is False


class TestPreviewCondition:
    """Tests for the rule-editor live condition preview."""

    def test_preview_temperature_above_matched_with_actual(self, engine) -> None:
        """Global temp condition returns matched + rounded actual value."""
        engine.storage.outdoor_temp_sensor = "sensor.outdoor"
        engine.hass.states.get.return_value = MockState("28.53")
        cond = Condition(
            type=ConditionType.TEMPERATURE_ABOVE, params={"temperature": 25}
        )
        result = engine.preview_condition(cond)
        assert result["evaluable"] is True
        assert result["matched"] is True
        assert result["actual"] == 28.5
        assert result["kind"] == "temp"

    def test_preview_temperature_below_not_matched(self, engine) -> None:
        """Non-matching temp condition still reports the actual value."""
        engine.storage.outdoor_temp_sensor = "sensor.outdoor"
        engine.hass.states.get.return_value = MockState("28.0")
        cond = Condition(
            type=ConditionType.TEMPERATURE_BELOW, params={"temperature": 15}
        )
        result = engine.preview_condition(cond)
        assert result["matched"] is False
        assert result["actual"] == 28.0

    def test_preview_temperature_missing_sensor_actual_none(self, engine) -> None:
        """No sensor configured -> evaluable but actual is None."""
        engine.storage.outdoor_temp_sensor = None
        cond = Condition(
            type=ConditionType.TEMPERATURE_ABOVE, params={"temperature": 25}
        )
        result = engine.preview_condition(cond)
        assert result["evaluable"] is True
        assert result["actual"] is None

    def test_preview_state_is_actual(self, engine) -> None:
        """state_is returns the raw entity state as actual."""
        engine.hass.states.get.return_value = MockState("on")
        cond = Condition(
            type=ConditionType.STATE_IS,
            params={"entity_id": "binary_sensor.x", "state": "on"},
        )
        result = engine.preview_condition(cond)
        assert result["matched"] is True
        assert result["actual"] == "on"
        assert result["kind"] == "state"

    def test_preview_state_is_unavailable_actual_none(self, engine) -> None:
        """Unavailable entity yields no match and actual None."""
        engine.hass.states.get.return_value = MockState("unavailable")
        cond = Condition(
            type=ConditionType.STATE_IS,
            params={"entity_id": "binary_sensor.x", "state": "on"},
        )
        result = engine.preview_condition(cond)
        assert result["matched"] is False
        assert result["actual"] is None

    def test_preview_weather_actual(self, engine) -> None:
        """weather_is returns the raw weather state as actual."""
        engine.storage.weather_entity = "weather.home"
        engine.hass.states.get.return_value = MockState("rainy")
        cond = Condition(type=ConditionType.WEATHER_IS, params={"weather": ["rainy"]})
        result = engine.preview_condition(cond)
        assert result["matched"] is True
        assert result["actual"] == "rainy"
        assert result["kind"] == "weather"

    def test_preview_day_of_week_actual_is_code(self, engine) -> None:
        """day_of_week reports today's weekday code as actual."""
        cond = Condition(type=ConditionType.DAY_OF_WEEK, params={"days": []})
        result = engine.preview_condition(cond)
        assert result["kind"] == "day"
        assert result["actual"] in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

    def test_preview_sun_elevation_actual(self, engine) -> None:
        """sun_elevation reports current elevation rounded to 1 decimal."""
        with patch(
            "custom_components.project_rules.engine.get_sun_position",
            return_value=(180.0, 23.456),
        ):
            cond = Condition(
                type=ConditionType.SUN_ELEVATION_ABOVE, params={"elevation": 10}
            )
            result = engine.preview_condition(cond)
        assert result["matched"] is True
        assert result["actual"] == 23.5
        assert result["kind"] == "elevation"


class TestThresholdHysteresis:
    """Tests for temperature threshold hysteresis (deadband)."""

    @staticmethod
    def _cond(threshold: float = 19.0) -> Condition:
        return Condition(
            type=ConditionType.TEMPERATURE_ABOVE,
            params={"sensor": "sensor.outdoor", "temperature": threshold},
        )

    def test_stays_true_when_reading_dips_inside_band(self, engine, mock_hass) -> None:
        """Regression: a dip inside the deadband must not flip the condition.

        Real-world series from an outdoor sensor hovering at the threshold:
        19.1 -> 19.0 -> 19.1 flipped the rule twice and changed every target.
        """
        readings = ["19.1", "19.0", "19.1"]
        results = []
        for value in readings:
            mock_hass.states.get.return_value = MockState(value)
            results.append(engine._eval_temp_threshold(self._cond(), above=True))

        assert results == [True, True, True]

    def test_entering_requires_upper_band(self, engine, mock_hass) -> None:
        """From false, the condition turns true only above threshold + h."""
        mock_hass.states.get.return_value = MockState("18.0")
        assert engine._eval_temp_threshold(self._cond(), above=True) is False

        mock_hass.states.get.return_value = MockState("19.3")
        assert engine._eval_temp_threshold(self._cond(), above=True) is False

        mock_hass.states.get.return_value = MockState("19.6")
        assert engine._eval_temp_threshold(self._cond(), above=True) is True

    def test_leaving_requires_lower_band(self, engine, mock_hass) -> None:
        """From true, the condition turns false only below threshold - h."""
        mock_hass.states.get.return_value = MockState("20.0")
        assert engine._eval_temp_threshold(self._cond(), above=True) is True

        mock_hass.states.get.return_value = MockState("18.7")
        assert engine._eval_temp_threshold(self._cond(), above=True) is True

        mock_hass.states.get.return_value = MockState("18.4")
        assert engine._eval_temp_threshold(self._cond(), above=True) is False

    def test_below_is_mirrored(self, engine, mock_hass) -> None:
        """temperature_below applies the same band in the opposite direction."""
        mock_hass.states.get.return_value = MockState("18.0")
        assert engine._eval_temp_threshold(self._cond(), above=False) is True

        mock_hass.states.get.return_value = MockState("19.3")
        assert engine._eval_temp_threshold(self._cond(), above=False) is True

        mock_hass.states.get.return_value = MockState("19.6")
        assert engine._eval_temp_threshold(self._cond(), above=False) is False

    def test_zero_hysteresis_keeps_legacy_behaviour(
        self, engine, mock_hass, mock_storage
    ) -> None:
        """With h = 0 the evaluation stays a plain comparison."""
        mock_storage.threshold_hysteresis = 0.0
        readings = ["19.1", "19.0", "19.1"]
        results = []
        for value in readings:
            mock_hass.states.get.return_value = MockState(value)
            results.append(engine._eval_temp_threshold(self._cond(), above=True))

        assert results == [True, False, True]

    def test_state_is_keyed_per_sensor_and_threshold(self, engine, mock_hass) -> None:
        """Different thresholds keep independent hysteresis state."""
        mock_hass.states.get.return_value = MockState("19.1")
        assert engine._eval_temp_threshold(self._cond(19.0), above=True) is True
        # A different threshold starts cold and uses the hard boundary
        assert engine._eval_temp_threshold(self._cond(25.0), above=True) is False

        mock_hass.states.get.return_value = MockState("19.0")
        assert engine._eval_temp_threshold(self._cond(19.0), above=True) is True

    def test_first_evaluation_uses_hard_boundary(self, engine, mock_hass) -> None:
        """After a restart there is no prior state, so no band is applied."""
        mock_hass.states.get.return_value = MockState("19.1")
        assert engine._eval_temp_threshold(self._cond(), above=True) is True

    def test_preview_does_not_mutate_state(self, engine, mock_hass) -> None:
        """The rule editor preview must stay side-effect free."""
        mock_hass.states.get.return_value = MockState("19.1")
        engine.preview_condition(self._cond())

        assert engine._threshold_states == {}


class TestNumericState:
    """Tests for the numeric_state condition."""

    @staticmethod
    def _cond(value=1000, operator="above", hysteresis=0) -> Condition:
        return Condition(
            type=ConditionType.NUMERIC_STATE,
            params={
                "entity_id": "sensor.illumination",
                "operator": operator,
                "value": value,
                "hysteresis": hysteresis,
            },
        )

    def test_above_matches(self, engine, mock_hass) -> None:
        """A reading above the value matches."""
        mock_hass.states.get.return_value = MockState("1500")
        assert engine._eval_numeric_state(self._cond()) is True

    def test_above_does_not_match_below_value(self, engine, mock_hass) -> None:
        """A reading below the value does not match."""
        mock_hass.states.get.return_value = MockState("800")
        assert engine._eval_numeric_state(self._cond()) is False

    def test_below_operator_is_mirrored(self, engine, mock_hass) -> None:
        """operator=below inverts the comparison."""
        mock_hass.states.get.return_value = MockState("800")
        assert engine._eval_numeric_state(self._cond(operator="below")) is True

        mock_hass.states.get.return_value = MockState("1500")
        assert engine._eval_numeric_state(self._cond(operator="below")) is False

    def test_non_numeric_state_is_false(self, engine, mock_hass) -> None:
        """unavailable/unknown must not be treated as a number."""
        mock_hass.states.get.return_value = MockState("unavailable")
        assert engine._eval_numeric_state(self._cond()) is False

    def test_missing_entity_is_false(self, engine, mock_hass) -> None:
        """A condition without entity never matches."""
        mock_hass.states.get.return_value = MockState("1500")
        condition = Condition(
            type=ConditionType.NUMERIC_STATE, params={"value": 1000}
        )
        assert engine._eval_numeric_state(condition) is False

    def test_unknown_entity_is_false(self, engine, mock_hass) -> None:
        """A missing state object never matches."""
        mock_hass.states.get.return_value = None
        assert engine._eval_numeric_state(self._cond()) is False

    def test_per_condition_hysteresis_holds_value(self, engine, mock_hass) -> None:
        """The condition's own buffer creates a deadband in sensor units."""
        cond = self._cond(hysteresis=200)
        mock_hass.states.get.return_value = MockState("1300")
        assert engine._eval_numeric_state(cond) is True

        mock_hass.states.get.return_value = MockState("900")
        assert engine._eval_numeric_state(cond) is True

        mock_hass.states.get.return_value = MockState("700")
        assert engine._eval_numeric_state(cond) is False

    def test_global_temperature_buffer_does_not_apply(self, engine, mock_hass, mock_storage) -> None:
        """The Kelvin-based global buffer must not leak into sensor units."""
        mock_storage.threshold_hysteresis = 0.5
        cond = self._cond(hysteresis=0)
        mock_hass.states.get.return_value = MockState("1500")
        assert engine._eval_numeric_state(cond) is True

        mock_hass.states.get.return_value = MockState("999")
        assert engine._eval_numeric_state(cond) is False

    def test_dispatched_from_evaluate_condition(self, engine, mock_hass) -> None:
        """The type is wired into the condition dispatcher."""
        mock_hass.states.get.return_value = MockState("1500")
        assert engine._evaluate_condition(self._cond()) is True

    def test_preview_reports_actual_reading(self, engine, mock_hass) -> None:
        """The rule editor preview shows the raw sensor value."""
        mock_hass.states.get.return_value = MockState("1500")
        result = engine.preview_condition(self._cond())

        assert result["evaluable"] is True
        assert result["matched"] is True
        assert result["actual"] == 1500.0
        assert result["kind"] == "numeric"

    def test_preview_does_not_mutate_state(self, engine, mock_hass) -> None:
        """Preview stays side-effect free for numeric_state too."""
        mock_hass.states.get.return_value = MockState("1500")
        engine.preview_condition(self._cond(hysteresis=200))

        assert engine._threshold_states == {}


