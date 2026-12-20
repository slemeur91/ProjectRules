"""Tests for the coordinator: winning rules, automation off, safety latches."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.project_rules.const import SAFETY_LATCH_KEY, STARTUP_GRACE_PERIOD
from custom_components.project_rules.coordinator import RulesCoordinator
from custom_components.project_rules.models import Condition, ConditionType, Project, Rule, Scenario
from tests.helpers import act

TARGET = "light.salon"


def _rule(rule_id: str, entity: str | None = None, **extra) -> Rule:
    conditions = [
        Condition(type=ConditionType.STATE_IS, params={"entity_id": entity, "state": "on"})
    ] if entity else []
    return Rule(project_id="p", id=rule_id, name=rule_id.upper(), conditions=conditions, actions=act(TARGET),
                hold_ids=[TARGET], **extra)


@pytest.fixture
def states():
    """Entity states by id."""
    return {}


@pytest.fixture
def coordinator(mock_hass, storage, states):
    """Coordinator past its startup grace period, with a real engine and storage."""
    mock_hass.states.get.side_effect = lambda eid: (
        MagicMock(state=states[eid]) if eid in states else None
    )
    storage._data = {
        "projects": {"p": Project(id="p", name="P", active_scenario_id="day").to_dict()},
        "scenarios": {
            "day": Scenario(id="day", name="Day", project_id="p").to_dict(),
            "night": Scenario(id="night", name="Night", project_id="p").to_dict(),
        },
        "rules": {},
    }
    with patch("custom_components.project_rules.coordinator.DataUpdateCoordinator.__init__"):
        coord = RulesCoordinator(mock_hass, storage)
    coord.hass = mock_hass
    coord.data = None
    coord.config_entry = None
    coord.async_request_refresh = AsyncMock()
    coord._startup_time -= STARTUP_GRACE_PERIOD + 1
    return coord


async def _cycle(coord: RulesCoordinator) -> dict:
    coord.data = await coord._async_update_data()
    return coord.data["targets"].get(TARGET, {})


async def _add(coord: RulesCoordinator, *rules: Rule) -> None:
    for rule in rules:
        await coord.storage.async_add_rule(rule)


@pytest.mark.asyncio
async def test_highest_priority_wins(coordinator, states) -> None:
    await _add(coordinator, _rule("low", priority=10), _rule("high", "switch.a", priority=20))
    assert (await _cycle(coordinator))["rule_id"] == "low"
    states["switch.a"] = "on"
    assert (await _cycle(coordinator))["rule_id"] == "high"
    assert coordinator.get_active_rules() == {"high": [TARGET]}


@pytest.mark.asyncio
async def test_no_action_rule_masks_lower_rules(coordinator) -> None:
    await _add(coordinator, _rule("low", priority=10), _rule("hold", priority=20, no_action=True))
    live = await _cycle(coordinator)
    assert live["rule_id"] == "hold" and live["no_action"] is True


@pytest.mark.asyncio
async def test_automation_off_keeps_safety_rules_only(coordinator, states) -> None:
    await _add(coordinator, _rule("normal", priority=20), _rule("fire", "switch.fire", safety=True))
    coordinator.storage.enabled = False
    assert (await _cycle(coordinator))["rule_id"] is None
    states["switch.fire"] = "on"
    live = await _cycle(coordinator)
    assert live["rule_id"] == "fire" and live["safety"] is True


@pytest.mark.asyncio
async def test_latch_holds_until_rearmed(coordinator, states) -> None:
    await _add(
        coordinator, _rule("normal", priority=10),
        _rule("fire", "switch.fire", priority=20, safety=True, manual_rearm=True),
    )
    states["switch.fire"] = "on"
    assert (await _cycle(coordinator))["rearm_blocked"] is True
    assert coordinator.rearm() == {"rearmed": [], "refused": [TARGET]}

    states["switch.fire"] = "off"
    live = await _cycle(coordinator)
    assert live["rule_id"] == "fire" and live["rearm_blocked"] is False
    assert coordinator.storage._data[SAFETY_LATCH_KEY] == {TARGET: "fire"}

    assert coordinator.rearm() == {"rearmed": [TARGET], "refused": []}
    # Up to date at once, before the next update
    assert coordinator.get_live_targets()[TARGET]["safety_latched"] is None
    assert (await _cycle(coordinator))["rule_id"] == "normal"


@pytest.mark.asyncio
async def test_no_latch_during_startup_grace(coordinator, states) -> None:
    coordinator._startup_time += STARTUP_GRACE_PERIOD + 1
    await _add(coordinator, _rule("fire", "switch.fire", safety=True, manual_rearm=True))
    states["switch.fire"] = "on"
    assert (await _cycle(coordinator))["rule_id"] == "fire"
    assert coordinator.latched == {}


@pytest.mark.asyncio
async def test_latch_restored_and_follows_rule_rename(coordinator) -> None:
    await _add(coordinator, _rule("fire", "switch.fire", safety=True, manual_rearm=True))
    coordinator.storage._data[SAFETY_LATCH_KEY] = {TARGET: "fire"}
    coordinator._restore_latches()
    assert (await _cycle(coordinator))["rule_id"] == "fire"

    await coordinator.storage.async_rename_rule("fire", "alarm")
    coordinator.rename_rule_references("fire", "alarm")
    assert coordinator.get_active_rules() == {"alarm": [TARGET]}
    assert (await _cycle(coordinator))["rule_id"] == "alarm"


@pytest.mark.asyncio
async def test_export_import_keeps_rules_not_latches(coordinator) -> None:
    storage = coordinator.storage
    await _add(coordinator, _rule("p__a", "switch.a"))
    storage._data[SAFETY_LATCH_KEY] = {TARGET: "p__a"}
    exported = storage.get_export_data()
    assert SAFETY_LATCH_KEY not in exported
    await storage.async_import_data({**exported, "covers": {}})
    assert storage.rules["p__a"].target_ids == [TARGET]
    assert "covers" not in storage._data
    assert storage.targets == {TARGET: "p"}
    assert storage._data[SAFETY_LATCH_KEY] == {TARGET: "p__a"}


def test_state_tracking_covers_settings_and_conditions(coordinator) -> None:
    coordinator.storage._data["rules"]["a"] = _rule("a", "switch.a").to_dict()
    coordinator.storage.weather_entity = "weather.home"
    assert coordinator._entities_to_track() == {"sun.sun", "weather.home", "switch.a"}


@pytest.mark.asyncio
async def test_project_off_keeps_its_safety_rules_only(coordinator, states) -> None:
    await _add(coordinator, _rule("normal", priority=20), _rule("fire", "switch.fire", safety=True))
    await coordinator.storage.async_set_project_enabled("p", False)
    assert (await _cycle(coordinator))["rule_id"] is None
    states["switch.fire"] = "on"
    assert (await _cycle(coordinator))["rule_id"] == "fire"


@pytest.mark.asyncio
async def test_projects_switch_scenario_independently(coordinator) -> None:
    storage = coordinator.storage
    coordinator.log_storage = MagicMock()
    await storage.async_add_project(
        Project(id="q", name="Q"), Scenario(id="q_day", name="Day", project_id="q")
    )
    await _add(
        coordinator,
        _rule("p_day", scenario_ids=["day"]),
        Rule(id="q_rule", name="Q", project_id="q", actions=act("light.q"), scenario_ids=["q_day"]),
    )
    await _cycle(coordinator)
    assert coordinator.get_active_rules() == {"p_day": [TARGET], "q_rule": ["light.q"]}

    await storage.async_activate_scenario("night")
    await _cycle(coordinator)
    assert coordinator.get_active_rules() == {"q_rule": ["light.q"]}
    changes = [
        c.args[3] for c in coordinator.log_storage.add_entry.call_args_list
        if c.args[0] == "scenario"
    ]
    assert [(c["project"], c["from"], c["to"]) for c in changes] == [("P", "Day", "Night")]
