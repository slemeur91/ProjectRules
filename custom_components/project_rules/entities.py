"""Entities of the projects: one Home Assistant device per project.

Projects are added, renamed and removed at runtime (panel, import): the
platforms add the entities of new projects through a coordinator listener,
the registries are aligned here.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import i18n
from .const import DOMAIN, NAME
from .coordinator import RulesCoordinator
from .models import Project

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .storage import RulesStorage

_LOGGER = logging.getLogger(__name__)

# Suffixes of the unique ids, see ProjectEntity
PROJECT_SUFFIXES = ("scenario", "enabled", "paused", "resume")


def _project_device(project_id: str) -> str:
    """Identifier value of the device of a project."""
    return f"project_{project_id}"


class ProjectEntity(CoordinatorEntity[RulesCoordinator]):
    """Entity of a project. Its unique id never depends on the project name."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: RulesCoordinator, entry_id: str, project: Project, suffix: str
    ) -> None:
        """Initialize the entity (suffix: one of PROJECT_SUFFIXES)."""
        super().__init__(coordinator)
        self.project_id = project.id
        self._attr_unique_id = f"{DOMAIN}_{entry_id}_{_project_device(project.id)}_{suffix}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, _project_device(project.id))},
            "name": project.name,
            "manufacturer": NAME,
            "model": i18n.text(coordinator.hass, "model_project"),
        }

    @property
    def project(self) -> Project | None:
        """The project (None once deleted, until the entity is removed)."""
        return self.coordinator.storage.projects.get(self.project_id)

    @property
    def available(self) -> bool:
        """Whether the project still exists."""
        return super().available and self.project is not None


@callback
def async_add_project_entities(
    coordinator: RulesCoordinator,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    factory: Callable[[Project], Entity],
) -> None:
    """Add one entity per project, now and for each project created later."""
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        projects = coordinator.storage.projects
        known.intersection_update(projects)  # forget deleted projects
        new = [project for pid, project in projects.items() if pid not in known]
        if new:
            known.update(project.id for project in new)
            async_add_entities([factory(project) for project in new])

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


def active_device_identifiers(entry_id: str, storage: RulesStorage) -> set[str]:
    """Identifier values of the devices the configuration uses."""
    return {entry_id, *(_project_device(pid) for pid in storage.projects)}


@callback
def async_sync_registries(
    hass: HomeAssistant, entry: ConfigEntry, storage: RulesStorage
) -> None:
    """Remove the entities/devices of deleted projects, rename the others.

    Renaming a device keeps the entity ids: automations keep working.
    """
    expected = {
        f"{DOMAIN}_{entry.entry_id}_{_project_device(pid)}_{suffix}"
        for pid in storage.projects for suffix in PROJECT_SUFFIXES
    } | {
        f"{DOMAIN}_master",
        f"{DOMAIN}_{entry.entry_id}_safety_rearm",
        f"{DOMAIN}_{entry.entry_id}_rearm_all",
    }
    ent_reg = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if reg_entry.platform == DOMAIN and reg_entry.unique_id not in expected:
            _LOGGER.info("Removing orphan entity %s", reg_entry.entity_id)
            ent_reg.async_remove(reg_entry.entity_id)

    active = active_device_identifiers(entry.entry_id, storage)
    names = {_project_device(pid): project.name for pid, project in storage.projects.items()}
    dev_reg = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        own = {value for (domain, value) in device.identifiers if domain == DOMAIN}
        if not own & active:
            _LOGGER.info("Removing orphan device %s", device.name)
            dev_reg.async_remove_device(device.id)
            continue
        name = next((names[value] for value in own if value in names), None)
        if name is not None and device.name != name:
            dev_reg.async_update_device(device.id, name=name)
