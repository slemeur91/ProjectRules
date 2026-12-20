"""Templates without value, and differences that are not manual changes."""
from __future__ import annotations

import asyncio

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.project_rules import api, executor
from custom_components.project_rules.commands import Command
from custom_components.project_rules.verify import (
    expected_checks,
    mismatches,
    transition_time,
)
from tests.test_executor import BUREAU, SALON, _action, _when
from tests.test_verify_pause import Thermostat, _heat, home  # noqa: F401

SETPOINT = "input_number.consigne"
SENT = f"climate.set_temperature {BUREAU}"


def _template(value: str = f"{{{{ states('{SETPOINT}') }}}}") -> list[dict]:
    return [_action("climate.set_temperature", BUREAU, data={"temperature": value})]


def _temperature(home: Thermostat) -> float:  # noqa: F811
    return home.hass.states.get(BUREAU).attributes["temperature"]


class TestValueNotReady:
    @pytest.mark.asyncio
    async def test_nothing_sent_until_the_value_is_back(self, home) -> None:  # noqa: F811
        home.hass.states.async_set(SETPOINT, "20")
        await home.rule("T", actions=_template())
        assert home.sent() == [SENT]
        for away in ("unavailable", "unknown"):
            await home.set(SETPOINT, away)
            assert home.sent() == [] and home.status() is None
        # Same value: nothing. Another one: sent
        await home.set(SETPOINT, "20")
        assert home.sent() == []
        await home.set(SETPOINT, "unavailable")
        await home.set(SETPOINT, "22")
        assert home.sent() == [SENT] and _temperature(home) == 22

    @pytest.mark.asyncio
    async def test_change_through_a_template_error(self, home) -> None:  # noqa: F811
        home.hass.states.async_set(SETPOINT, "20")
        await home.rule("T", actions=_template(f"{{{{ states('{SETPOINT}') | float }}}}"))
        home.sent()
        await home.set(SETPOINT, "unavailable")
        await home.set(SETPOINT, "22")
        assert home.sent() == [SENT] and _temperature(home) == 22

    @pytest.mark.asyncio
    async def test_rule_winning_without_value_waits(self, home) -> None:  # noqa: F811
        home.hass.states.async_set(SETPOINT, "unavailable")
        await home.rule("T", actions=_template())
        await home.cycle()
        assert home.sent() == [] and home.status()["status"] == "value_waiting"
        assert len(home.logged("command_value_waiting")) == 1
        # Not handled: it starts again after a restart
        assert home.coordinator.executor._handled[BUREAU] is None
        await home.set(SETPOINT, "21")
        assert home.sent() == [SENT] and home.status() is None

    @pytest.mark.asyncio
    async def test_edited_while_waiting(self, home) -> None:  # noqa: F811
        home.hass.states.async_set(SETPOINT, "unavailable")
        await home.rule("T", actions=_template())
        await home.api(api.ws_rule_update, rule_id="maison__t", actions=_heat(19))
        await home.cycle()
        assert home.sent() == [SENT] and _temperature(home) == 19

    @pytest.mark.asyncio
    async def test_another_rule_while_waiting(self, home) -> None:  # noqa: F811
        home.hass.states.async_set(SETPOINT, "unavailable")
        await home.rule("T", conditions=_when("input.soir"), actions=_template())
        await home.rule("Reduit", actions=_heat(18))
        home.sent()
        await home.set("input.soir", "on")
        assert home.status()["status"] == "value_waiting"
        await home.set("input.soir", "off")
        assert home.sent() == [SENT] and home.status() is None

    @pytest.mark.asyncio
    async def test_failed_command_sent_with_the_next_value(self, home, monkeypatch) -> None:  # noqa: F811
        monkeypatch.setattr(executor, "RETRY_DELAY", 0)

        async def refuse(call) -> None:
            if call.data["temperature"] > 30:
                raise ServiceValidationError("too hot")
            home.manual(call.data["temperature"])
        home.effect = refuse
        home.hass.states.async_set(SETPOINT, "20")
        await home.rule("T", actions=_template())
        await home.set(SETPOINT, "40")
        for _ in range(10):
            await asyncio.sleep(0.005)
            await home.settle()
        assert home.status()["status"] == "failed"
        home.sent()
        # Same refused value: not tried for ever
        await home.cycle()
        assert home.sent() == []
        await home.set(SETPOINT, "22")
        assert home.sent() == [SENT] and _temperature(home) == 22
        assert home.status() is None


class TestNotAManualChange:
    def test_switched_off_after_a_setting(self, hass) -> None:
        """A set point then off: only "off" is checked (the set point may be gone)."""
        checks = expected_checks([
            Command("climate.set_temperature", {"temperature": 19}),
            Command("climate.turn_off", {}),
        ])
        assert list(checks) == ["state"]
        hass.states.async_set("climate.x", "off", {"temperature": None})
        assert not mismatches(checks, hass.states.get("climate.x"))
        # Off then a brightness: both are checked
        checks = expected_checks([
            Command("light.turn_off", {}), Command("light.turn_on", {"brightness": 128}),
        ])
        assert set(checks) == {"state", "@brightness"}

    @pytest.mark.parametrize(("attributes", "shown", "manual"), [
        ({"target_temp_step": 0.5}, 19.5, 19.0),
        ({"target_temp_step": 1}, 19, 20),
        ({}, 19.5, 19.0),  # step not told
        ({"target_temp_step": 0.1}, 19.3, 19.4),
    ])
    def test_thermostat_step(self, hass, attributes, shown, manual) -> None:
        checks = expected_checks([Command("climate.set_temperature", {"temperature": 19.3})])
        for temperature, same in ((shown, True), (manual, False)):
            hass.states.async_set("climate.x", "heat", {"temperature": temperature, **attributes})
            assert (not mismatches(checks, hass.states.get("climate.x"))) is same

    def test_number_and_fan_step(self, hass) -> None:
        hass.states.async_set("number.x", "15", {"step": 5})
        state = hass.states.get("number.x")
        assert not mismatches(expected_checks([Command("number.set_value", {"value": 13})]), state)
        assert mismatches(expected_checks([Command("number.set_value", {"value": 10})]), state)
        hass.states.async_set("fan.x", "on", {"percentage": 66, "percentage_step": 100 / 3})
        state = hass.states.get("fan.x")
        assert not mismatches(expected_checks([Command("fan.set_percentage", {"percentage": 50})]), state)
        assert mismatches(expected_checks([Command("fan.set_percentage", {"percentage": 33})]), state)

    @pytest.mark.asyncio
    async def test_rounded_setpoint_is_not_paused(self, home) -> None:  # noqa: F811
        async def rounded(call) -> None:
            home.manual(round(call.data["temperature"] * 2) / 2)
        home.effect = rounded
        await home.rule("C", actions=_heat(19.3))
        await home.later(11)
        assert home.status() is None and _temperature(home) == 19.5
        home.manual(20.5)
        await home.settle()
        assert home.status()["status"] == "paused"

    @pytest.mark.parametrize("data", [
        {"brightness": 0}, {"brightness_pct": 0}, {"brightness_pct": 0.1}])
    def test_brightness_zero_is_off(self, hass, data) -> None:
        checks = expected_checks([Command("light.turn_on", data)])
        hass.states.async_set("light.x", "off")
        assert not mismatches(checks, hass.states.get("light.x"))
        hass.states.async_set("light.x", "on", {"brightness": 100})
        assert mismatches(checks, hass.states.get("light.x"))

    def test_transition_time(self) -> None:
        assert transition_time([Command("light.turn_on", {"transition": 300}),
                                Command("light.turn_on", {"transition": "5"})]) == 300
        assert transition_time([Command("light.turn_on"), Command("x.y", {"transition": 9})]) == 0

    @pytest.mark.asyncio
    async def test_light_still_dimming(self, home) -> None:  # noqa: F811
        hass = home.hass
        hass.states.async_set(SALON, "on", {"brightness": 10})

        async def dim(_call) -> None:
            hass.states.async_set(SALON, "on", {"brightness": 40})
        home.effect = dim
        await home.rule("L", actions=[_action(
            "light.turn_on", SALON, data={"brightness_pct": 100, "transition": 300})])
        ex = home.coordinator.executor
        await home.later(11)
        assert not ex.is_paused(SALON)
        hass.states.async_set(SALON, "on", {"brightness": 255})
        await home.settle()
        await home.later(300)
        assert ex._watches[SALON].verified and not ex.is_paused(SALON)
        hass.states.async_set(SALON, "on", {"brightness": 90})
        await home.settle()
        assert ex.is_paused(SALON)
