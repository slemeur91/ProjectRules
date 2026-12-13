"""Button platform for Project Rules: re-arm every latched target."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RulesCoordinator
from .entities import ProjectEntity, async_add_project_entities
from .models import Project
from .sensor import project_paused_targets

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import RulesConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RulesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities([RearmAllButton(coordinator, entry.entry_id)])
    async_add_project_entities(
        coordinator, entry, async_add_entities,
        partial(ResumeButton, coordinator, entry.entry_id),
    )


class RearmAllButton(CoordinatorEntity[RulesCoordinator], ButtonEntity):
    """Re-arm every target held by a safety rule with manual re-arm."""

    _attr_has_entity_name = True
    _attr_translation_key = "rearm_all"
    _attr_icon = "mdi:shield-refresh"

    def __init__(self, coordinator: RulesCoordinator, entry_id: str) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{entry_id}_rearm_all"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry_id)}}

    async def async_press(self) -> None:
        """Re-arm (targets whose rule still matches are refused and logged)."""
        if self.coordinator.rearm()["rearmed"]:
            await self.coordinator.async_request_refresh()


class ResumeButton(ProjectEntity, ButtonEntity):
    """End the pauses of the targets of a project: their winning rule is applied."""

    _attr_translation_key = "resume"
    _attr_icon = "mdi:play-circle-outline"

    def __init__(self, coordinator: RulesCoordinator, entry_id: str, project: Project) -> None:
        """Initialize the button."""
        super().__init__(coordinator, entry_id, project, "resume")

    async def async_press(self) -> None:
        """Resume every paused target of the project (nothing when none is paused)."""
        if self.coordinator.in_startup_grace:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="starting")
        if not project_paused_targets(self.coordinator, self.project_id):
            return
        # Applied with the current winners
        await self.coordinator.async_refresh()
        for target_id in project_paused_targets(self.coordinator, self.project_id):
            self.coordinator.executor.resume(target_id)
