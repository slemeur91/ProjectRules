"""Select platform for Project Rules: active scenario of each project."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN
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
    """Set up select entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_project_entities(
        coordinator, entry, async_add_entities,
        partial(ScenarioSelect, coordinator, entry.entry_id),
    )


class ScenarioSelect(ProjectEntity, SelectEntity):
    """Active scenario of a project.

    The options are the scenario names, unique within a project.
    """

    _attr_translation_key = "scenario"

    def __init__(self, coordinator: RulesCoordinator, entry_id: str, project: Project) -> None:
        """Initialize the select."""
        super().__init__(coordinator, entry_id, project, "scenario")

    @property
    def options(self) -> list[str]:
        """Names of the scenarios of the project."""
        return [s.name for s in self.coordinator.storage.scenarios_of(self.project_id).values()]

    @property
    def current_option(self) -> str | None:
        """Name of the active scenario."""
        storage = self.coordinator.storage
        scenario = storage.scenarios.get(storage.active_scenario_of(self.project_id) or "")
        return scenario.name if scenario else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Id of the active scenario (a rename does not change it)."""
        return {"scenario_id": self.coordinator.storage.active_scenario_of(self.project_id)}

    async def async_select_option(self, option: str) -> None:
        """Activate the selected scenario."""
        storage = self.coordinator.storage
        for scenario_id, scenario in storage.scenarios_of(self.project_id).items():
            if scenario.name == option:
                await storage.async_activate_scenario(scenario_id)
                await self.coordinator.async_refresh()
                self.async_write_ha_state()
                return
        raise ServiceValidationError(
            f"Scenario '{option}' not found",
            translation_domain=DOMAIN,
            translation_key="scenario_not_found",
            translation_placeholders={"scenario": option},
        )
