"""Duplicating a rule."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from custom_components.project_rules.api import _copy_name, ws_rule_duplicate
from custom_components.project_rules.models import Rule
from tests.helpers import _make_connection, _make_coordinator, _make_hass, _make_storage


def _raw(rule_id: str, priority: int, **extra) -> dict:
    return {
        "id": rule_id, "project_id": "p", "name": rule_id.upper(), "priority": priority, "enabled": True,
        "conditions": [{"type": "state_is", "params": {"entity_id": "a", "state": "on"}, "group": 0}],
        "actions": [{"service": "light.turn_on", "entity_ids": ["light.a"]}], "scenario_ids": ["everyday"], "safety": True, **extra,
    }


def _setup(storage) -> None:
    storage._data = {
        "rules": {"a": _raw("a", 30), "b": _raw("b", 20), "c": _raw("c", 10)},
        "scenarios": {
            "everyday": {"id": "everyday", "project_id": "p", "name": "E", "rules_disabled": ["b"]},
            "night": {"id": "night", "project_id": "p", "name": "N", "rules_disabled": []},
        },
    }


class TestStorage:
    @pytest.mark.asyncio
    async def test_copy_is_right_below_and_active(self, storage) -> None:
        _setup(storage)
        assert await storage.async_duplicate_rule("b", "b_copy", "B - copie")
        assert storage.rule_order("p") == ["a", "b", "b_copy", "c"]
        copy = storage.rules["b_copy"]
        assert copy.enabled is True
        assert copy.name == "B - copie"
        assert copy.target_ids == ["light.a"] and copy.safety is True
        assert copy.scenario_ids == ["everyday"]
        assert len(copy.conditions) == 1
        # Original untouched
        assert storage.rules["b"].enabled is True and storage.rules["b"].name == "B"

    @pytest.mark.asyncio
    async def test_copy_of_last_rule(self, storage) -> None:
        _setup(storage)
        await storage.async_duplicate_rule("c", "c2", "C2")
        assert storage.rule_order("p") == ["a", "b", "c", "c2"]

    @pytest.mark.asyncio
    async def test_scenario_switch_off_follows(self, storage) -> None:
        _setup(storage)
        await storage.async_duplicate_rule("b", "b_copy", "B - copie")
        assert storage.scenarios["everyday"].rules_disabled == ["b", "b_copy"]
        assert storage.scenarios["night"].rules_disabled == []

    @pytest.mark.asyncio
    async def test_conditions_are_independent(self, storage) -> None:
        _setup(storage)
        await storage.async_duplicate_rule("a", "a_copy", "A - copie")
        storage._data["rules"]["a_copy"]["conditions"][0]["params"]["state"] = "off"
        assert storage._data["rules"]["a"]["conditions"][0]["params"]["state"] == "on"

    @pytest.mark.asyncio
    async def test_refuses_unknown_or_taken(self, storage) -> None:
        _setup(storage)
        assert not await storage.async_duplicate_rule("zz", "x", "X")
        assert not await storage.async_duplicate_rule("a", "b", "B")


class TestApi:
    def test_copy_name_uniqueness(self) -> None:
        rules = {"a": Rule(project_id="p", id="a", name="R - copie"), "b": Rule(project_id="p", id="b", name="R - copie 2")}
        assert _copy_name("R - copie", rules) == "R - copie 3"
        assert _copy_name("Other", rules) == "Other"

    @pytest.mark.asyncio
    async def test_duplicate_returns_new_id(self) -> None:
        storage = _make_storage(rules={"r": Rule(project_id="p", id="r", name="Fermer la Nuit")})
        storage.async_duplicate_rule = AsyncMock(return_value=True)
        conn = _make_connection()
        msg = {"id": 1, "rule_id": "r", "name": "Fermer la Nuit - copie"}
        await ws_rule_duplicate(_make_hass(), conn, msg, storage, _make_coordinator())
        storage.async_duplicate_rule.assert_awaited_once_with(
            "r", "p__fermer_la_nuit_copie", "Fermer la Nuit - copie"
        )
        assert conn.send_result.call_args[0][1]["new_rule_id"] == "p__fermer_la_nuit_copie"

    @pytest.mark.asyncio
    async def test_default_name_and_unknown_rule(self) -> None:
        storage = _make_storage(rules={"r": Rule(project_id="p", id="r", name="R")})
        storage.async_duplicate_rule = AsyncMock(return_value=True)
        await ws_rule_duplicate(_make_hass(), _make_connection(), {"id": 1, "rule_id": "r"}, storage, _make_coordinator())
        assert storage.async_duplicate_rule.call_args[0][2] == "R - copy"
        conn = _make_connection()
        await ws_rule_duplicate(_make_hass(), conn, {"id": 2, "rule_id": "nope"}, storage, _make_coordinator())
        assert conn.send_error.call_args[0][1] == "not_found"
