"""Service handlers for Project Rules."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
import yaml
from homeassistant.core import ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .const import DOMAIN
from .ids import former_id
from .models import same_name

# Max import file size (1 MB)
MAX_IMPORT_FILE_SIZE = 1_048_576

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .storage import RulesStorage

_LOGGER = logging.getLogger(__name__)


# English texts of the import and export errors (shown translated)
_FILE_ERRORS = {
    "export_path": "Export refused: '{path}' must be a YAML file inside '{folder}'",
    "export_failed": "Export failed: {error}",
    "import_path": "Import refused: '{path}' is outside the configuration folder",
    "import_missing": "Import refused: '{path}' not found",
    "import_too_large": "Import refused: '{path}' is larger than {limit}",
    "import_unreadable": "Import refused: '{path}' cannot be read: {error}",
    "import_invalid": "Import refused, nothing was changed: {error}",
}


def _file_error(key: str, **values: Any) -> HomeAssistantError:
    """Error of an import or export, shown to whoever called the service.

    A refused request is the caller's error (ServiceValidationError); a
    file that cannot be written is Home Assistant's.
    """
    placeholders = {name: str(value) for name, value in values.items()}
    error = HomeAssistantError if key == "export_failed" else ServiceValidationError
    return error(
        _FILE_ERRORS[key].format(**placeholders),
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


# Exports are confined to this subdirectory below the HA config dir
EXPORT_SUBDIR = DOMAIN
EXPORT_ALLOWED_SUFFIXES = (".yaml", ".yml")


def _validate_export_path(path: str, config_dir: str) -> Path | None:
    """Validate an export target path.

    Exports must be YAML files inside <config>/project_rules/ so the
    service can never overwrite HA core files like configuration.yaml.
    Relative paths resolve inside the export directory.

    Returns:
        Resolved Path if valid, None if path is unsafe.
    """
    try:
        export_root = (Path(config_dir) / EXPORT_SUBDIR).resolve()
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = export_root / candidate
        resolved = candidate.resolve()

        if resolved.suffix.lower() not in EXPORT_ALLOWED_SUFFIXES:
            _LOGGER.warning(
                "Export path rejected: %s must use a .yaml/.yml extension", path
            )
            return None

        try:
            resolved.relative_to(export_root)
        except ValueError:
            _LOGGER.warning(
                "Export path rejected: %s is not within %s", path, export_root
            )
            return None

        return resolved

    except Exception as err:
        _LOGGER.exception("Export path validation error for %s: %s", path, err)
        return None


def _validate_config_path(path: str, config_dir: str) -> Path | None:
    """Validate that path stays within the HA config directory.

    Prevents path traversal attacks by confining the resolved path to the
    real HA config directory only -- no hardcoded fallback bases.

    Returns:
        Resolved Path if valid, None if path is unsafe.
    """
    try:
        # Resolve to absolute path (handles ../ etc.)
        resolved = Path(path).resolve()
        base = Path(config_dir).resolve()
        try:
            resolved.relative_to(base)
            return resolved
        except ValueError:
            _LOGGER.warning(
                "Path validation failed: %s is not within %s", path, base
            )
            return None

    except Exception as err:
        _LOGGER.exception("Path validation error for %s: %s", path, err)
        return None


def _get_entries(hass: HomeAssistant) -> dict:
    """Get all integration entry runtime data safely."""
    result = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        runtime_data = getattr(entry, "runtime_data", None)
        if runtime_data:
            result[entry.entry_id] = runtime_data
    return result


async def _require_admin(hass: HomeAssistant, call: ServiceCall) -> None:
    """Verify caller has admin privileges."""
    if not call.context.user_id:
        return  # Internal/automation call -- no user context
    user = await hass.auth.async_get_user(call.context.user_id)
    if not user or not user.is_admin:
        raise HomeAssistantError(
            "Admin access required for this service",
            translation_domain=DOMAIN,
            translation_key="admin_required",
        )


async def _handle_rearm(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle rearm service call (every latched target without target_id)."""
    target_ids = call.data.get("target_id")
    for entry_data in _get_entries(hass).values():
        coordinator = entry_data.coordinator
        if coordinator.rearm(target_ids or None)["rearmed"]:
            await coordinator.async_request_refresh()


def _find_scenario(storage: RulesStorage, scenario: str, project: str | None) -> str:
    """Scenario id from its id or name, in a project given by id or name.

    Scenario names are only unique within a project: without project, a name
    used by several projects is refused.
    """
    placeholders = {"scenario": scenario, "project": project or ""}
    if project is None:
        scenarios = storage.scenarios
    else:
        project_id = project if project in storage.projects else next(
            (pid for pid, p in storage.projects.items() if same_name(p.name, project)), None
        )
        if project_id is None:
            raise ServiceValidationError(
                f"Project '{project}' not found",
                translation_domain=DOMAIN,
                translation_key="project_not_found",
                translation_placeholders=placeholders,
            )
        scenarios = storage.scenarios_of(project_id)
    # An automation may still hold an id saved before it had its project: the
    # scenario it meant, even if another project has one of the same name since
    meant = storage.former_scenario_ids.get(scenario)
    matches = [sid for sid in (scenario, meant) if sid in scenarios][:1] or [
        sid for sid, s in scenarios.items() if former_id(s.project_id, sid) == scenario
    ] or [sid for sid, s in scenarios.items() if same_name(s.name, scenario)]
    if len(matches) != 1:
        key = "scenario_ambiguous" if matches else "scenario_not_found"
        raise ServiceValidationError(
            f"Scenario '{scenario}': {'several projects match' if matches else 'not found'}",
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        )
    return matches[0]


async def _handle_set_scenario(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle set_scenario service call."""
    for entry_data in _get_entries(hass).values():
        scenario_id = _find_scenario(
            entry_data.storage, call.data["scenario"], call.data.get("project")
        )
        await entry_data.storage.async_activate_scenario(scenario_id)
        await entry_data.coordinator.async_refresh()


def _write_export_file(path_str: str, config_dir: str, export_data: dict) -> Path | None:
    """Write the export (executor); None when the path is rejected.

    Path resolution touches the filesystem: validate here, in the executor,
    and write only inside <config>/project_rules/.
    """
    validated_path = _validate_export_path(path_str, config_dir)
    if validated_path is None:
        return None
    validated_path.parent.mkdir(parents=True, exist_ok=True)
    with open(validated_path, "w", encoding="utf-8") as f:
        yaml.dump(export_data, f, default_flow_style=False, allow_unicode=True)
    return validated_path


async def _handle_export_config(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle export_config service call."""
    await _require_admin(hass, call)
    path_str = call.data.get("path") or hass.config.path(
        EXPORT_SUBDIR, f"{DOMAIN}_backup.yaml"
    )

    config_dir = hass.config.config_dir

    for entry_data in _get_entries(hass).values():
        data = entry_data.storage.get_export_data()
        try:
            written = await hass.async_add_executor_job(
                _write_export_file, path_str, config_dir, data
            )
        except (OSError, yaml.YAMLError) as err:
            raise _file_error("export_failed", error=err) from err
        if written is None:
            raise _file_error(
                "export_path", path=path_str, folder=Path(config_dir) / EXPORT_SUBDIR
            )
        _LOGGER.info("Configuration exported to %s", written)
        break


def _read_import_file(path_str: str, config_dir: str) -> Any:
    """Read the YAML file to import (executor).

    All filesystem access (resolve, exists, stat, read) runs here, in the
    executor, never on the event loop. Raises ServiceValidationError when the
    file is refused.
    """
    path = Path(path_str)
    if not path.is_absolute():
        # Relative: in the export folder first (where export_config writes),
        # else in the configuration folder
        exported = Path(config_dir) / EXPORT_SUBDIR / path
        path = exported if exported.exists() else Path(config_dir) / path
    # Validate path to prevent path traversal attacks
    validated_path = _validate_config_path(str(path), config_dir)
    if validated_path is None:
        raise _file_error("import_path", path=path_str)
    if not validated_path.exists():
        raise _file_error("import_missing", path=validated_path)
    try:
        # Check file size before reading
        if validated_path.stat().st_size > MAX_IMPORT_FILE_SIZE:
            raise _file_error("import_too_large", path=validated_path, limit="1 MB")
        with open(validated_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    # ValueError: not a text file
    except (OSError, ValueError, yaml.YAMLError) as err:
        raise _file_error("import_unreadable", path=validated_path, error=err) from err


async def _handle_import_config(hass: HomeAssistant, call: ServiceCall) -> None:
    """Handle import_config service call."""
    await _require_admin(hass, call)
    path_str = call.data["path"]
    data = await hass.async_add_executor_job(
        _read_import_file, path_str, hass.config.config_dir
    )

    for entry_data in _get_entries(hass).values():
        try:
            await entry_data.storage.async_import_data(
                data, entry_data.coordinator.executor.reset
            )
        except (ValueError, TypeError) as err:
            raise _file_error("import_invalid", error=err) from err
        entry_data.coordinator.refresh_state_tracking()
        entry_data.coordinator.async_sync_entities()
        await entry_data.coordinator.async_request_refresh()
        _LOGGER.info("Configuration imported from %s", path_str)
        break


_SCHEMA_SCENARIO = vol.Schema(
    {vol.Required("scenario"): cv.string, vol.Optional("project"): cv.string}
)
_SCHEMA_PATH_REQUIRED = vol.Schema({vol.Required("path"): cv.string})
_SCHEMA_PATH_OPTIONAL = vol.Schema({vol.Optional("path"): cv.string})
_SCHEMA_TARGETS_OPTIONAL = vol.Schema(
    {vol.Optional("target_id"): vol.All(cv.ensure_list, [cv.string])}
)

# (service, handler, schema): each handler receives hass, then the call
_SERVICES: tuple[tuple[str, Callable[[HomeAssistant, ServiceCall], Awaitable[None]], vol.Schema], ...] = (
    ("rearm", _handle_rearm, _SCHEMA_TARGETS_OPTIONAL),
    ("set_scenario", _handle_set_scenario, _SCHEMA_SCENARIO),
    ("export_config", _handle_export_config, _SCHEMA_PATH_OPTIONAL),
    ("import_config", _handle_import_config, _SCHEMA_PATH_REQUIRED),
)


async def async_setup_services(hass: HomeAssistant) -> None:
    """Set up services for Project Rules."""
    # Only register services once
    if hass.services.has_service(DOMAIN, "rearm"):
        return
    for service, handler, schema in _SERVICES:
        hass.services.async_register(DOMAIN, service, partial(handler, hass), schema=schema)


async def async_unload_services(hass: HomeAssistant) -> None:
    """Unload services."""
    for service, _handler, _schema in _SERVICES:
        hass.services.async_remove(DOMAIN, service)
