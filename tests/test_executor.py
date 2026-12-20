"""Commands of the rules, sent through a real Home Assistant core."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_set_service_schema

from custom_components.project_rules import api, executor
from custom_components.project_rules.const import HANDLED_RULES_KEY, STARTUP_GRACE_PERIOD
from tests.helpers import call_api

SALON, CUISINE, BUREAU = "light.salon", "light.cuisine", "climate.bureau"


def _action(service: str, *entity_ids: str, **extra) -> dict:
    return {"service": service, "entity_ids": list(entity_ids or (SALON,)), **extra}


ON = [_action("light.turn_on", data={"brightness_pct": 60})]
OFF = [_action("light.turn_off")]
TWO = [_action("light.turn_off"), _action("light.turn_on")]


def _when(entity: str) -> list[dict]:
    return [{"type": "state_is", "params": {"entity_id": entity, "state": "on"}}]


class Home:
    """The integration with one project, and the calls it makes."""

    def __init__(self, hass, entry) -> None:
        self.hass, self.entry = hass, entry
        self.calls: list[tuple[str, dict]] = []
        # Replaces the effect of a service: raise or wait
        self.effect: Callable | None = None
        for domain, service in (
            ("light", "turn_on"), ("light", "turn_off"),
            ("climate", "set_hvac_mode"), ("climate", "set_temperature"),
        ):
            hass.services.async_register(domain, service, self._handle)
            async_set_service_schema(
                hass, domain, service, {"target": {"entity": {"domain": domain}}}
            )
        hass.services.async_register("light", "reload", self._handle)
        for entity_id in (SALON, CUISINE, BUREAU):
            hass.states.async_set(entity_id, "off")

    async def _handle(self, call) -> None:
        self.calls.append((f"{call.domain}.{call.service}", dict(call.data)))
        if self.effect is not None:
            await self.effect(call)

    @property
    def coordinator(self):
        return self.entry.runtime_data.coordinator

    @property
    def storage(self):
        return self.entry.runtime_data.storage

    async def api(self, handler, **msg):
        return await call_api(self.hass, self.entry, handler, **msg)

    async def rule(self, name: str, **msg) -> None:
        await self.api(api.ws_rule_add, project_id="maison", name=name, **msg)
        await self.cycle()

    async def set(self, entity_id: str, state: str) -> None:
        self.hass.states.async_set(entity_id, state)
        await self.cycle()

    async def cycle(self) -> None:
        await self.coordinator.async_refresh()
        await self.settle()

    async def settle(self) -> None:
        """Let the background jobs run (not awaited by async_block_till_done)."""
        for _ in range(20):
            await asyncio.sleep(0)
        await self.hass.async_block_till_done()

    async def until(self, condition: Callable[[], Any]) -> None:
        """Wait for something that takes a real delay, however slow the machine is."""
        async with asyncio.timeout(10):
            while not condition():
                await asyncio.sleep(0.005)
        await self.settle()

    def sent(self) -> list[str]:
        """Services called since the last time, as "service target"."""
        calls, self.calls = self.calls, []
        return [f"{service} {data['entity_id']}" for service, data in calls]

    def logged(self, key: str) -> list[str]:
        return [
            e["data"]["commands"] for e in self.coordinator.log_storage.get_entries("command")
            if e["data"]["key"] == key
        ]


@pytest_asyncio.fixture
async def home(hass, entry):
    """Project "Maison", out of the grace period."""
    home = Home(hass, entry)
    home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
    await home.api(api.ws_project_add, name="Maison")
    await home.cycle()
    return home


class TestSending:
    @pytest.mark.asyncio
    async def test_sent_once_then_manual_changes_are_respected(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        await home.set("input.soir", "on")
        assert home.calls == [("light.turn_on", {"brightness_pct": 60, "entity_id": SALON})]
        home.sent()
        await home.set(SALON, "off")
        await home.cycle()
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_nothing_sent_without_winner_then_sent_again(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        await home.set("input.soir", "on")
        home.sent()
        await home.set("input.soir", "off")
        assert home.sent() == []
        await home.set("input.soir", "on")
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_default_rule_and_identical_commands(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=OFF)
        await home.rule("Defaut", actions=OFF)
        assert home.sent() == [f"light.turn_off {SALON}"]
        await home.set("input.soir", "on")
        assert home.sent() == [f"light.turn_off {SALON}"]

    @pytest.mark.asyncio
    async def test_no_action_masks_and_sends_nothing(self, home) -> None:
        await home.rule("Pause", conditions=_when("input.pause"), no_action=True,
                        actions=OFF, hold_ids=[SALON])
        await home.rule("Defaut", actions=ON)
        home.sent()
        await home.set("input.pause", "on")
        assert home.sent() == []
        await home.set("input.pause", "off")
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_each_entity_gets_its_own_actions_in_order(self, home) -> None:
        """Different settings for two lights, and another type, in one rule."""
        await home.rule("Soir", conditions=_when("input.soir"), actions=[
            _action("light.turn_off", SALON, CUISINE),
            _action("light.turn_on", CUISINE, data={"brightness_pct": 10}),
            _action("climate.set_hvac_mode", BUREAU, data={"hvac_mode": "heat"}),
            _action("climate.set_temperature", BUREAU, data={"temperature": 20.5}),
        ])
        await home.set("input.soir", "on")
        calls = home.sent()
        assert len(calls) == 5
        assert [c for c in calls if SALON in c] == [f"light.turn_off {SALON}"]
        assert [c for c in calls if CUISINE in c] == [
            f"light.turn_off {CUISINE}", f"light.turn_on {CUISINE}",
        ]
        assert [c for c in calls if BUREAU in c] == [
            f"climate.set_hvac_mode {BUREAU}", f"climate.set_temperature {BUREAU}",
        ]

    @pytest.mark.asyncio
    async def test_only_the_entities_the_rule_wins(self, home) -> None:
        await home.rule("Salon", conditions=_when("input.salon"), actions=OFF)
        await home.rule("Tout", actions=[_action("light.turn_on", SALON, CUISINE)])
        home.sent()
        await home.set("input.salon", "on")
        assert home.sent() == [f"light.turn_off {SALON}"]
        assert home.coordinator.get_active_rules() == {"maison__salon": [SALON], "maison__tout": [CUISINE]}

    @pytest.mark.asyncio
    async def test_adding_an_entity_only_sends_to_it(self, home) -> None:
        """The rule starts to win it; nothing changes for the others."""
        await home.rule("Tout", actions=ON)
        home.sent()
        await home.api(api.ws_rule_update, rule_id="maison__tout",
                       actions=[_action("light.turn_on", SALON, CUISINE)])
        await home.cycle()
        assert home.sent() == [f"light.turn_on {CUISINE}"]

    @pytest.mark.asyncio
    async def test_entity_removed_from_a_rule_goes_to_the_next_one(self, home) -> None:
        await home.rule("Haut", actions=ON)
        await home.rule("Bas", actions=OFF)
        home.sent()
        await home.api(api.ws_rule_update, rule_id="maison__haut", actions=[])
        await home.cycle()
        assert home.sent() == [f"light.turn_off {SALON}"]

    @pytest.mark.asyncio
    async def test_switches_and_scenarios_apply_at_once(self, home) -> None:
        """Quickly off then on is never missed (no debounce)."""
        await home.rule("Defaut", actions=ON)
        home.sent()
        for enabled in (False, True):
            await home.api(api.ws_project_update, project_id="maison", enabled=enabled)
        await home.settle()
        assert home.sent() == [f"light.turn_on {SALON}"]
        for service in ("turn_off", "turn_on"):
            await home.hass.services.async_call(
                "switch", service, {"entity_id": "switch.project_rules_project_rules"}, blocking=True
            )
        await home.settle()
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_safety_rule_is_sent_once_even_when_held(self, home) -> None:
        await home.rule(
            "Incendie", conditions=_when("input.fumee"), safety=True, manual_rearm=True,
            actions=ON, priority=99,
        )
        await home.rule("Defaut", actions=OFF, priority=1)
        home.sent()
        await home.api(api.ws_project_update, project_id="maison", enabled=False)
        await home.set("input.fumee", "on")
        assert home.sent() == [f"light.turn_on {SALON}"]
        await home.set("input.fumee", "off")
        await home.set(SALON, "off")
        assert home.sent() == []
        await home.api(api.ws_project_update, project_id="maison", enabled=True)
        await home.api(api.ws_rearm)
        await home.cycle()
        assert home.sent() == [f"light.turn_off {SALON}"]


class TestEdits:
    @pytest.mark.asyncio
    async def test_saving_or_renaming_sends_nothing_execute_does(self, home) -> None:
        await home.rule("Defaut", actions=ON)
        home.sent()
        await home.api(api.ws_rule_update, rule_id="maison__defaut", name="Repos", actions=OFF)
        await home.cycle()
        assert home.sent() == []
        await home.api(api.ws_rule_execute, rule_id="maison__repos")
        await home.settle()
        assert home.sent() == [f"light.turn_off {SALON}"]

    @pytest.mark.asyncio
    async def test_execute_refused_when_it_would_do_nothing(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        await home.api(api.ws_rule_execute, rule_id="maison__soir", error="rule_not_winning")
        await home.rule("Vide", no_action=True, hold_ids=[SALON])
        await home.api(api.ws_rule_execute, rule_id="maison__vide", error="no_command")
        home.coordinator._startup_time += STARTUP_GRACE_PERIOD + 1
        await home.api(api.ws_rule_execute, rule_id="maison__vide", error="starting")
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_recreated_rule_is_a_new_winner(self, home) -> None:
        """Same id, deleted and created between two cycles."""
        await home.rule("Defaut", actions=ON)
        home.sent()
        with patch.object(home.coordinator, "async_request_refresh"):
            await home.api(api.ws_rule_delete, rule_id="maison__defaut")
            await home.api(api.ws_rule_add, project_id="maison", name="Defaut",
                           actions=OFF)
        await home.cycle()
        assert home.sent() == [f"light.turn_off {SALON}"]

    @pytest.mark.asyncio
    async def test_only_target_services_without_other_targets(self, home) -> None:
        on = "light.turn_on"
        for action in (
            _action("climate.set_hvac_mode"),
            _action("light.reload"),
            _action("light.unknown"),
            _action("homeassistant.turn_on"),
            _action(on, SALON, BUREAU),
            _action(on, "salon"),
            {"service": on},
            {"service": on, "entity_ids": SALON},
            _action(on, data={"entity_id": CUISINE}),
            _action(on, data={"extra": [{"Area_ID": "salon"}]}),
            _action(on, data_yaml="device_id: abc"),
            _action(on, data={"brightness_pct": "{{ 10 "}),
            _action(on, data_yaml="at: 2026-01-01"),
            _action(on, data_yaml="on: 1"),
            _action(on, data_yaml="- 1"),
            _action(on, data_yaml="a: ["),
            _action(on, data_yaml="a: &a [*a]"),
            _action(on, data={"a": float("nan")}),
            "light.turn_on",
        ):
            await home.api(api.ws_rule_add, project_id="maison", name="X",
                           actions=[action], error="invalid_actions")
        for actions in (ON * 51, {"light": ON}):
            await home.api(api.ws_rule_add, project_id="maison", name="X",
                           actions=actions, error="invalid_actions")
        assert home.storage.rules == {}
        await home.rule("Y", actions=[_action(on, data_yaml='effect: "x"\nrgb: [1, 2]')])
        assert home.calls[0][1] == {"effect": "x", "rgb": [1, 2], "entity_id": SALON}

    @pytest.mark.asyncio
    async def test_data_can_never_replace_the_target(self, home) -> None:
        """Second protection, when sending (the first one refuses the data)."""
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        home.storage.rules["maison__soir"].actions[0].data["entity_id"] = CUISINE
        await home.set("input.soir", "on")
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_saved_command_kept_while_its_service_is_missing(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        home.hass.services.async_remove("light", "turn_on")
        await home.api(api.ws_rule_update, rule_id="maison__soir", name="Nuit", actions=ON)
        await home.set("input.soir", "on")
        assert home.sent() == []
        assert "unknown service" in home.coordinator.executor.status(SALON)["error"]

    @pytest.mark.asyncio
    async def test_new_entity_must_exist_but_a_saved_one_may_be_missing(self, home) -> None:
        for msg in ({"actions": [_action("light.turn_on", "light.absente")]},
                    {"no_action": True, "hold_ids": ["light.absente"]}):
            detail = await home.api(api.ws_rule_add, project_id="maison", name="X", **msg,
                                    error="target_not_entity")
            assert detail == "light.absente"
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        home.hass.states.async_remove(SALON)
        await home.api(api.ws_rule_update, rule_id="maison__soir", actions=OFF)


class TestFailures:
    @pytest.mark.asyncio
    async def test_unavailable_target_waits(self, home) -> None:
        await home.set(SALON, "unavailable")
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        await home.set("input.soir", "on")
        assert home.sent() == []
        assert home.coordinator.executor.status(SALON)["status"] == "waiting"
        home.hass.states.async_set(SALON, "off")
        await home.settle()
        assert home.sent() == [f"light.turn_on {SALON}"]
        assert home.coordinator.executor.status(SALON) is None

    @pytest.mark.asyncio
    async def test_back_available_but_the_rule_no_longer_wins(self, home) -> None:
        """Evaluated again before sending, not only at the next cycle."""
        await home.set(SALON, "unavailable")
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        await home.set("input.soir", "on")
        with patch.object(home.coordinator, "_schedule_refresh"):
            home.hass.states.async_set("input.soir", "off")
            home.hass.states.async_set(SALON, "off")
            await home.settle()
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_retries_resume_at_the_failed_command(self, home) -> None:
        failures = 1

        async def effect(call) -> None:
            nonlocal failures
            if call.service == "turn_on" and failures:
                failures -= 1
                raise HomeAssistantError("bridge offline")

        home.effect = effect
        # The retry waits for the test, not for a delay
        retry = asyncio.Event()

        async def wait(_self, _job, delay: float) -> None:
            assert delay == executor.RETRY_DELAY
            await retry.wait()

        status = home.coordinator.executor.status
        with patch.object(executor.CommandExecutor, "_async_sleep", wait):
            await home.rule("Defaut", actions=TWO)
            assert status(SALON)["error"] == "bridge offline"
            retry.set()
            await home.until(lambda: status(SALON) is None)
        assert home.sent() == [
            f"light.turn_off {SALON}", f"light.turn_on {SALON}", f"light.turn_on {SALON}",
        ]
        assert home.coordinator.executor.status(SALON) is None

    @pytest.mark.asyncio
    async def test_gives_up_after_two_retries(self, home) -> None:
        async def effect(call) -> None:
            raise HomeAssistantError("bridge offline")

        home.effect = effect
        with patch.object(executor, "RETRY_DELAY", 0.01):
            await home.rule("Defaut", actions=TWO)
            await home.until(
                lambda: (home.coordinator.executor.status(SALON) or {}).get("status") == "failed"
            )
        assert home.sent() == [f"light.turn_off {SALON}"] * 3
        assert home.coordinator.executor.status(SALON)["status"] == "failed"
        assert home.logged("command_failed") == ["light.turn_off"]
        await home.cycle()
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_unreadable_service_descriptions_are_an_error(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=ON)
        with patch.object(executor, "async_service_problem", side_effect=OSError("boom")):
            await home.set("input.soir", "on")
        assert home.sent() == []
        status = home.coordinator.executor.status(SALON)
        assert (status["status"], status["error"]) == ("retry", "light.turn_on: boom")

    @pytest.mark.asyncio
    async def test_no_answer_is_an_error(self, home) -> None:
        async def effect(call) -> None:
            await asyncio.sleep(10)

        home.effect = effect
        with patch.object(executor, "COMMAND_TIMEOUT", 0.01):
            await home.rule("Defaut", actions=ON)
            await home.until(lambda: (home.coordinator.executor.status(SALON) or {}).get("error"))
        assert "no answer" in home.coordinator.executor.status(SALON)["error"]

    @pytest.mark.asyncio
    async def test_retry_stops_when_another_rule_wins(self, home) -> None:
        async def effect(call) -> None:
            if call.service == "turn_on":
                raise HomeAssistantError("bridge offline")

        home.effect = effect
        await home.rule("Soir", conditions=_when("input.soir"), actions=OFF)
        await home.rule("Defaut", actions=ON)
        home.sent()
        await home.set("input.soir", "on")
        assert home.sent() == [f"light.turn_off {SALON}"]
        assert home.coordinator.executor.status(SALON) is None


class TestOverlap:
    @pytest_asyncio.fixture
    async def blocked(self, home):
        """Rule "Defaut" stuck in the first of its two commands."""
        home.release = asyncio.Event()
        home.active = home.most_active = 0

        async def effect(call) -> None:
            home.active += 1
            home.most_active = max(home.most_active, home.active)
            try:
                await home.release.wait()
            finally:
                home.active -= 1

        home.effect = effect
        for name in ("a", "b"):
            await home.rule(f"Rule {name}", conditions=_when(f"input.{name}"), actions=ON)
        await home.rule("Defaut", actions=TWO)
        assert home.sent() == [f"light.turn_off {SALON}"]
        return home

    @pytest.mark.asyncio
    async def test_remaining_commands_are_dropped_without_overlap(self, blocked) -> None:
        await blocked.set("input.b", "on")
        await blocked.set("input.a", "on")
        assert blocked.sent() == []
        blocked.release.set()
        await blocked.settle()
        # Only the last winner: neither the second command nor "Rule b"
        assert blocked.sent() == [f"light.turn_on {SALON}"]
        assert blocked.most_active == 1
        assert blocked.storage._data[HANDLED_RULES_KEY] == {SALON: "maison__rule_a"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("change", ["rule", "master", "project", "no_action"])
    async def test_next_command_never_sent_once_forbidden(self, blocked, change) -> None:
        """Checked before each command, even without any new cycle."""
        storage = blocked.storage
        if change == "master":
            storage.enabled = False
        elif change == "project":
            storage._data["projects"]["maison"]["enabled"] = False
            storage._invalidate_cache()
        else:
            key, value = ("enabled", False) if change == "rule" else ("no_action", True)
            storage._data["rules"]["maison__defaut"][key] = value
            storage._invalidate_cache()
        blocked.release.set()
        await blocked.settle()
        assert blocked.sent() == []

    @pytest.mark.asyncio
    async def test_import_between_two_commands_sends_nothing_more(self, blocked) -> None:
        """Same rule id, and no cycle before the first command ends."""
        data = blocked.storage.get_export_data()
        data["rules"]["maison__defaut"]["actions"] = ON
        await blocked.storage.async_import_data(data, blocked.coordinator.executor.reset)
        blocked.release.set()
        await blocked.settle()
        assert blocked.sent() == []

    @pytest.mark.asyncio
    async def test_unload_stops_every_task(self, blocked) -> None:
        await blocked.set("input.b", "on")
        running = set(blocked.coordinator.executor._running)
        assert len(running) == 2
        await blocked.hass.config_entries.async_unload(blocked.entry.entry_id)
        assert all(task.done() for task in running)
        blocked.release.set()
        await blocked.settle()
        assert blocked.sent() == []

    @pytest.mark.asyncio
    async def test_stop_cancels_superseded_tasks_too(self, blocked) -> None:
        """Without relying on the unload of the config entry."""
        await blocked.set("input.b", "on")
        await blocked.coordinator.executor.async_stop()
        assert blocked.active == 0
        assert not blocked.coordinator.executor._running

    @pytest.mark.asyncio
    async def test_home_assistant_stopping_sends_nothing_more(self, blocked) -> None:
        blocked.coordinator._async_on_ha_stop(None)
        blocked.release.set()
        await blocked.settle()
        assert blocked.sent() == []


class TestRestart:
    @staticmethod
    async def _reload(home: Home) -> None:
        await home.hass.config_entries.async_reload(home.entry.entry_id)
        await home.cycle()
        assert home.sent() == []  # grace period
        home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
        await home.cycle()

    @pytest.mark.asyncio
    async def test_same_winner_sends_nothing(self, home) -> None:
        await home.rule("Defaut", actions=ON)
        home.sent()
        await self._reload(home)
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_new_winner_is_sent_after_the_grace_period(self, home) -> None:
        await home.rule("Soir", conditions=_when("input.soir"), actions=OFF)
        await home.rule("Defaut", actions=ON)
        home.sent()
        with patch.object(home.coordinator, "_schedule_refresh"):
            home.hass.states.async_set("input.soir", "on")
        await self._reload(home)
        assert home.sent() == [f"light.turn_off {SALON}"]

    @pytest.mark.asyncio
    async def test_waiting_commands_are_not_lost(self, home) -> None:
        await home.set(SALON, "unavailable")
        await home.rule("Defaut", actions=ON)
        await self._reload(home)
        await home.set(SALON, "off")
        assert home.sent() == [f"light.turn_on {SALON}"]


class TestBaseline:
    """The first winners of a replaced configuration send nothing."""

    @pytest_asyncio.fixture
    async def imported(self, home) -> dict:
        """Configuration whose only rule would turn the living room off."""
        await home.rule("Defaut", actions=ON)
        data = home.storage.get_export_data()
        assert data["rules"]["maison__defaut"]["actions"] == ON
        assert HANDLED_RULES_KEY not in data and "test_mode" not in data["projects"]["maison"]
        data["rules"]["maison__nouvelle"] = {
            **data["rules"].pop("maison__defaut"), "id": "maison__nouvelle", "name": "Nouvelle", "actions": OFF,
        }
        home.sent()
        return data

    @staticmethod
    async def _import(home: Home, data: dict, by_service: bool = False) -> None:
        if by_service:
            with patch("custom_components.project_rules.services._read_import_file", return_value=data):
                await home.hass.services.async_call(
                    "project_rules", "import_config", {"path": "x.yaml"}, blocking=True
                )
        else:
            await home.api(api.ws_import_config, data=data)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("by_service", [False, True])
    async def test_import_even_with_a_cycle_while_saving(self, home, imported, by_service) -> None:
        """The cycle runs with the new configuration, before the import ends."""
        save = home.storage._store.async_save

        async def save_during_cycle(data) -> None:
            if "nouvelle" in home.storage.rules:
                await home.cycle()
            await save(data)

        with patch.object(home.storage._store, "async_save", save_during_cycle):
            await self._import(home, imported, by_service)
        await home.cycle()
        assert home.coordinator.get_active_rules() == {"maison__nouvelle": [SALON]}
        assert home.sent() == []
        assert home.storage._data[HANDLED_RULES_KEY] == {SALON: "maison__nouvelle"}

    @pytest.mark.asyncio
    async def test_next_winner_is_sent_after_an_import(self, home, imported) -> None:
        imported["rules"]["maison__nouvelle"]["conditions"] = _when("input.soir")
        await self._import(home, imported)
        await home.cycle()
        await home.set("input.soir", "on")
        assert home.sent() == [f"light.turn_off {SALON}"]

    @pytest.mark.asyncio
    async def test_import_drops_waiting_commands(self, home, imported) -> None:
        await home.set(SALON, "unavailable")
        await home.api(api.ws_rule_execute, rule_id="maison__defaut")
        assert home.coordinator.executor.status(SALON)["status"] == "waiting"
        # Same rule id: the job would otherwise send the imported actions
        imported["rules"] = {"defaut": {**imported["rules"]["maison__nouvelle"], "id": "defaut"}}
        await self._import(home, imported)
        await home.set(SALON, "off")
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_kept_across_a_restart_before_the_first_cycle(self, home, imported) -> None:
        home.coordinator._startup_time += STARTUP_GRACE_PERIOD + 1
        await self._import(home, imported)
        await TestRestart._reload(home)
        assert home.coordinator.get_active_rules() == {"maison__nouvelle": [SALON]}
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_failed_import_keeps_waiting_commands(self, home, imported) -> None:
        await home.set(SALON, "unavailable")
        await home.api(api.ws_rule_execute, rule_id="maison__defaut")
        await home.api(api.ws_import_config, data={"rules": {}}, error="invalid_data")
        await home.set(SALON, "off")
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("test_mode", [True, False])
    async def test_leaving_the_former_test_mode(self, home, test_mode) -> None:
        """Nothing is sent by the update itself, a later change is."""
        await home.rule("Soir", conditions=_when("input.soir"), actions=OFF)
        await home.rule("Defaut", actions=ON)
        home.sent()
        home.storage._data["projects"]["maison"]["test_mode"] = test_mode
        with patch.object(home.coordinator, "_schedule_refresh"):
            home.hass.states.async_set("input.soir", "on")
        await TestRestart._reload(home)
        # A project out of test mode keeps the usual restart behaviour
        assert home.sent() == ([] if test_mode else [f"light.turn_off {SALON}"])
        assert "test_mode" not in home.storage._data["projects"]["maison"]
        # Recorded: the next restart is an ordinary one
        assert home.storage._data[HANDLED_RULES_KEY] == {SALON: "maison__soir"}
        await home.set("input.soir", "off")
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_first_rule_of_a_new_installation_is_sent(self, home) -> None:
        home.storage._data = {}
        home.storage._store.async_load = AsyncMock(return_value=None)
        await home.storage.async_load()
        home.coordinator.executor.restore()
        await home.api(api.ws_project_add, name="Maison")
        await home.rule("Defaut", actions=ON)
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_invalid_stored_actions_disable_the_rule(self, home) -> None:
        await home.rule("Defaut", actions=ON)
        raw = home.storage._data["rules"]["maison__defaut"]
        raw["actions"][0]["data"] = {"entity_id": CUISINE}
        home.storage._invalidate_cache()
        rule = home.storage.rules["maison__defaut"]
        assert rule.enabled is False and rule.actions == []
