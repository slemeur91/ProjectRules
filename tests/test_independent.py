"""Rules independent of the scenario."""
from __future__ import annotations

import copy
import itertools

import pytest

from custom_components.project_rules.api import ws_rule_add, ws_rule_reorder, ws_rule_update
from custom_components.project_rules.engine import RuleEngine
from custom_components.project_rules.independent import mark_independent_rules
from custom_components.project_rules.models import Rule, Scenario
from tests.helpers import _make_connection, _make_coordinator, _make_hass

ALL = ["p__home", "p__work"]


def _rule(rule_id: str, priority: int, scenarios: list[str], **extra) -> dict:
    return {
        "id": f"p__{rule_id}", "name": rule_id, "project_id": "p", "priority": priority,
        "conditions": [], "scenario_ids": scenarios,
        "actions": [{"service": "switch.turn_on", "entity_ids": ["switch.a"], "data": {}}],
        **extra,
    }


def _config(*rules: dict, scenarios: tuple[str, ...] = ("home", "work")) -> dict:
    return copy.deepcopy({
        "projects": {"p": {"id": "p", "name": "P", "active_scenario_id": "p__home"}},
        "scenarios": {
            f"p__{s}": {"id": f"p__{s}", "name": s, "project_id": "p", "rules_disabled": []}
            for s in scenarios
        },
        "rules": {r["id"]: r for r in rules},
    })


def _marked(data: dict) -> list[str]:
    return [rid.removeprefix("p__") for rid, r in data["rules"].items() if r["independent"]]


class TestConversion:
    def test_rules_at_the_top_of_every_scenario(self) -> None:
        data = _config(
            _rule("low", 10, ALL), _rule("work", 20, ["p__work"]),
            _rule("boiler", 30, ALL), _rule("frost", 40, ALL),
        )
        assert mark_independent_rules(data)
        # "low" is below a rule of one scenario: moving it up would make it win
        assert _marked(data) == ["boiler", "frost"]
        assert data["rules"]["p__low"]["independent"] is False
        # Chosen once, also after the rules were moved
        data["rules"]["p__low"]["priority"] = 100
        assert not mark_independent_rules(data)
        assert _marked(data) == ["boiler", "frost"]

    def test_switched_off_in_a_scenario(self) -> None:
        data = _config(_rule("frost", 40, ALL))
        data["scenarios"]["p__work"]["rules_disabled"] = ["p__frost"]
        mark_independent_rules(data)
        assert _marked(data) == []

    def test_single_scenario(self) -> None:
        data = _config(_rule("frost", 40, ["p__home"]), scenarios=("home",))
        mark_independent_rules(data)
        assert _marked(data) == []

    def test_safety_rule_and_missing_list(self) -> None:
        data = _config(_rule("safe", 40, ["p__home"], safety=True), _rule("old", 30, ALL))
        del data["rules"]["p__old"]["scenario_ids"]
        mark_independent_rules(data)
        assert _marked(data) == ["safe", "old"]

    def test_values_written_as_text(self) -> None:
        data = _config(_rule("hold", 40, ["p__home"], safety=True, no_action="true"))
        mark_independent_rules(data)
        assert _marked(data) == []

    def test_invalid_data_is_left_alone(self) -> None:
        assert not mark_independent_rules({"rules": [], "scenarios": {}})
        data = _config(_rule("odd", "x", "home"))  # type: ignore[arg-type]
        data["rules"]["p__none"] = None
        data["scenarios"]["p__work"]["rules_disabled"] = None
        mark_independent_rules(data)
        assert data["rules"]["p__odd"]["independent"] is True

    @pytest.mark.asyncio
    async def test_same_winner_before_and_after(self, storage) -> None:
        """Whatever the order and scenarios of the rules, nothing changes."""
        choices = [["p__home"], ["p__work"], ALL]
        for members in itertools.product(choices, repeat=4):
            for prios in ((40, 30, 20, 10), (10, 10, 10, 10), (20, 10, 20, 10)):
                data = _config(*(
                    _rule(f"r{i}", prio, ids)
                    for i, (prio, ids) in enumerate(zip(prios, members, strict=True))
                ))
                for scenario in ALL:
                    expected = min(
                        (r for r in data["rules"].values() if scenario in r["scenario_ids"]),
                        key=lambda r: (-r["priority"], r["id"]), default=None,
                    )
                    converted = copy.deepcopy(data)
                    converted["projects"]["p"]["active_scenario_id"] = scenario
                    storage._data = converted
                    mark_independent_rules(storage._data)
                    storage._invalidate_cache()
                    winner = RuleEngine(_make_hass(), storage).evaluate("switch.a")
                    assert (winner and winner.rule_id) == (expected and expected["id"])

    @pytest.mark.asyncio
    async def test_import(self, storage) -> None:
        data = _config(_rule("work", 20, ["p__work"]), _rule("frost", 40, ALL))
        await storage.async_import_data(data)
        assert storage.rules["p__frost"].independent
        assert not storage.rules["p__work"].independent
        # A newer file keeps its choice
        exported = storage.get_export_data()
        exported["rules"]["p__frost"]["independent"] = False
        await storage.async_import_data(exported)
        assert not storage.rules["p__frost"].independent

    @pytest.mark.asyncio
    async def test_load(self, storage) -> None:
        storage._store.async_load.return_value = _config(
            _rule("work", 20, ["p__work"]), _rule("frost", 40, ALL)
        )
        await storage.async_load()
        assert storage.rules["p__frost"].independent
        assert storage._data["rules"]["p__work"]["independent"] is False


class TestOrder:
    def _fill(self, storage) -> None:
        storage._data = _config(
            _rule("frost", 40, ALL, independent=True), _rule("boiler", 30, ALL, independent=True),
            _rule("day", 20, ["p__home"]), _rule("night", 10, ["p__home"]),
        )

    def _order(self, storage) -> list[str]:
        return [rid.removeprefix("p__") for rid in storage.rule_order("p")]

    def test_always_before_the_others(self, storage) -> None:
        self._fill(storage)
        storage._data["rules"]["p__day"]["priority"] = 500
        assert self._order(storage) == ["frost", "boiler", "day", "night"]
        engine = RuleEngine(_make_hass(), storage)
        assert engine.evaluate("switch.a").rule_id == "p__frost"

    def test_applies_whatever_the_scenario(self, storage) -> None:
        self._fill(storage)
        rule = Rule(id="r", name="r", project_id="p", scenario_ids=[], independent=True)
        engine = RuleEngine(_make_hass(), storage)
        assert all(engine._rule_active_in_scenario(rule, s) for s in (*ALL, None))

    @pytest.mark.asyncio
    async def test_reorder_keeps_both_lists(self, storage) -> None:
        self._fill(storage)
        ids = ["p__night", "p__boiler", "p__day", "p__frost"]
        await ws_rule_reorder(
            _make_hass(), _make_connection(), {"id": 1, "rule_ids": ids}, storage, _make_coordinator()
        )
        assert self._order(storage) == ["boiler", "frost", "night", "day"]

    @pytest.mark.asyncio
    async def test_add_and_change(self, storage) -> None:
        self._fill(storage)
        hass, conn, coord = _make_hass(), _make_connection(), _make_coordinator()
        msg = {"id": 1, "project_id": "p", "name": "Window", "independent": True}
        await ws_rule_add(hass, conn, msg, storage, coord)
        assert self._order(storage) == ["frost", "boiler", "window", "day", "night"]
        # Switched off in a scenario: no longer possible once independent
        storage._data["scenarios"]["p__home"]["rules_disabled"] = ["p__night"]
        msg = {"id": 2, "rule_id": "p__night", "independent": True}
        await ws_rule_update(hass, conn, msg, storage, coord)
        assert self._order(storage) == ["frost", "boiler", "window", "night", "day"]
        assert storage.scenarios["p__home"].rules_disabled == []
        # Back among the others: at their top, with its scenarios
        msg = {"id": 3, "rule_id": "p__frost", "independent": False}
        await ws_rule_update(hass, conn, msg, storage, coord)
        assert self._order(storage) == ["boiler", "window", "night", "frost", "day"]
        assert storage.rules["p__frost"].scenario_ids == ALL
        # Any other change leaves the choice alone
        await ws_rule_update(hass, conn, {"id": 4, "rule_id": "p__boiler", "enabled": False}, storage, coord)
        assert storage.rules["p__boiler"].independent
        conn.send_error.assert_not_called()

    @pytest.mark.asyncio
    async def test_scenario_removed(self, storage) -> None:
        self._fill(storage)
        storage._data["rules"]["p__frost"]["scenario_ids"] = ["p__work"]
        await storage.async_remove_scenario("p__work")
        assert storage.rules["p__frost"].enabled
        await storage.async_add_scenario(Scenario(id="p__new", name="new", project_id="p"))
        assert storage.rules["p__frost"].independent
