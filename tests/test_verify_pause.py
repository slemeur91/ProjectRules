"""Check of the state after sending, and pause after a manual change."""
from __future__ import annotations

from unittest.mock import patch

import pytest
import pytest_asyncio
import voluptuous as vol
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.util import dt as dt_util

from custom_components.project_rules import api, executor
from custom_components.project_rules import coordinator as coordinator_mod
from custom_components.project_rules.commands import Command
from custom_components.project_rules.const import PAUSED_TARGETS_KEY, STARTUP_GRACE_PERIOD
from custom_components.project_rules.storage import SETTING_VALIDATORS
from custom_components.project_rules.verify import expected_checks, mismatches
from tests.test_executor import BUREAU, Home, _action, _when


def _heat(temperature: float) -> list[dict]:
    return [_action("climate.set_temperature", BUREAU, data={"temperature": temperature})]


class Thermostat(Home):
    """Home whose thermostat applies the commands, unless told to lose them."""

    def __init__(self, hass, entry) -> None:
        super().__init__(hass, entry)
        self.lose = 0
        self.effect = self._apply
        # Timers of the executor, on a clock of their own: [when, action, alive]
        self.clock = 0.0
        self.timers: list[list] = []
        hass.states.async_set(BUREAU, "heat", {"temperature": 15})

    async def _apply(self, call) -> None:
        if self.lose:
            self.lose -= 1
            return
        if call.service == "set_temperature":
            self.manual(call.data["temperature"])

    def manual(self, temperature: float, state: str = "heat") -> None:
        self.hass.states.async_set(BUREAU, state, {"temperature": temperature})

    def call_later(self, _hass, delay: float, action):
        timer = [self.clock + delay, action, True]
        self.timers.append(timer)
        return lambda: timer.__setitem__(2, False)

    async def later(self, seconds: float) -> None:
        """Let time pass (timers of the checks and pauses)."""
        self.clock += seconds
        while due := [t for t in self.timers if t[2] and t[0] <= self.clock]:
            for timer in due:
                timer[2] = False
                timer[1](None)
            await self.settle()
        await self.settle()

    def status(self) -> dict | None:
        return self.coordinator.executor.status(BUREAU)


@pytest_asyncio.fixture
async def home(hass, entry, monkeypatch) -> Thermostat:
    """Project "Maison" with a thermostat, checks after 10 s."""
    home = Thermostat(hass, entry)
    monkeypatch.setattr(executor, "async_call_later", home.call_later)
    home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
    home.storage.verify_delay = 10
    await home.api(api.ws_project_add, name="Maison")
    await home.cycle()
    return home


async def _confort(home: Thermostat) -> None:
    """Rule "Confort" (21) wins and is applied, "Reduit" (18) wins otherwise."""
    await home.rule("Confort", conditions=_when("input.soir"), actions=_heat(21))
    await home.rule("Reduit", actions=_heat(18))
    await home.set("input.soir", "on")
    home.sent()


class TestExpectedState:
    def test_services(self) -> None:
        checks = expected_checks([
            Command("climate.set_temperature", {"temperature": "21.0", "hvac_mode": "heat"}),
        ])
        assert {c.key for c in checks.values()} == {"@temperature", "state"}
        assert expected_checks([Command("light.turn_on", {"brightness_pct": 50})])["@brightness"].value == 128
        assert expected_checks([Command("cover.set_cover_position", {"position": 40})])
        assert expected_checks([Command("script.turn_on")]) == {}
        # The later command wins
        merged = expected_checks([Command("switch.turn_on"), Command("switch.turn_off")])
        assert merged["state"].value == "off"

    def test_matching(self, hass) -> None:
        hass.states.async_set("climate.x", "heat", {"temperature": 21.02})
        state = hass.states.get("climate.x")
        assert not mismatches(expected_checks([Command("climate.set_temperature", {"temperature": 21})]), state)
        assert mismatches(expected_checks([Command("climate.turn_off")]), state)
        assert not mismatches(expected_checks([Command("climate.turn_on")]), state)


class TestCheck:
    @pytest.mark.asyncio
    async def test_applied_nothing_more(self, home) -> None:
        await _confort(home)
        await home.later(11)
        assert home.sent() == []
        assert home.coordinator.executor._watches[BUREAU].verified
        assert home.status() is None

    @pytest.mark.asyncio
    async def test_lost_command_sent_again(self, home) -> None:
        await home.rule("Confort", conditions=_when("input.soir"), actions=_heat(21))
        await home.rule("Reduit", actions=_heat(18))
        home.sent()
        await home.later(11)
        home.lose = 1
        await home.set("input.soir", "on")
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.hass.states.get(BUREAU).attributes["temperature"] == 18
        await home.later(11)
        assert home.logged("not_applied") == ["temperature = 21.0 (18)"]
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.hass.states.get(BUREAU).attributes["temperature"] == 21

    @pytest.mark.asyncio
    async def test_lost_for_good(self, home) -> None:
        home.lose = 10
        await home.rule("Confort", actions=_heat(21))
        for _ in range(3):
            await home.later(11)
        assert len(home.sent()) == 3  # sent, then sent again twice
        assert home.logged("not_applied_failed") == ["temperature = 21.0 (15)"]
        assert home.status()["status"] == "unconfirmed"
        await home.later(11)
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_back_from_unavailable_in_another_state(self, home) -> None:
        await _confort(home)
        await home.later(11)
        home.manual(21, "unavailable")
        await home.settle()
        home.manual(15)
        await home.settle()
        assert home.logged("back_available") == ["temperature = 21.0 (15)"]
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert not home.coordinator.executor.is_paused(BUREAU)

    @pytest.mark.asyncio
    async def test_disabled(self, home) -> None:
        home.storage.verify_enabled = False
        home.lose = 1
        await home.rule("Confort", actions=_heat(21))
        home.sent()
        await home.later(11)
        assert home.sent() == []


class TestPause:
    @pytest.mark.asyncio
    async def test_manual_change_pauses_until_the_next_rule(self, home) -> None:
        await _confort(home)
        home.manual(23)  # changed by hand before the check
        await home.later(11)
        assert home.logged("manual_pause") == ["temperature = 21.0 (23)"]
        status = home.status()
        assert status["status"] == "paused" and status["until"] and status["rule_id"] == "maison__confort"
        assert home.storage._data[PAUSED_TARGETS_KEY][BUREAU]["rule_id"] == "maison__confort"
        await home.cycle()
        assert home.sent() == []
        # Another rule wins: the pause ends, it is applied
        await home.set("input.soir", "off")
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.status() is None
        assert home.logged("pause_end") == ["rule"]

    @pytest.mark.asyncio
    async def test_manual_change_after_the_check(self, home) -> None:
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        assert home.coordinator.executor.is_paused(BUREAU)
        # Back to the expected value: the pause ends, nothing is sent
        home.manual(21)
        await home.settle()
        assert not home.coordinator.executor.is_paused(BUREAU)
        assert home.logged("pause_end") == ["match"]
        assert home.sent() == []
        # Followed again
        home.manual(19)
        await home.settle()
        assert home.coordinator.executor.is_paused(BUREAU)

    @pytest.mark.asyncio
    async def test_pause_ends_after_its_duration(self, home) -> None:
        home.storage.manual_pause_minutes = 30
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        now = dt_util.utcnow().timestamp()
        with patch.object(executor, "_now", return_value=now + 29 * 60):
            await home.cycle()
        assert home.sent() == []
        with patch.object(executor, "_now", return_value=now + 31 * 60):
            await home.cycle()
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.logged("pause_end") == ["timeout"]
        assert home.hass.states.get(BUREAU).attributes["temperature"] == 21

    @pytest.mark.asyncio
    async def test_duration_mode_keeps_the_pause_over_rule_changes(self, home) -> None:
        home.storage.manual_pause_mode = "duration"
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        await home.set("input.soir", "off")
        assert home.sent() == []
        # Resumed by hand: the current winner (Reduit) is applied
        await home.api(api.ws_target_resume, target_id=BUREAU)
        await home.settle()
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.hass.states.get(BUREAU).attributes["temperature"] == 18
        await home.api(api.ws_target_resume, target_id=BUREAU, error="not_paused")

    @pytest.mark.asyncio
    async def test_former_off_mode_is_read_as_rule(self, home) -> None:
        # "No pause" was merged into "until another rule wins"
        home.storage._data["manual_pause_mode"] = "off"
        assert home.storage.manual_pause_mode == "rule"
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        assert home.status()["mode"] == "rule"
        assert home.status()["until"] is None
        assert vol.Schema(SETTING_VALIDATORS["manual_pause_mode"])("off") == "rule"
        with pytest.raises(vol.Invalid):
            vol.Schema(SETTING_VALIDATORS["manual_pause_mode"])("never")

    @pytest.mark.asyncio
    async def test_project_override(self, home) -> None:
        await home.api(api.ws_project_update, project_id="maison",
                       manual_pause={"mode": "duration", "minutes": 5})
        assert home.storage.projects["maison"].manual_pause == {"mode": "duration", "minutes": 5}
        await home.api(api.ws_project_update, project_id="maison",
                       manual_pause={"mode": "off", "minutes": None})
        assert home.storage.projects["maison"].manual_pause == {"mode": "rule", "minutes": None}
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        assert home.status()["mode"] == "rule"

    @pytest.mark.asyncio
    async def test_safety_rule_ends_the_pause(self, home) -> None:
        await home.rule("HorsGel", conditions=_when("input.fenetre"), safety=True, actions=_heat(7))
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        assert home.coordinator.executor.is_paused(BUREAU)
        await home.set("input.fenetre", "on")
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.logged("pause_end") == ["safety"]

    @pytest.mark.asyncio
    async def test_execute_ends_the_pause(self, home) -> None:
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        await home.api(api.ws_rule_execute, rule_id="maison__confort")
        await home.settle()
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert not home.coordinator.executor.is_paused(BUREAU)

    @pytest.mark.asyncio
    async def test_restored_after_restart_and_cleared_by_import(self, home) -> None:
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        stored = home.storage._data[PAUSED_TARGETS_KEY]
        fresh = executor.CommandExecutor(home.coordinator)
        fresh.restore()
        assert fresh.is_paused(BUREAU)
        await fresh.async_stop()
        data = home.storage.get_export_data()
        assert PAUSED_TARGETS_KEY not in data
        await home.api(api.ws_import_config, data=data)
        assert not home.coordinator.executor.is_paused(BUREAU)
        assert PAUSED_TARGETS_KEY not in home.storage._data
        assert stored  # was persisted

    @pytest.mark.asyncio
    async def test_settings_bounds(self, home) -> None:
        await home.api(api.ws_settings_update, manual_pause_mode="rule", verify_delay=30)
        assert home.storage.manual_pause_mode == "rule"
        with pytest.raises(vol.Invalid):
            vol.Schema(SETTING_VALIDATORS["verify_delay"])(5)


class TestAuditFixes:
    @pytest.mark.asyncio
    async def test_no_pause_when_no_rule_wins_any_more(self, home) -> None:
        home.storage.manual_pause_mode = "duration"
        await home.rule("Confort", conditions=_when("input.soir"), actions=_heat(21))
        await home.set("input.soir", "on")
        await home.later(11)
        await home.set("input.soir", "off")
        home.manual(19)
        await home.settle()
        assert not home.coordinator.executor.is_paused(BUREAU)
        assert home.logged("manual_pause") == []

    @pytest.mark.asyncio
    async def test_expired_pause_waits_for_the_end_of_startup(self, home) -> None:
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        ex = home.coordinator.executor
        ex._paused[BUREAU]["until"] = dt_util.utcnow().timestamp() - 10
        home.coordinator._startup_time = coordinator_mod.monotonic()  # restarting
        ex._schedule_pause_end(BUREAU)
        await home.later(0)
        await home.cycle()
        assert home.sent() == [] and ex.is_paused(BUREAU)
        await home.api(api.ws_target_resume, target_id=BUREAU, error="starting")
        home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
        await home.cycle()
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.logged("pause_end") == ["timeout"]

    @pytest.mark.asyncio
    async def test_cover_still_moving_is_checked_when_it_stops(self, home) -> None:
        hass = home.hass
        hass.services.async_register("cover", "set_cover_position", home._handle)
        async_set_service_schema(hass, "cover", "set_cover_position",
                                 {"target": {"entity": {"domain": "cover"}}})
        hass.states.async_set("cover.velux", "closed", {"current_position": 0})

        async def move(call) -> None:
            hass.states.async_set("cover.velux", "opening", {"current_position": 30})
        home.effect = move
        await home.rule("Ouvre", actions=[_action("cover.set_cover_position", "cover.velux",
                                                  data={"position": 100})])
        await home.later(11)
        ex = home.coordinator.executor
        assert not ex.is_paused("cover.velux")
        hass.states.async_set("cover.velux", "opening", {"current_position": 80})
        await home.settle()
        hass.states.async_set("cover.velux", "open", {"current_position": 100})
        await home.settle()
        assert ex._watches["cover.velux"].verified and not ex.is_paused("cover.velux")

    @pytest.mark.asyncio
    async def test_check_turned_off_stops_following(self, home) -> None:
        await _confort(home)
        await home.later(11)
        home.storage.verify_enabled = False
        home.manual(19)
        await home.settle()
        assert not home.coordinator.executor.is_paused(BUREAU)
        assert BUREAU not in home.coordinator.executor._watches


class TestEntities:
    @pytest.mark.asyncio
    async def test_sensor_and_resume_button(self, home) -> None:
        hass = home.hass
        sensor, button = "sensor.maison_cibles_hors_de_la_regle", "button.maison_reprendre"
        assert hass.states.get(sensor).state == "0"
        await _confort(home)
        await home.later(11)
        home.manual(19)
        await home.settle()
        state = hass.states.get(sensor)
        assert state.state == "1"
        [paused] = state.attributes["targets"]
        assert paused["entity_id"] == BUREAU and paused["rule"] == "Confort"
        assert paused["mode"] == "first" and paused["until"]
        # Pressed during startup: refused
        home.coordinator._startup_time = coordinator_mod.monotonic()
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
        home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
        await home.settle()
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert hass.states.get(sensor).state == "0"
        assert hass.states.get(sensor).attributes["targets"] == []
        # Nothing paused: pressing does nothing
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
        await home.settle()
        assert home.sent() == []
