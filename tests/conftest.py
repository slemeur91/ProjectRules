"""Pytest fixtures for the Project Rules tests."""
from __future__ import annotations

import asyncio
from types import MappingProxyType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import yaml
from homeassistant import bootstrap, loader
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.project_rules.const import DOMAIN
from custom_components.project_rules.storage import RulesStorage


@pytest.fixture
def mock_hass():
    """Create mock Home Assistant instance."""
    hass = MagicMock()
    hass.async_create_task = MagicMock(side_effect=lambda coro: asyncio.create_task(coro))
    return hass


@pytest.fixture
def mock_store():
    """Create mock Store instance."""
    store = MagicMock()
    store.async_load = AsyncMock(return_value=None)
    store.async_save = AsyncMock()
    return store


@pytest.fixture
def storage(mock_hass, mock_store):
    """Create storage instance with mocked store."""
    with patch("custom_components.project_rules.storage.Store", return_value=mock_store):
        return RulesStorage(mock_hass)


def _read_services_files(integrations):
    """Real services.yaml files, without the validation of Home Assistant.

    That validation imports optional components, whose requirements are not
    installed along with the bare "homeassistant" package.
    """
    result = {}
    for integration in integrations:
        path = integration.file_path / "services.yaml"
        result[integration.domain] = yaml.safe_load(path.read_text("utf-8")) if path.exists() else {}
    return result


@pytest_asyncio.fixture
async def hass(tmp_path):
    """Running Home Assistant core with its registries."""
    instance = HomeAssistant(str(tmp_path))
    instance.config.language = "fr"
    instance.config.skip_pip = True
    loader.async_setup(instance)
    instance.config_entries = ConfigEntries(instance, {})
    # Registries, translations, restore state... as at a real startup
    await bootstrap.async_load_base_functionality(instance)
    # Dependencies of the manifest, considered as already set up
    for name in ("frontend", "http", "sun", "websocket_api", "logbook"):
        instance.config.components.add(name)
    instance.http = MagicMock()
    instance.http.async_register_static_paths = AsyncMock()
    with (
        patch("homeassistant.helpers.service._load_services_files", _read_services_files),
        patch("custom_components.project_rules.async_register_built_in_panel"),
        patch("custom_components.project_rules.async_remove_panel"),
        patch("custom_components.project_rules.coordinator.async_log_entry"),
    ):
        await instance.async_start()
        yield instance
        await instance.async_stop(force=True)


@pytest_asyncio.fixture
async def entry(hass):
    """Integration set up, without any project."""
    config_entry = ConfigEntry(
        version=1, minor_version=1, domain=DOMAIN, title="Project Rules", data={}, options={},
        source="user", unique_id=None, entry_id="entry1",
        discovery_keys=MappingProxyType({}), subentries_data=None,
    )
    await hass.config_entries.async_add(config_entry)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    return config_entry
