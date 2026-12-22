"""Durations, followed entities, released conditions, closing and imports (0.1.12)."""
from __future__ import annotations

import asyncio
import copy
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er

from custom_components.project_rules import api
from custom_components.project_rules import engine as engine_mod
from custom_components.project_rules import ha_condition as hac
from custom_components.project_rules.commands import template_entities
from tests import test_target_notify
from tests.test_executor import CUISINE, ON, SALON, _action, home  # noqa: F401
from tests.test_target_notify import _confort

notified = test_target_notify.home


def _state(entity: str, minutes: int = 0) -> dict:
    return {"type": "state_is", "params": {"entity_id": entity, "state": "on",
                                           **({"for_minutes": minutes} if minutes else {})}}


def _template(text: str) -> dict:
    return {"condition": "template", "value_template": text}


@pytest.fixture
def clock():
    now = [10_000.0]
    with patch.object(engine_mod, "monotonic", side_effect=lambda: now[0]):
        yield now


async def _wait(home, clock, minutes: int) -> None:  # noqa: F811
    for _ in range(minutes):
        clock[0] += 60
        await home.cycle()


class TestDurations:
    @pytest.mark.asyncio
    async def test_edited_rule_goes_on(self, home, clock) -> None:  # noqa: F811
        def winner(target: str) -> str | None:
            return home.coordinator.get_live_targets()[target]["rule_id"]

        for entity in ("input.a", "input.b"):
            home.hass.states.async_set(entity, "on")
        timed = _state("input.b", 10)
        await home.rule("R", conditions=[_state("input.a"), timed], actions=ON)
        assert winner(SALON) is None
        await _wait(home, clock, 10)
        assert winner(SALON) == "maison__r"
        # Another target, then the condition before it deleted
        await home.api(api.ws_rule_update, rule_id="maison__r",
                       actions=[_action("light.turn_on", SALON, CUISINE)])
        await home.cycle()
        assert winner(CUISINE) == "maison__r"
        await home.api(api.ws_rule_update, rule_id="maison__r", conditions=[timed])
        await home.cycle()
        assert winner(SALON) == "maison__r"

    @pytest.mark.asyncio
    async def test_new_rule_with_the_id_of_a_deleted_one(self, home, clock) -> None:  # noqa: F811
        home.hass.states.async_set("input.b", "on")
        await home.rule("R", conditions=[_state("input.b", 10)], actions=ON)
        await _wait(home, clock, 10)
        await home.api(api.ws_rule_delete, rule_id="maison__r")
        await home.rule("R", conditions=[_state("input.b", 10)], actions=ON)
        assert home.coordinator.get_live_targets()[SALON]["rule_id"] is None

    @pytest.mark.asyncio
    async def test_moved_scenario_line(self, home, clock) -> None:  # noqa: F811
        await home.api(api.ws_scenario_add, project_id="maison", name="Nuit")
        night = next(s for s in home.storage.scenarios if "nuit" in s)
        day = next(s for s in home.storage.scenarios if s != night)
        home.hass.states.async_set("input.b", "on")
        lines = [{"scenario_id": day, "conditions": [_state("input.c")]},
                 {"scenario_id": night, "conditions": [_state("input.b", 10)]}]
        await home.api(api.ws_project_update, project_id="maison", scenario_mode="auto",
                       default_scenario_id=day, scenario_selection=lines)
        await _wait(home, clock, 10)
        assert home.storage.active_scenario_of("maison") == night
        await home.api(api.ws_project_update, project_id="maison", scenario_selection=lines[::-1])
        await home.cycle()
        assert home.storage.active_scenario_of("maison") == night


class TestFollowedEntities:
    @pytest.mark.asyncio
    async def test_domain_of_a_template(self, home) -> None:  # noqa: F811
        text = "{{ states.light | selectattr('state', 'eq', 'on') | list | count > 0 }}"
        await home.rule("R", conditions=[{"type": "ha_condition", "params": {"config": _template(text)}}],
                        actions=[_action("light.turn_on", SALON)])
        assert CUISINE in home.coordinator._tracked_entities
        # A light added since is followed from the next cycle on
        home.hass.states.async_set("light.neuve", "off")
        await home.cycle()
        assert "light.neuve" in home.coordinator._tracked_entities
        assert CUISINE in template_entities(home.hass, {"brightness_pct": "{{ states.light | count }}"})

    @pytest.mark.asyncio
    async def test_all_the_states_are_not_followed(self, hass) -> None:
        hass.states.async_set(SALON, "off")
        compiled = await hac.async_compile(hass, _template("{{ states | count > 0 }}"))
        assert compiled.valid and compiled.entities == set()

    def test_area_of_a_target(self, hass) -> None:
        area = ar.async_get(hass).async_create("Salon")
        registry = er.async_get(hass)
        entry = registry.async_get_or_create("light", "demo", "1", suggested_object_id="plafond")
        registry.async_update_entity(entry.entity_id, area_id=area.id)
        inner = {"condition": "light.is_on", "target": {"area_id": [area.id]}}
        targets = hac._find_targets({"condition": "or", "conditions": [inner]})
        assert targets == [inner["target"]]
        assert hac._target_entities(hass, targets) == {"light.plafond"}
        compiled = hac.CompiledCondition(checker=MagicMock(), targets=targets)
        assert hac.refresh_template_entities(hass, compiled) is True
        assert compiled.entities == {"light.plafond"}


class TestReleasedConditions:
    @pytest.fixture
    def checkers(self, monkeypatch):
        made: list[MagicMock] = []

        async def build(_hass, _config):
            made.append(MagicMock(return_value=True))
            return made[-1]

        monkeypatch.setattr(hac.ha_condition, "async_from_config", build)
        return made

    @pytest.mark.asyncio
    async def test_validation(self, home, checkers) -> None:  # noqa: F811
        result = await home.api(api.ws_condition_validate, config=_template("{{ true }}"))
        assert result["valid"] is True and result["matched"] is True
        checkers[0].async_unload.assert_called_once()

    @pytest.mark.asyncio
    async def test_deleted_rule_and_unload(self, home, checkers) -> None:  # noqa: F811
        def cond(n: int) -> list[dict]:
            return [{"type": "ha_condition", "params": {"config": _template(f"{{{{ {n} }}}}")}}]

        await home.rule("A", conditions=cond(1), actions=ON)
        await home.rule("B", conditions=cond(2), actions=[_action("light.turn_on", CUISINE)])
        first, second = checkers
        await home.api(api.ws_rule_delete, rule_id="maison__a")
        await home.cycle()
        first.async_unload.assert_called_once()
        second.async_unload.assert_not_called()
        await home.hass.config_entries.async_unload(home.entry.entry_id)
        second.async_unload.assert_called_once()


class TestClosing:
    @pytest.mark.asyncio
    async def test_reload_sends_what_was_waiting(self, notified) -> None:
        await _confort(notified)
        notified.manual(19)
        await notified.settle()
        assert notified.notes == []
        await notified.hass.config_entries.async_reload(notified.entry.entry_id)
        assert len(notified.messages()) == 1

    @pytest.mark.asyncio
    async def test_stop_sends_what_was_waiting(self, notified) -> None:
        await _confort(notified)
        notified.manual(19)
        await notified.settle()
        notified.hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
        await notified.hass.async_block_till_done()
        assert len(notified.messages()) == 1

    @pytest.mark.asyncio
    async def test_nothing_runs_while_the_last_messages_leave(self, notified) -> None:
        """Up to 8 s: the rules must be stopped before, not after."""
        await _confort(notified)
        notified.manual(19)
        await notified.settle()
        coordinator, seen = notified.coordinator, []

        async def slow(*_args) -> None:
            with patch.object(coordinator.engine, "evaluate", side_effect=AssertionError):
                await coordinator.async_refresh()
                seen.append(coordinator.last_update_success)
            seen.append(coordinator._tracked_entities)
            coordinator.notify_target("maison__confort", "resume", "climate.bureau", {"reason": "rule"})

        with patch.object(coordinator.notifier, "_async_send", slow):
            await notified.hass.config_entries.async_unload(notified.entry.entry_id)
        assert seen == [True, set()]
        assert coordinator.target_notices._groups == {} and coordinator.target_notices._unsub is None

    @pytest.mark.asyncio
    async def test_cycle_caught_by_the_unload(self, home, monkeypatch) -> None:  # noqa: F811
        """A cycle still compiling a condition leaves nothing behind it."""
        checker, go = MagicMock(return_value=True), asyncio.Event()

        async def build(_hass, _config):
            await go.wait()
            return checker

        coordinator = home.coordinator
        await home.rule("A", actions=ON)
        monkeypatch.setattr(hac.ha_condition, "async_from_config", build)
        home.storage._data["rules"]["maison__a"]["conditions"] = [
            {"type": "ha_condition", "params": {"config": _template("{{ states('light.x') }}")}}]
        home.storage._invalidate_cache()
        cycle = asyncio.create_task(coordinator._async_update_data())
        await asyncio.sleep(0)
        await home.hass.config_entries.async_unload(home.entry.entry_id)
        go.set()
        await cycle
        checker.async_unload.assert_called_once()
        assert coordinator._tracked_entities == set()


class TestImport:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("section", ["rules", "scenarios"])
    @pytest.mark.parametrize("name", [None, " "])
    async def test_entry_without_name_refused(self, home, section, name) -> None:  # noqa: F811
        await home.rule("A", actions=ON)
        data = copy.deepcopy((await home.api(api.ws_export_config, general=True))["data"])
        key, entry = next(iter(data[section].items()))
        entry.pop("name")
        if name is not None:
            entry["name"] = name
        for extra in ({"projects": ["maison"], "general": False}, {}):
            error = await home.api(api.ws_import_config, data=copy.deepcopy(data), error="invalid_data", **extra)
            assert "name" in error and (key in error or name is not None)
        assert list(home.storage.rules) == ["maison__a"]
