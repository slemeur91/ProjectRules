"""Projects: own rules, scenarios and targets, never affecting each other."""
from __future__ import annotations

import asyncio
import copy
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.project_rules import api
from custom_components.project_rules.const import HANDLED_RULES_KEY
from custom_components.project_rules.engine import RuleEngine
from custom_components.project_rules.ids import convert_ids
from custom_components.project_rules.models import Condition, ConditionType, Project, Rule, Scenario
from custom_components.project_rules.services import _find_scenario
from custom_components.project_rules.storage import RulesStorage, TargetConflictError
from tests.helpers import _make_connection, _make_coordinator, _make_hass, act

ALWAYS = [Condition(type=ConditionType.DAY_OF_WEEK)]


@pytest.fixture
def two(storage: RulesStorage) -> RulesStorage:
    """Lighting (2 scenarios, 2 rules) and heating (1 scenario, 1 rule)."""
    storage._data = {
        "projects": {
            "light": Project("light", "Éclairage", active_scenario_id="day").to_dict(),
            "heat": Project("heat", "Chauffage", active_scenario_id="heat_away").to_dict(),
        },
        "scenarios": {
            "day": Scenario("day", "Jour", "light").to_dict(),
            "away": Scenario("away", "Absence", "light").to_dict(),
            "heat_away": Scenario("heat_away", "Absence", "heat").to_dict(),
        },
        "rules": {
            "l1": Rule("l1", "L1", "light", priority=20, actions=act("light.a")).to_dict(),
            "l2": Rule("l2", "L2", "light", priority=10, conditions=ALWAYS,
                       actions=act("light.b")).to_dict(),
            "h1": Rule("h1", "H1", "heat", priority=50, conditions=ALWAYS,
                       actions=act("climate.a")).to_dict(),
        },
    }
    return storage


async def _call(handler: Any, storage: RulesStorage, latched: dict | None = None, **msg: Any):
    """Run a WebSocket handler: (response or None, error code, error message)."""
    connection, coordinator = _make_connection(), _make_coordinator()
    coordinator.latched = latched or {}
    with (
        patch.object(api.i18n, "text", return_value="Par défaut"),
        patch.object(api, "async_service_problem", AsyncMock(return_value=None)),
    ):
        await handler(_make_hass(), connection, {"id": 1, **msg}, storage, coordinator)
    if connection.send_error.called:
        return None, *connection.send_error.call_args.args[1:]
    return connection.send_result.call_args.args[1], None, None


def _raw(*entity_ids: str) -> list[dict]:
    """Same as act(), as sent by the panel."""
    return [action.to_dict() for action in act(*entity_ids)]


class TestEngine:
    @pytest.fixture
    def engine(self, mock_hass, two) -> RuleEngine:
        return RuleEngine(mock_hass, two)

    def test_each_target_only_has_the_rules_of_its_project(self, engine) -> None:
        assert engine.evaluate("light.b").rule_id == "l2"
        assert engine.evaluate("climate.a").rule_id == "h1"

    def test_unused_entity_has_no_rule(self, engine) -> None:
        assert engine.evaluate("light.unknown") is None

    def test_rule_never_reaches_a_target_of_another_project(self, engine, two) -> None:
        rule = Rule("x", "X", "heat", actions=act("light.a"))
        assert engine.rule_applies_to(rule, "light.a") is False

    def test_safety_rule_ignores_scenarios_but_not_its_switch(self, engine, two) -> None:
        fire = Rule("fire", "Fire", "light", priority=99, actions=act("light.a"),
                    scenario_ids=["away"], safety=True)
        two._data["rules"]["fire"] = fire.to_dict()
        two._data["scenarios"]["day"]["rules_disabled"] = ["fire"]
        two._invalidate_cache()
        assert engine.evaluate("light.a").rule_id == "fire"
        two._data["rules"]["fire"]["enabled"] = False
        two._invalidate_cache()
        assert engine.evaluate("light.a").rule_id == "l1"

    def test_sun_offsets_of_another_project_are_ignored(self, engine, two) -> None:
        condition = Condition(type=ConditionType.TIME_AFTER_SUNSET, params={"offset": 60})
        two._data["rules"]["h1"]["conditions"] = [condition.to_dict()]
        offsets = engine._configured_offsets
        assert offsets(ConditionType.TIME_AFTER_SUNSET, "light") == []
        assert offsets(ConditionType.TIME_AFTER_SUNSET, "heat") == [60]


class TestProjectApi:
    @pytest.mark.asyncio
    async def test_first_project_has_one_active_scenario(self, storage) -> None:
        await storage.async_load()
        assert storage.projects == {} and storage.scenarios == {}
        res, _, _ = await _call(api.ws_project_add, storage, name="Éclairage", icon="mdi:lightbulb")
        assert res["new_project_id"] == "eclairage"
        project = res["projects"]["eclairage"]
        (scenario,) = res["scenarios"].values()
        assert (project["icon"], project["enabled"]) == ("mdi:lightbulb", True)
        assert scenario["name"] == "Par défaut"
        assert project["active_scenario_id"] == scenario["id"]
        assert res["rules"] == {} and res["targets"] == {}

    @pytest.mark.asyncio
    async def test_name_is_unique_ignoring_case(self, two) -> None:
        assert (await _call(api.ws_project_add, two, name="ÉCLAIRAGE"))[1] == "name_taken"
        res = await _call(api.ws_project_update, two, project_id="heat", name="éclairage")
        assert res[1] == "name_taken"
        # Changing the case of its own name is fine
        res = await _call(api.ws_project_update, two, project_id="light", name="éclairage")
        assert res[1] is None

    @pytest.mark.asyncio
    async def test_rename_keeps_id_and_content(self, two) -> None:
        before = copy.deepcopy(two._data)
        await _call(api.ws_project_update, two, project_id="light", name="Lumières")
        before["projects"]["light"]["name"] = "Lumières"
        assert two._data == before

    @pytest.mark.asyncio
    async def test_delete_removes_content_and_frees_targets(self, two) -> None:
        res, _, _ = await _call(api.ws_project_delete, two, project_id="light")
        assert list(res["projects"]) == ["heat"]
        assert list(res["rules"]) == ["h1"] and list(res["scenarios"]) == ["heat_away"]
        assert res["targets"] == {"climate.a": "heat"}
        res = await _call(api.ws_rule_update, two, rule_id="h1", actions=_raw("light.a"))
        assert res[1] is None

    @pytest.mark.asyncio
    async def test_delete_refused_while_a_target_is_held(self, two) -> None:
        before = copy.deepcopy(two._data)
        res = await _call(api.ws_project_delete, two, {"light.b": "fire"}, project_id="light")
        assert res[1:] == ("target_held", "light.b")
        assert two._data == before
        # A target held in another project does not matter
        res = await _call(api.ws_project_delete, two, {"climate.a": "x"}, project_id="light")
        assert res[1] is None

    @pytest.mark.asyncio
    async def test_last_project_can_be_deleted(self, two) -> None:
        for project_id in ("light", "heat"):
            await _call(api.ws_project_delete, two, project_id=project_id)
        assert {k: two._data[k] for k in ("projects", "rules", "scenarios")} == {
            "projects": {}, "rules": {}, "scenarios": {},
        }
        assert two.targets == {}


class TestRuleApi:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("target", ["light.a", "Light.A"])
    async def test_target_of_another_project_is_refused(self, two, target) -> None:
        action = {"service": "light.turn_on", "entity_ids": [target]}
        taken = ("target_taken", "light.a (Éclairage)")
        for msg in ({"actions": [action]}, {"no_action": True, "hold_ids": [target]}):
            assert (await _call(api.ws_rule_add, two, project_id="heat", name="N", **msg))[1:] == taken
            assert (await _call(api.ws_rule_update, two, rule_id="h1", **msg))[1:] == taken
        assert two.rules["h1"].target_ids == ["climate.a"] and len(two.rules) == 3

    @pytest.mark.asyncio
    async def test_disabled_rule_keeps_its_target(self, two) -> None:
        await _call(api.ws_rule_update, two, rule_id="l1", enabled=False)
        res = await _call(api.ws_rule_update, two, rule_id="h1", actions=_raw("light.a"))
        assert res[1] == "target_taken"

    @pytest.mark.asyncio
    async def test_refused_update_changes_nothing_even_the_name(self, two) -> None:
        before = copy.deepcopy(two._data)
        res = await _call(
            api.ws_rule_update, two, rule_id="h1", name="New", actions=_raw("light.a")
        )
        assert res[1] == "target_taken"
        assert two._data == before

    @pytest.mark.asyncio
    async def test_switching_to_do_nothing_checks_its_entities(self, two) -> None:
        """They were not targets until then: another project may use them now."""
        await _call(api.ws_rule_update, two, rule_id="h1", hold_ids=["light.a"])
        assert two.targets["light.a"] == "light"
        res = await _call(api.ws_rule_update, two, rule_id="h1", no_action=True)
        assert res[1] == "target_taken"

    @pytest.mark.asyncio
    async def test_target_is_free_once_no_rule_uses_it(self, two) -> None:
        await _call(api.ws_rule_update, two, rule_id="l1", actions=[])
        res, _, _ = await _call(api.ws_rule_update, two, rule_id="h1", actions=_raw("light.a"))
        assert res["targets"] == {"light.b": "light", "light.a": "heat"}

    @pytest.mark.asyncio
    async def test_simultaneous_saves_never_share_a_target_or_an_id(self, two) -> None:
        async def slow(_hass, _service) -> None:
            await asyncio.sleep(0.01)

        async def add(project_id: str) -> str | None:
            connection = _make_connection()
            msg = {"id": 1, "project_id": project_id, "name": "Same", "actions": _raw("light.new")}
            await api.ws_rule_add(_make_hass(), connection, msg, two, _make_coordinator())
            return connection.send_error.call_args.args[1] if connection.send_error.called else None

        with patch.object(api, "async_service_problem", slow):
            assert sorted(map(str, await asyncio.gather(add("light"), add("heat")))) == [
                "None", "target_taken",
            ]
            assert await asyncio.gather(add("light"), add("light")) == [None, None]
        assert {"light__same", "light__same_2"} <= set(two.rules)
        assert two.targets["light.new"] == "light"

    @pytest.mark.asyncio
    async def test_scenarios_of_another_project_are_refused(self, two) -> None:
        add = {"project_id": "heat", "name": "New"}
        assert (await _call(api.ws_rule_add, two, **add, scenario_ids=["day"]))[1] == "not_found"
        res, _, _ = await _call(api.ws_rule_add, two, **add)
        assert res["rules"]["heat__new"]["scenario_ids"] == ["heat_away"]
        assert two.rule_order("heat") == ["h1", "heat__new"]

    @pytest.mark.asyncio
    async def test_order_is_per_project(self, two) -> None:
        res, _, _ = await _call(api.ws_rule_reorder, two, rule_ids=["l2", "l1"])
        assert two.rule_order("light") == ["l2", "l1"]
        assert res["rules"]["h1"]["priority"] == 50
        assert (await _call(api.ws_rule_reorder, two, rule_ids=["l1", "h1"]))[1] == "several_projects"
        await two.async_duplicate_rule("l1", "l1_copy", "L1 - copy")
        assert two.rules["h1"].priority == 50


class TestScenarioApi:
    @pytest.mark.asyncio
    async def test_activating_one_leaves_the_other_projects(self, two) -> None:
        res, _, _ = await _call(api.ws_scenario_update, two, scenario_id="away", activate=True)
        active = {pid: p["active_scenario_id"] for pid, p in res["projects"].items()}
        assert active == {"light": "away", "heat": "heat_away"}

    @pytest.mark.asyncio
    async def test_active_scenario_cannot_be_deleted(self, two) -> None:
        for scenario_id in ("day", "heat_away"):
            res = await _call(api.ws_scenario_delete, two, scenario_id=scenario_id)
            assert res[1] == "scenario_active"
        assert (await _call(api.ws_scenario_delete, two, scenario_id="away"))[1] is None

    @pytest.mark.asyncio
    async def test_name_is_unique_in_its_project_only(self, two) -> None:
        res = await _call(api.ws_scenario_add, two, project_id="light", name="absence")
        assert res[1] == "name_taken"
        res, _, _ = await _call(api.ws_scenario_add, two, project_id="heat", name="Jour")
        assert res["scenarios"]["heat__jour"]["project_id"] == "heat"

    @pytest.mark.asyncio
    async def test_new_scenario_only_joins_the_rules_of_its_project(self, two) -> None:
        two._complete_rule_scenarios()
        await two.async_add_scenario(Scenario("eco", "Éco", "heat"))
        assert two._data["rules"]["h1"]["scenario_ids"] == ["heat_away", "eco"]
        assert two._data["rules"]["l1"]["scenario_ids"] == ["day", "away"]

    @pytest.mark.asyncio
    async def test_safety_rule_survives_its_last_scenario(self, two) -> None:
        for rule_id, safety in (("l1", True), ("l2", False)):
            two._data["rules"][rule_id].update(scenario_ids=["away"], safety=safety)
        await two.async_remove_scenario("away")
        assert two.rules["l1"].enabled is True and two.rules["l2"].enabled is False


class TestSetScenarioService:
    def test_found_by_id_or_name(self, two) -> None:
        assert _find_scenario(two, "away", None) == "away"
        assert _find_scenario(two, "jour", None) == "day"
        assert _find_scenario(two, "Absence", "chauffage") == "heat_away"
        assert _find_scenario(two, "Absence", "light") == "away"

    @pytest.mark.parametrize(("scenario", "project", "key"), [
        ("Absence", None, "scenario_ambiguous"),
        ("Jour", "heat", "scenario_not_found"),
        ("Jour", "Jardin", "project_not_found"),
    ])
    def test_refused(self, two, scenario, project, key) -> None:
        with pytest.raises(ServiceValidationError) as err:
            _find_scenario(two, scenario, project)
        assert err.value.translation_key == key


class TestImport:
    @pytest.mark.asyncio
    async def test_round_trip(self, two) -> None:
        convert_ids(two._data)
        two._complete_rule_scenarios()
        two._invalidate_cache()
        exported = two.get_export_data()
        assert "targets" not in exported and "target_ids" not in exported["projects"]["light"]
        two._data = {}
        two._invalidate_cache()
        await two.async_import_data(copy.deepcopy(exported))
        assert two.get_export_data() == exported
        assert two.targets == {"light.a": "light", "light.b": "light", "climate.a": "heat"}

    @staticmethod
    async def _refused(storage, data, error=ValueError) -> str:
        before = copy.deepcopy(storage._data)
        with pytest.raises(error) as err:
            await storage.async_import_data(data)
        assert storage._data == before
        return str(err.value)

    @pytest.mark.asyncio
    async def test_target_claimed_twice_refuses_everything(self, two) -> None:
        data = two.get_export_data()
        data["rules"]["h1"]["actions"] = [
            {"service": "light.turn_on", "entity_ids": ["LIGHT.A"]},
        ]
        message = await self._refused(two, data, TargetConflictError)
        assert message == "light.a: Éclairage / Chauffage"

    @pytest.mark.asyncio
    async def test_do_nothing_rules_count_too(self, two) -> None:
        data = two.get_export_data()
        data["rules"]["h1"].update(no_action=True, hold_ids=["light.a"])
        await self._refused(two, data, TargetConflictError)

    @pytest.mark.asyncio
    async def test_conflict_reported_by_the_api(self, two) -> None:
        data = two.get_export_data()
        data["rules"]["h1"]["actions"] = _raw("light.a")
        res = await _call(api.ws_import_config, two, data=data)
        assert res[1:] == ("target_conflict", "light.a: Éclairage / Chauffage")

    @pytest.mark.asyncio
    async def test_inconsistent_files_are_refused(self, two) -> None:
        def change(**sections: Any) -> dict:
            data = copy.deepcopy(two.get_export_data())
            for section, update in sections.items():
                for key, value in update.items():
                    data[section][key].update(value)
            return data

        no_projects = two.get_export_data()
        del no_projects["projects"]
        for data in (
            no_projects,
            change(projects={"heat": {"name": "éclairage"}}),
            change(projects={"heat": {"id": "light"}}),
            change(projects={"heat": {"name": " "}}),
            change(projects={"heat": {"target_ids": "climate.a"}}),
            change(rules={"h1": {"actions": [{"service": "light.turn_on"}]}}),
            change(rules={"h1": {"actions": {"light": []}}}),
            change(rules={"h1": {"hold_ids": ["salon"]}}),
            change(rules={"h1": {"project_id": "gone"}}),
            change(scenarios={"heat_away": {"project_id": "light", "name": "Autre"}}),
            change(scenarios={"away": {"name": "jour"}}),
        ):
            await self._refused(two, data)


class TestOlderData:
    """Targets declared by the projects, commands per type of target."""

    @staticmethod
    def _older(two: RulesStorage) -> dict:
        """The same rules in the previous format (without "targets")."""
        data = copy.deepcopy(two._data)
        on, off = {"service": "light.turn_on", "data": {"brightness_pct": 5}}, {"service": "light.turn_off"}
        for rule in data["rules"].values():
            del rule["actions"], rule["hold_ids"]
        data["rules"]["l1"].update(
            target_ids=["light.a", "switch.a"], commands={"light": [on, off], "climate": [off]}
        )
        data["rules"]["l2"].update(target_ids=[], commands={"light": [on]})
        data["rules"]["h1"].update(target_ids=["climate.a"], no_action=True, commands={})
        # No condition and no target: never applied to anything
        data["rules"]["l3"] = {**data["rules"]["l2"], "id": "l3", "name": "L3", "conditions": []}
        return data

    @staticmethod
    def _check(storage: RulesStorage) -> None:
        rules = storage.rules
        assert [a.to_dict() for a in rules["light__l1"].actions] == [
            {"service": "light.turn_on", "entity_ids": ["light.a"], "data": {"brightness_pct": 5}},
            {"service": "light.turn_off", "entity_ids": ["light.a"], "data": {}},
        ]
        assert rules["light__l2"].target_ids == ["light.a", "light.b"]
        assert rules["light__l3"].target_ids == []
        assert rules["heat__h1"].target_ids == rules["heat__h1"].hold_ids == ["climate.a"]
        assert all(rule.enabled for rule in rules.values())

    @pytest.mark.asyncio
    async def test_store_is_converted_once(self, two, mock_store, caplog) -> None:
        mock_store.async_load.return_value = {**self._older(two), "targets": {
            "light.a": "light", "light.b": "light", "switch.a": "light", "salon": "light",
            "climate.a": "heat",
        }, HANDLED_RULES_KEY: {"light.a": "l2"}}
        await two.async_load()
        self._check(two)
        assert "Rule 'L1' had no command for switch.a" in caplog.text
        mock_store.async_delay_save.assert_called()

        # The first winners send nothing, only once
        assert HANDLED_RULES_KEY not in two._data
        two._data[HANDLED_RULES_KEY] = {"light.a": "light__l1"}
        mock_store.async_load.return_value = copy.deepcopy(two._data)
        await two.async_load()
        assert two._data[HANDLED_RULES_KEY] == {"light.a": "light__l1"}
        assert two.rules["light__l2"].target_ids == ["light.a", "light.b"]

    @pytest.mark.asyncio
    async def test_older_export_is_converted(self, two) -> None:
        data = self._older(two)
        data["projects"]["light"]["target_ids"] = ["light.a", "light.b", "switch.a"]
        data["projects"]["heat"]["target_ids"] = ["climate.a"]
        await two.async_import_data(data)
        self._check(two)
        assert "target_ids" not in two._data["projects"]["light"]
