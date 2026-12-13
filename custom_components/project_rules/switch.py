"""Switch platform for Project Rules."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import i18n
from .const import DOMAIN, NAME
from .coordinator import RulesCoordinator
from .entities import ProjectEntity, async_add_project_entities
from .models import Project

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import RulesConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RulesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switch entities."""
    coordinator = entry.runtime_data.coordinator

    async_add_entities([RulesMasterSwitch(coordinator, entry.entry_id)])
    async_add_project_entities(
        coordinator, entry, async_add_entities,
        partial(ProjectSwitch, coordinator, entry.entry_id),
    )


class RulesMasterSwitch(CoordinatorEntity[RulesCoordinator], SwitchEntity):
    """Global master switch to enable/disable the whole automation."""

    _attr_has_entity_name = True
    _attr_translation_key = "master_enabled"

    def __init__(self, coordinator: RulesCoordinator, entry_id: str) -> None:
        """Initialize the master switch."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_master"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry_id)},
            "name": NAME,
            "manufacturer": NAME,
            "model": i18n.text(coordinator.hass, "model_controller"),
        }

    @property
    def is_on(self) -> bool:
        """Return true if global automation is enabled."""
        return self.coordinator.storage.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable global automation."""
        self.coordinator.storage.enabled = True
        await self.coordinator.storage.async_save()
        await self.coordinator.async_refresh()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable global automation."""
        self.coordinator.storage.enabled = False
        await self.coordinator.storage.async_save()
        await self.coordinator.async_refresh()
        self.async_write_ha_state()


class ProjectSwitch(ProjectEntity, SwitchEntity):
    """Switch the rules of a project on or off (except its safety rules)."""

    _attr_translation_key = "project_enabled"

    def __init__(self, coordinator: RulesCoordinator, entry_id: str, project: Project) -> None:
        """Initialize the project switch."""
        super().__init__(coordinator, entry_id, project, "enabled")

    @property
    def is_on(self) -> bool:
        """Return true if the project is enabled."""
        return self.project is not None and self.project.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the project."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the project."""
        await self._async_set(False)

    async def _async_set(self, enabled: bool) -> None:
        await self.coordinator.storage.async_set_project_enabled(self.project_id, enabled)
        await self.coordinator.async_refresh()
        self.async_write_ha_state()
