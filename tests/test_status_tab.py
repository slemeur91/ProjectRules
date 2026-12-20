"""Data of the status tab: since when, values expected, sending again one target."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.util import dt as dt_util

from custom_components.project_rules import api
from custom_components.project_rules import coordinator as coordinator_mod
from custom_components.project_rules.const import RULE_SINCE_KEY, SCENARIO_SINCE_KEY
from tests.test_executor import BUREAU, _when
from tests.test_verify_pause import _confort, _heat, home  # noqa: F401


async def _config(home) -> dict:  # noqa: F811
    return await home.api(api.ws_get_config)


def _later(minutes: float):
    """Wall clock of the coordinator, some minutes from now."""
    now = dt_util.utcnow().timestamp() + minutes * 60
    return patch.object(coordinator_mod, "_wall_now", return_value=now)


class TestSince:
    @pytest.mark.asyncio
    async def test_rule_since_changes_only_with_the_winner(self, home) -> None:  # noqa: F811
        await _confort(home)
        first = (await _config(home))["live_targets"][BUREAU]["since"]
        assert first and home.storage._data[RULE_SINCE_KEY][BUREAU][0] == "maison__confort"
        # Same winner later: unchanged
        with _later(30):
            await home.cycle()
        assert (await _config(home))["live_targets"][BUREAU]["since"] == first
        # Another winner: a new start
        with _later(60):
            await home.set("input.soir", "off")
        live = (await _config(home))["live_targets"][BUREAU]
        assert live["rule_id"] == "maison__reduit"
        start = dt_util.parse_datetime(live["since"])
        assert start - dt_util.parse_datetime(first) >= timedelta(minutes=59)

    @pytest.mark.asyncio
    async def test_kept_across_a_restart_and_renames(self, home) -> None:  # noqa: F811
        await _confort(home)
        first = (await _config(home))["live_targets"][BUREAU]["since"]
        # A restart forgets the last winners, not the stored start
        home.coordinator._last_matching_rules.clear()
        with _later(30):
            await home.cycle()
        assert (await _config(home))["live_targets"][BUREAU]["since"] == first
        # During the startup grace another winner (entities not back yet)
        # does not reset it
        home.coordinator._startup_time += 10**6
        await home.set("input.soir", "off")
        assert home.storage._data[RULE_SINCE_KEY][BUREAU][0] == "maison__confort"
        home.coordinator._startup_time -= 10**6
        await home.set("input.soir", "on")
        assert (await _config(home))["live_targets"][BUREAU]["since"] == first
        home.coordinator.rename_rule_references("maison__confort", "maison__confort_2")
        assert home.storage._data[RULE_SINCE_KEY][BUREAU][0] == "maison__confort_2"

    @pytest.mark.asyncio
    async def test_no_rule_no_since(self, home) -> None:  # noqa: F811
        await home.rule("Confort", conditions=_when("input.soir"), actions=_heat(21))
        await home.set("input.soir", "on")
        await home.set("input.soir", "off")
        live = (await _config(home))["live_targets"][BUREAU]
        assert live["rule_id"] is None and live["since"] is None
        assert BUREAU not in home.storage._data[RULE_SINCE_KEY]

    @pytest.mark.asyncio
    async def test_scenario_since(self, home) -> None:  # noqa: F811
        config = await _config(home)
        project = config["projects"]["maison"]
        first = project["scenario_since"]
        assert first and home.storage._data[SCENARIO_SINCE_KEY]["maison"][0] == project["active_scenario_id"]
        other = await home.api(api.ws_scenario_add, project_id="maison", name="Absence")
        new_id = next(s for s, v in other["scenarios"].items() if v["name"] == "Absence")
        with _later(45):
            await home.api(api.ws_scenario_update, scenario_id=new_id, activate=True)
        project = (await _config(home))["projects"]["maison"]
        assert project["active_scenario_id"] == new_id and project["scenario_since"] != first
        # A removed project is forgotten
        await home.api(api.ws_project_delete, project_id="maison")
        await home.cycle()
        assert "maison" not in home.storage._data[SCENARIO_SINCE_KEY]

    @pytest.mark.asyncio
    async def test_not_exported(self, home) -> None:  # noqa: F811
        await _confort(home)
        data = home.storage.get_export_data()
        assert RULE_SINCE_KEY not in data and SCENARIO_SINCE_KEY not in data


class TestExpected:
    @pytest.mark.asyncio
    async def test_values_asked_where_the_target_differs(self, home) -> None:  # noqa: F811
        await _confort(home)
        await home.later(11)
        assert "expected" not in (await _config(home))["live_targets"][BUREAU]
        home.manual(23)
        await home.settle()
        live = (await _config(home))["live_targets"][BUREAU]
        assert live["command"]["status"] == "paused"
        assert live["expected"] == [{"key": "@temperature", "value": 21.0, "negate": False}]


class TestSendAgain:
    @pytest.mark.asyncio
    async def test_sends_the_winner_of_one_target(self, home) -> None:  # noqa: F811
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        await home.api(api.ws_target_execute, target_id=BUREAU)
        await home.settle()
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert not home.coordinator.executor.is_paused(BUREAU)
        assert home.hass.states.get(BUREAU).attributes["temperature"] == 21

    @pytest.mark.asyncio
    async def test_refused_without_rule_or_during_startup(self, home) -> None:  # noqa: F811
        await home.api(api.ws_target_execute, target_id=BUREAU, error="no_rule")
        await _confort(home)
        home.coordinator._startup_time += 10**6
        await home.api(api.ws_target_execute, target_id=BUREAU, error="starting")
