"""Binary sensor platform for Project Rules."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RulesCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import RulesConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RulesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensor entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities([SafetyRearmBinarySensor(coordinator, entry.entry_id)])


class SafetyRearmBinarySensor(CoordinatorEntity[RulesCoordinator], BinarySensorEntity):
    """On while targets wait for a manual re-arm after a safety rule."""

    _attr_has_entity_name = True
    _attr_translation_key = "safety_rearm"
    _attr_icon = "mdi:shield-alert"

    def __init__(self, coordinator: RulesCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{entry_id}_safety_rearm"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry_id)}}

    @property
    def is_on(self) -> bool:
        """Whether at least one target waits for a re-arm."""
        return bool(self.coordinator.latched)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Latched targets and their count."""
        latched = self.coordinator.latched
        return {"count": len(latched), "target_ids": list(latched)}
