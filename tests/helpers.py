"""Mocks shared by the tests."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.project_rules.commands import Action
from custom_components.project_rules.models import Project
from custom_components.project_rules.storage import SETTING_VALIDATORS


def _make_storage(*, rules: dict | None = None, scenarios: dict | None = None) -> MagicMock:
    """Create a mock storage object."""
    storage = MagicMock()
    storage.rules = rules or {}
    storage.scenarios = scenarios or {}
    storage.projects = {"p": Project(id="p", name="P", active_scenario_id="everyday")}
    storage.targets = {}
    storage.rules_of = lambda _pid: storage.rules
    storage.scenarios_of = lambda _pid: storage.scenarios
    storage.active_scenario_of = MagicMock(return_value="everyday")
    for key in SETTING_VALIDATORS:
        setattr(storage, key, None)
    storage.enabled = True
    storage.threshold_hysteresis = 0.5
    storage._data = {"rules": {}, "scenarios": {}}
    storage.rule_order = MagicMock(return_value=list(storage.rules))
    for method in (
        "async_save", "async_add_rule", "async_remove_rule", "async_rename_rule",
        "async_duplicate_rule", "async_add_scenario", "async_remove_scenario",
    ):
        setattr(storage, method, AsyncMock())
    return storage


def _make_coordinator() -> MagicMock:
    """Create a mock coordinator."""
    coordinator = MagicMock()
    coordinator.async_request_refresh = AsyncMock()
    coordinator.async_refresh = AsyncMock()
    coordinator.in_startup_grace = False
    coordinator.executor.status.return_value = None
    coordinator.get_active_rules = MagicMock(return_value={})
    coordinator.get_live_targets = MagicMock(return_value={})
    coordinator.log_storage = None
    coordinator.version = "0"
    coordinator.engine.async_prepare_ha_conditions = AsyncMock()
    return coordinator


def _make_connection() -> MagicMock:
    """Create a mock WebSocket connection."""
    return MagicMock()


def _make_hass() -> MagicMock:
    """Create a mock Home Assistant instance."""
    return MagicMock()


def _astral_hass(lat: float, lon: float, tz: str):
    """Build a mock hass whose sun helpers use the real astral library."""
    import zoneinfo

    from homeassistant.util import dt as dt_util

    dt_util.set_default_time_zone(zoneinfo.ZoneInfo(tz))
    hass = MagicMock()
    hass.data = {}
    hass.config.latitude = lat
    hass.config.longitude = lon
    hass.config.elevation = 0
    hass.config.time_zone = tz
    return hass


def _hhmm_to_min(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


PARIS = (48.85, 2.35, "Europe/Paris")


async def call_api(hass, entry, handler, *, error: str | None = None, **msg):
    """Run a WebSocket handler on a set up entry, expecting the given error code."""
    data, connection = entry.runtime_data, _make_connection()
    await handler(hass, connection, {"id": 1, **msg}, data.storage, data.coordinator)
    await hass.async_block_till_done()
    if error is not None:
        assert connection.send_error.call_args.args[1] == error
        return connection.send_error.call_args.args[2]
    connection.send_error.assert_not_called()
    return connection.send_result.call_args.args[1]


def act(*entity_ids: str) -> list[Action]:
    """One action turning these entities on (grouped by type)."""
    domains = dict.fromkeys(e.partition(".")[0] for e in entity_ids)
    return [
        Action(f"{domain}.turn_on", [e for e in entity_ids if e.startswith(f"{domain}.")])
        for domain in domains
    ]
