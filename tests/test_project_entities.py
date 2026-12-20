"""Devices and entities of the projects, in a real Home Assistant core.

The integration is really set up (registries, platforms, services); only the
HTTP server and the sidebar panel are replaced.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.project_rules import api
from custom_components.project_rules.const import DOMAIN
from tests.helpers import call_api as _call


def _project_entities(hass) -> set[str]:
    return {
        e.entity_id for e in er.async_get(hass).entities.values() if "_project_" in e.unique_id
    }


def _device(hass, identifier: str) -> dr.DeviceEntry | None:
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), "entry1")
    return next((d for d in devices if (DOMAIN, identifier) in d.identifiers), None)


@pytest.fixture(autouse=True)
def no_deprecated_call(caplog):
    """The integration never uses a deprecated Home Assistant API."""
    yield
    # caplog.text only holds the current phase (teardown here)
    records = [*caplog.get_records("setup"), *caplog.get_records("call")]
    assert not [r.getMessage() for r in records if "will stop working" in r.getMessage()]


ENTITIES = {
    "select.eclairage_scenario", "switch.eclairage_automatisation",
    "sensor.eclairage_cibles_hors_de_la_regle", "button.eclairage_reprendre",
}


@pytest.mark.asyncio
async def test_project_life_cycle(hass, entry) -> None:
    assert _project_entities(hass) == set()
    await _call(hass, entry, api.ws_project_add, name="Éclairage")
    assert _project_entities(hass) == ENTITIES
    assert hass.states.get("select.eclairage_scenario").state == "Par défaut"
    assert hass.states.get("switch.eclairage_automatisation").state == "on"

    # Renaming keeps the entity ids, only the displayed names change
    await _call(hass, entry, api.ws_project_update, project_id="eclairage", name="Lumières")
    assert _project_entities(hass) == ENTITIES
    device = _device(hass, "project_eclairage")
    assert device.name == "Lumières"
    state = hass.states.get("select.eclairage_scenario")
    assert state.attributes["friendly_name"] == "Lumières Scénario"

    # A new project with the old name never takes over these entities
    res = await _call(hass, entry, api.ws_project_add, name="Éclairage")
    assert res["new_project_id"] == "eclairage_2"
    assert len(_project_entities(hass)) == 2 * len(ENTITIES)

    await _call(hass, entry, api.ws_project_delete, project_id="eclairage")
    assert len(_project_entities(hass)) == len(ENTITIES)
    assert not ENTITIES & _project_entities(hass)
    assert hass.states.get("select.eclairage_scenario") is None
    assert _device(hass, "project_eclairage") is None
    # The entities of the integration itself are kept
    assert _device(hass, entry.entry_id) is not None


@pytest.mark.asyncio
async def test_select_switch_and_service(hass, entry) -> None:
    await _call(hass, entry, api.ws_project_add, name="Éclairage")
    await _call(hass, entry, api.ws_project_add, name="Chauffage")
    for project_id in ("eclairage", "chauffage"):
        await _call(hass, entry, api.ws_scenario_add, project_id=project_id, name="Absence")
    storage = entry.runtime_data.storage

    select = "select.eclairage_scenario"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": select, "option": "Absence"}, blocking=True
    )
    assert hass.states.get(select).state == "Absence"
    assert hass.states.get("select.chauffage_scenario").state == "Par défaut"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.eclairage_automatisation"}, blocking=True
    )
    assert storage.projects["eclairage"].enabled is False
    assert storage.projects["chauffage"].enabled is True

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "set_scenario", {"scenario": "Absence"}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "set_scenario", {"scenario": "Absence", "project": "Chauffage"}, blocking=True
    )
    assert storage.scenarios[storage.active_scenario_of("chauffage")].name == "Absence"


@pytest.mark.asyncio
async def test_select_follows_the_panel_at_once(hass, entry) -> None:
    """Scenario changes are shown without waiting for the debounced refresh."""
    select = "select.eclairage_scenario"
    await _call(hass, entry, api.ws_project_add, name="Éclairage")
    with patch.object(entry.runtime_data.coordinator, "async_request_refresh", AsyncMock()):
        res = await _call(
            hass, entry, api.ws_scenario_add, project_id="eclairage", name="Absence"
        )
        assert hass.states.get(select).attributes["options"] == ["Par défaut", "Absence"]
        default = res["projects"]["eclairage"]["active_scenario_id"]
        await _call(hass, entry, api.ws_scenario_update, scenario_id="eclairage__absence", activate=True)
        assert hass.states.get(select).state == "Absence"
        await _call(hass, entry, api.ws_scenario_delete, scenario_id=default)
        assert hass.states.get(select).attributes["options"] == ["Absence"]
        await _call(hass, entry, api.ws_scenario_add, project_id="eclairage", name="Jour")
        await hass.services.async_call(DOMAIN, "set_scenario", {"scenario": "Jour"}, blocking=True)
        assert hass.states.get(select).state == "Jour"


@pytest.mark.asyncio
async def test_reload_keeps_everything(hass, entry) -> None:
    await _call(hass, entry, api.ws_project_add, name="Éclairage")
    hass.states.async_set("light.a", "off")
    await _call(hass, entry, api.ws_rule_add, project_id="eclairage", name="Pause",
                no_action=True, hold_ids=["light.a"])
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.storage.targets == {"light.a": "eclairage"}
    assert _project_entities(hass) == ENTITIES
    assert hass.states.get("select.eclairage_scenario").state == "Par défaut"


@pytest.mark.asyncio
async def test_import_aligns_the_entities(hass, entry) -> None:
    await _call(hass, entry, api.ws_project_add, name="Éclairage")
    data = entry.runtime_data.storage.get_export_data()
    data["projects"]["eclairage"]["name"] = "Lumières"
    await _call(hass, entry, api.ws_project_add, name="Chauffage")
    await _call(hass, entry, api.ws_import_config, data=data)
    assert _project_entities(hass) == ENTITIES
    device = _device(hass, "project_eclairage")
    assert device.name == "Lumières"
