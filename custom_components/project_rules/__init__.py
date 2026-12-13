"""Project Rules integration for Home Assistant."""
from __future__ import annotations

import logging
import pathlib
from dataclasses import dataclass

from homeassistant.components.frontend import (
    async_register_built_in_panel,
    async_remove_panel,
)
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import async_setup_api
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, NAME
from .coordinator import RulesCoordinator
from .entities import active_device_identifiers, async_sync_registries
from .services import async_setup_services, async_unload_services
from .storage import ActivityLogStorage, RulesStorage

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class RulesRuntimeData:
    """Runtime data for Project Rules integration."""

    coordinator: RulesCoordinator
    storage: RulesStorage


type RulesConfigEntry = ConfigEntry[RulesRuntimeData]

PLATFORMS_LIST: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Panel modules, served from a folder whose URL contains the version and the
# newest file time: the relative imports between the modules then change URL
# with every update, so the browser never mixes cached and new modules.
PANEL_URL_BASE = "/project_rules/panel"
PANEL_MODULE = "project-rules-panel.js"
# hass.data[DOMAIN] key: versioned panel folders registered this HA run
_PANEL_PREFIXES = "panel_prefixes"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up Project Rules from YAML (not supported)."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RulesConfigEntry) -> bool:
    """Set up Project Rules from a config entry."""
    storage = RulesStorage(hass)
    log_storage = ActivityLogStorage(hass)
    scan_interval = entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
    coordinator = RulesCoordinator(
        hass, storage, scan_interval, config_entry=entry
    )
    coordinator.log_storage = log_storage

    await coordinator.async_setup()
    await log_storage.async_load()
    log_storage.add_projects(coordinator.find_project)

    # Skipped without any project: a lost or reset storage file must not wipe
    # the devices and entities (and the names customised by the user).
    if storage.projects:
        async_sync_registries(hass, entry, storage)

    async def async_options_updated(hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Handle options update by reloading entry to recreate entities."""
        await hass.config_entries.async_reload(config_entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(async_options_updated))

    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = RulesRuntimeData(
        coordinator=coordinator,
        storage=storage,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS_LIST)

    await async_setup_services(hass)

    # Version for cache busting and the panel's version display. Taken from the
    # integration object, whose manifest Home Assistant has already loaded and
    # cached -- reading manifest.json here would be blocking I/O in the event loop.
    integration = await async_get_integration(hass, DOMAIN)
    panel_version = integration.manifest.get("version", "0")

    # Setup WebSocket API for config panel
    async_setup_api(hass, storage, coordinator, version=panel_version)

    # Register the custom panel (versioned folder, see PANEL_URL_BASE).
    # aiohttp routes cannot be removed, and registering the same GET route
    # twice raises RuntimeError -- so each folder is registered once per HA
    # run and survives config entry reloads.
    domain_data: dict = hass.data.setdefault(DOMAIN, {})
    panel_dir = pathlib.Path(__file__).parent / "panel"
    panel_stamp = await _async_asset_stamp(hass, panel_dir)
    panel_prefix = f"{PANEL_URL_BASE}/{panel_version}{panel_stamp}"
    prefixes: set[str] = domain_data.setdefault(_PANEL_PREFIXES, set())
    if panel_prefix not in prefixes:
        # A reload with unchanged files reuses the folder already registered
        await hass.http.async_register_static_paths(
            [StaticPathConfig(panel_prefix, str(panel_dir), False)]
        )
        prefixes.add(panel_prefix)
    async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title=NAME,
        sidebar_icon="mdi:format-list-checks",
        frontend_url_path=DOMAIN,
        require_admin=True,
        # update=True: a failed unload can leave the panel registered; a
        # later setup must replace it instead of raising "Overwriting panel".
        update=True,
        config={
            "_panel_custom": {
                "name": "project-rules-panel",
                "module_url": f"{panel_prefix}/{PANEL_MODULE}",
                "embed_iframe": False,
            }
        },
    )

    # coordinator.async_shutdown is registered on unload by
    # DataUpdateCoordinator itself (config_entry is passed to it).

    return True


async def _async_asset_stamp(hass: HomeAssistant, path: pathlib.Path) -> str:
    """Modification time of a bundled asset, for cache busting.

    The version alone is not enough: files updated without a version bump
    would keep being served from the browser cache. Read in the executor
    (stat is file I/O); "" when unavailable, the version is then used alone.
    """
    try:
        mtime = await hass.async_add_executor_job(_asset_mtime, path)
    except (OSError, TypeError):
        return ""
    return f"-{mtime}" if isinstance(mtime, int) else ""


def _asset_mtime(path: pathlib.Path) -> int:
    """Integer mtime of a file, or of the newest .js file of a folder (executor)."""
    if path.is_dir():
        return max(int(f.stat().st_mtime) for f in path.glob("*.js"))
    return int(path.stat().st_mtime)


async def async_unload_entry(hass: HomeAssistant, entry: RulesConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS_LIST)

    if not unload_ok:
        # Ensure coordinator shutdown even on failed platform unload
        runtime_data = getattr(entry, "runtime_data", None)
        if runtime_data:
            await runtime_data.coordinator.async_shutdown()

    # Unload services only if unload succeeded and no entries remain
    if unload_ok:
        remaining = [
            e for e in hass.config_entries.async_entries(DOMAIN)
            if e.entry_id != entry.entry_id
        ]
        if not remaining:
            await async_unload_services(hass)
            async_remove_panel(hass, DOMAIN)

    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: RulesConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting a device on its page only when no project uses it."""
    runtime_data = getattr(entry, "runtime_data", None)
    if runtime_data is None:
        return False
    active = active_device_identifiers(entry.entry_id, runtime_data.storage)
    return not any(
        domain == DOMAIN and identifier in active for domain, identifier in device.identifiers
    )
