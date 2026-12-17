"""Sensor platform for Project Rules: targets of each project left outside their rule."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass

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
    """Set up sensor entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_project_entities(
        coordinator, entry, async_add_entities,
        partial(PausedTargetsSensor, coordinator, entry.entry_id),
    )


def project_paused_targets(coordinator: RulesCoordinator, project_id: str) -> dict[str, dict[str, Any]]:
    """Paused targets of a project (see CommandExecutor.paused_targets)."""
    targets = coordinator.storage.targets
    return {
        target_id: pause
        for target_id, pause in coordinator.executor.paused_targets().items()
        if targets.get(target_id) == project_id
    }


class PausedTargetsSensor(ProjectEntity, SensorEntity):
    """Number of targets of a project left outside their rule after a change made elsewhere.

    The attribute "targets" lists them, with their rule and the end of the
    pause ("until": None while it lasts until another rule wins).
    """

    _attr_translation_key = "paused_targets"
    _attr_icon = "mdi:pause-circle-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: RulesCoordinator, entry_id: str, project: Project) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, project, "paused")

    @property
    def native_value(self) -> int:
        """Number of paused targets."""
        return len(project_paused_targets(self.coordinator, self.project_id))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The paused targets."""
        rules = self.coordinator.storage.rules
        hass = self.coordinator.hass
        listed = []
        for target_id, pause in sorted(project_paused_targets(self.coordinator, self.project_id).items()):
            state = hass.states.get(target_id)
            rule = rules.get(pause.get("rule_id") or "")
            listed.append({
                "entity_id": target_id,
                "name": state.attributes.get("friendly_name", target_id) if state else target_id,
                "rule": rule.name if rule else pause.get("rule_id"),
                "mode": pause.get("mode"),
                "until": pause.get("until"),
            })
        return {"targets": listed}
