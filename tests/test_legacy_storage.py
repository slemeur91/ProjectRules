"""Takeover of the storage files of the former "rules" domain."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.project_rules.const import (
    LEGACY_LOG_STORAGE_KEY,
    LEGACY_STORAGE_KEY,
    LOG_STORAGE_KEY,
    STORAGE_KEY,
)
from custom_components.project_rules.storage import ActivityLogStorage, RulesStorage


def _stores(loaded: dict[str, dict | None]) -> tuple[dict[str, MagicMock], MagicMock]:
    """One mock Store per key, each loading loaded[key]."""
    stores: dict[str, MagicMock] = {}

    def make(_hass, _version, key):
        store = MagicMock(key=key)
        store.async_load = AsyncMock(return_value=loaded.get(key))
        store.async_save = AsyncMock()
        store.async_delay_save = MagicMock()
        stores[key] = store
        return store

    return stores, MagicMock(side_effect=make)


@pytest.mark.asyncio
async def test_former_store_is_taken_over(mock_hass) -> None:
    old = {"projects": {}, "rules": {}, "scenarios": {}, "scan_interval": 90}
    stores, factory = _stores({LEGACY_STORAGE_KEY: old})
    with patch("custom_components.project_rules.storage.Store", factory):
        storage = RulesStorage(mock_hass)
    await storage.async_load()
    assert storage._data["scan_interval"] == 90
    stores[STORAGE_KEY].async_save.assert_awaited_once_with(old)
    stores[LEGACY_STORAGE_KEY].async_save.assert_not_called()


@pytest.mark.asyncio
async def test_new_store_wins_over_former(mock_hass) -> None:
    new = {"projects": {}, "rules": {}, "scenarios": {}, "scan_interval": 30}
    stores, factory = _stores({STORAGE_KEY: new, LEGACY_STORAGE_KEY: {"scan_interval": 90}})
    with patch("custom_components.project_rules.storage.Store", factory):
        storage = RulesStorage(mock_hass)
    await storage.async_load()
    assert storage._data["scan_interval"] == 30
    stores[LEGACY_STORAGE_KEY].async_load.assert_not_called()


@pytest.mark.asyncio
async def test_nothing_to_take_over(mock_hass) -> None:
    stores, factory = _stores({})
    with patch("custom_components.project_rules.storage.Store", factory):
        storage = RulesStorage(mock_hass)
    await storage.async_load()
    assert storage.projects == {}
    stores[STORAGE_KEY].async_save.assert_not_called()


@pytest.mark.asyncio
async def test_former_log_is_taken_over(mock_hass) -> None:
    old = {"entries": []}
    stores, factory = _stores({LEGACY_LOG_STORAGE_KEY: old})
    with patch("custom_components.project_rules.storage.Store", factory):
        log = ActivityLogStorage(mock_hass)
    await log.async_load()
    stores[LOG_STORAGE_KEY].async_save.assert_awaited_once_with(old)
