"""Activity log filtered on one project (with the events common to all)."""
from __future__ import annotations

import pytest

from custom_components.project_rules import api
from custom_components.project_rules.storage import ActivityLogStorage
from tests.helpers import call_api


@pytest.fixture
def log(mock_hass) -> ActivityLogStorage:
    """Entries of two projects, and one that concerns them all."""
    log = ActivityLogStorage(mock_hass)
    log._store.async_delay_save = lambda *_args: None
    for project, message in (
        (("a", "A"), "a1"), (None, "stop"), (("b", "B"), "b1"), (("a", "A"), "a2"),
    ):
        log.add_entry("status", None, message, project=project)
    return log


def _messages(entries: list[dict]) -> list[str]:
    return [entry["message"] for entry in entries]


def test_one_project_keeps_the_common_events(log) -> None:
    assert _messages(log.get_entries(project_id="a")) == ["a2", "stop", "a1"]
    assert _messages(log.get_entries(project_id="b")) == ["b1", "stop"]


def test_every_project_and_limit(log) -> None:
    assert _messages(log.get_entries()) == ["a2", "b1", "stop", "a1"]
    # The limit applies to the filtered entries
    assert _messages(log.get_entries(project_id="a", limit=2)) == ["a2", "stop"]


@pytest.mark.asyncio
async def test_entries_know_their_project(hass, entry) -> None:
    coordinator = entry.runtime_data.coordinator
    for name in ("Maison", "Jardin"):
        await call_api(hass, entry, api.ws_project_add, name=name)
    hass.states.async_set("light.salon", "off")
    await call_api(hass, entry, api.ws_rule_add, project_id="maison", name="Pause",
                   no_action=True, hold_ids=["light.salon"])
    await coordinator.async_refresh()
    res = await call_api(hass, entry, api.ws_scenario_add, project_id="jardin", name="Absence")
    await call_api(hass, entry, api.ws_scenario_update, scenario_id="jardin__absence", activate=True)
    assert res["projects"]["jardin"]["active_scenario_id"] != "jardin__absence"
    coordinator._log("status", None, "common")

    async def types(**msg) -> list[str]:
        entries = (await call_api(hass, entry, api.ws_get_log, **msg))["entries"]
        return [e["type"] for e in entries]

    assert await types(project_id="maison") == ["status", "rule"]
    assert await types(project_id="jardin") == ["status", "scenario"]

    # Once the project is deleted, its entries are still shown with its name
    await call_api(hass, entry, api.ws_project_delete, project_id="maison")
    entries = (await call_api(hass, entry, api.ws_get_log))["entries"]
    assert [e["project_name"] for e in entries if e["type"] == "rule"] == ["Maison"]


@pytest.mark.asyncio
async def test_older_entries_get_their_project_when_loaded(hass, entry) -> None:
    await call_api(hass, entry, api.ws_project_add, name="Maison")
    hass.states.async_set("light.salon", "off")
    await call_api(hass, entry, api.ws_rule_add, project_id="maison", name="Pause",
                   no_action=True, hold_ids=["light.salon"])
    log = entry.runtime_data.coordinator.log_storage
    await log.async_clear()
    for target_id, data in (
        ("light.gone", {"rule_id": "maison__pause"}), ("light.salon", {}), (None, {}),
    ):
        log.add_entry("status", target_id, "old", data)
        del log._entries[-1]["project_id"], log._entries[-1]["project_name"]
    await hass.config_entries.async_reload(entry.entry_id)
    entries = entry.runtime_data.coordinator.log_storage.get_entries()
    assert [e["project_id"] for e in entries] == [None, "maison", "maison"]
