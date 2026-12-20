"""Tests for per-rule scenario membership (Rule.scenario_ids)."""
# ruff: noqa: F811 -- pytest fixtures are imported from sibling test modules
from __future__ import annotations

import pytest

from custom_components.project_rules.models import Rule, Scenario
from tests.helpers import _make_connection, _make_coordinator, _make_hass, _make_storage
from tests.test_engine import engine, mock_hass, mock_storage  # noqa: F401 -- pytest fixtures


def _raw_rule(rule_id: str, **extra) -> dict:
    return {"id": rule_id, "project_id": "p", "name": rule_id, "conditions": [], **extra}


class TestModel:
    def test_default_is_none(self) -> None:
        assert Rule(project_id="p", id="r", name="R").scenario_ids is None

    def test_roundtrip(self) -> None:
        rule = Rule(project_id="p", id="r", name="R", scenario_ids=["everyday", "summer"])
        assert Rule.from_dict(rule.to_dict()).scenario_ids == ["everyday", "summer"]

    def test_missing_or_invalid_field_means_all(self) -> None:
        assert Rule.from_dict(_raw_rule("r")).scenario_ids is None
        assert Rule.from_dict(_raw_rule("r", scenario_ids="everyday")).scenario_ids is None


class TestMigration:
    def test_existing_rules_get_every_scenario(self, storage) -> None:
        storage._data = {
            "rules": {"r1": _raw_rule("r1"), "r2": _raw_rule("r2", scenario_ids=["summer"])},
            "scenarios": {"everyday": {"id": "everyday", "project_id": "p"}, "summer": {"id": "summer", "project_id": "p"},
                          "other": {"id": "other", "project_id": "q"}},
        }
        storage._complete_rule_scenarios()
        assert storage._data["rules"]["r1"]["scenario_ids"] == ["everyday", "summer"]
        # An explicit selection is kept as is.
        assert storage._data["rules"]["r2"]["scenario_ids"] == ["summer"]

    @pytest.mark.asyncio
    async def test_import_without_scenario_list(self, storage) -> None:
        await storage.async_import_data({
            "rules": {"r1": _raw_rule("r1")},
            "scenarios": {"everyday": {"id": "everyday", "project_id": "p", "name": "E"}, "cinema": {"id": "cinema", "project_id": "p", "name": "C"}},
            "projects": {"p": {"id": "p", "name": "P"}},
        })
        assert storage.rules["p__r1"].scenario_ids == ["p__everyday", "p__cinema"]


class TestScenarioSync:
    @pytest.mark.asyncio
    async def test_new_scenario_added_to_every_rule(self, storage) -> None:
        storage._data = {
            "rules": {"r1": _raw_rule("r1", scenario_ids=["everyday"]), "r2": _raw_rule("r2", scenario_ids=[])},
            "scenarios": {"everyday": {"id": "everyday", "project_id": "p", "name": "E"}},
        }
        await storage.async_add_scenario(Scenario(project_id="p", id="party", name="Party"))
        assert storage.rules["r1"].scenario_ids == ["everyday", "party"]
        assert storage.rules["r2"].scenario_ids == ["party"]

    @pytest.mark.asyncio
    async def test_updating_scenario_does_not_reselect_it(self, storage) -> None:
        storage._data = {
            "rules": {"r1": _raw_rule("r1", scenario_ids=["everyday"])},
            "scenarios": {"everyday": {"id": "everyday", "project_id": "p", "name": "E"}, "party": {"id": "party", "project_id": "p", "name": "P"}},
        }
        await storage.async_add_scenario(Scenario(project_id="p", id="party", name="Party renamed"))
        assert storage.rules["r1"].scenario_ids == ["everyday"]

    @pytest.mark.asyncio
    async def test_removed_scenario_dropped_from_rules(self, storage) -> None:
        storage._data = {
            "rules": {"r1": _raw_rule("r1", scenario_ids=["everyday", "party"])},
            "scenarios": {"everyday": {"id": "everyday", "project_id": "p", "name": "E"}, "party": {"id": "party", "project_id": "p", "name": "P"}},
        }
        await storage.async_remove_scenario("party")
        assert storage.rules["r1"].scenario_ids == ["everyday"]


class TestEngineMembership:
    def test_rule_outside_scenario_is_inactive(self, engine, mock_storage) -> None:
        mock_storage.scenarios = {"cinema": Scenario(project_id="p", id="cinema", name="Cinema")}
        rule = Rule(project_id="p", id="r", name="R", scenario_ids=["everyday"])
        assert engine._rule_active_in_scenario(rule, "cinema") is False

    def test_member_rule_is_active(self, engine, mock_storage) -> None:
        mock_storage.scenarios = {"cinema": Scenario(project_id="p", id="cinema", name="Cinema")}
        rule = Rule(project_id="p", id="r", name="R", scenario_ids=["cinema"])
        assert engine._rule_active_in_scenario(rule, "cinema") is True

    def test_member_rule_switched_off_in_scenario(self, engine, mock_storage) -> None:
        mock_storage.scenarios = {"cinema": Scenario(project_id="p", id="cinema", name="Cinema", rules_disabled=["r"])}
        rule = Rule(project_id="p", id="r", name="R", scenario_ids=["cinema"])
        assert engine._rule_active_in_scenario(rule, "cinema") is False

    def test_none_means_every_scenario(self, engine, mock_storage) -> None:
        mock_storage.scenarios = {"cinema": Scenario(project_id="p", id="cinema", name="Cinema")}
        assert engine._rule_active_in_scenario(Rule(project_id="p", id="r", name="R"), "cinema") is True


class TestApi:
    def _storage(self):
        return _make_storage(scenarios={
            "everyday": Scenario(project_id="p", id="everyday", name="E"),
            "cinema": Scenario(project_id="p", id="cinema", name="C"),
        })

    @pytest.mark.asyncio
    async def test_add_defaults_to_all_scenarios(self) -> None:
        from custom_components.project_rules.api import ws_rule_add

        storage = self._storage()
        await ws_rule_add(_make_hass(), _make_connection(), {"id": 1, "project_id": "p", "name": "New"}, storage, _make_coordinator())
        assert storage.async_add_rule.call_args[0][0].scenario_ids == ["everyday", "cinema"]

    @pytest.mark.asyncio
    async def test_add_with_selection(self) -> None:
        from custom_components.project_rules.api import ws_rule_add

        storage = self._storage()
        msg = {"id": 1, "project_id": "p", "name": "New", "scenario_ids": ["cinema"]}
        await ws_rule_add(_make_hass(), _make_connection(), msg, storage, _make_coordinator())
        assert storage.async_add_rule.call_args[0][0].scenario_ids == ["cinema"]

    @pytest.mark.asyncio
    async def test_add_rejects_unknown_scenario(self) -> None:
        from custom_components.project_rules.api import ws_rule_add

        storage, conn = self._storage(), _make_connection()
        msg = {"id": 1, "project_id": "p", "name": "New", "scenario_ids": ["nope"]}
        await ws_rule_add(_make_hass(), conn, msg, storage, _make_coordinator())
        assert conn.send_error.call_args[0][1] == "not_found"
        storage.async_add_rule.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_update_changes_and_keeps_selection(self) -> None:
        from custom_components.project_rules.api import ws_rule_update

        storage = self._storage()
        storage.rules = {"r": Rule(project_id="p", id="r", name="R", scenario_ids=["everyday"])}
        coord = _make_coordinator()
        await ws_rule_update(_make_hass(), _make_connection(), {"id": 1, "rule_id": "r", "name": "R2"}, storage, coord)
        assert storage.async_add_rule.call_args[0][0].scenario_ids == ["everyday"]
        msg = {"id": 2, "rule_id": "r", "scenario_ids": ["cinema", "everyday"]}
        await ws_rule_update(_make_hass(), _make_connection(), msg, storage, coord)
        assert storage.async_add_rule.call_args[0][0].scenario_ids == ["cinema", "everyday"]

    @pytest.mark.asyncio
    async def test_update_rejects_unknown_scenario(self) -> None:
        from custom_components.project_rules.api import ws_rule_update

        storage, conn = self._storage(), _make_connection()
        storage.rules = {"r": Rule(project_id="p", id="r", name="R")}
        msg = {"id": 1, "rule_id": "r", "scenario_ids": ["nope"]}
        await ws_rule_update(_make_hass(), conn, msg, storage, _make_coordinator())
        assert conn.send_error.call_args[0][1] == "not_found"
        storage.async_add_rule.assert_not_awaited()
