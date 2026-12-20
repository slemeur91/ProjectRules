"""WebSocket API for Project Rules config panel."""
from __future__ import annotations

import logging
import re
import unicodedata
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import ha_condition as hac
from . import i18n
from .commands import (
    async_service_problem,
    async_target_services,
    parse_actions,
    parse_entity_ids,
)
from .const import DOMAIN, NAME, SIGNAL_DATA_UPDATED
from .ids import scoped_id
from .models import (
    DEFAULT_PROJECT_ICON,
    MAX_CONDITION_GROUPS,
    MAX_SCENARIO_CHOICES,
    SCENARIO_MODES,
    Condition,
    ConditionType,
    Project,
    Rule,
    Scenario,
    ScenarioChoice,
    parse_manual_pause,
    parse_project_notify,
    parse_rule_notify,
    same_name,
)
from .storage import GLOBAL_SETTING_KEYS, SETTING_VALIDATORS, TargetConflictError

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import RulesCoordinator
    from .storage import RulesStorage

_LOGGER = logging.getLogger(__name__)

# Umlaut replacement map
_UMLAUT_MAP: dict[str, str] = {
    "ä": "ae",
    "ö": "oe",
    "ü": "ue",
    "ß": "ss",
    "Ä": "Ae",
    "Ö": "Oe",
    "Ü": "Ue",
}


def _sanitize_id(name: str) -> str:
    """Generate a safe ID from a name.

    Lowercase, replace umlauts, replace non-alphanumeric with underscore,
    collapse consecutive underscores, strip leading/trailing underscores.
    """
    result = name
    for char, replacement in _UMLAUT_MAP.items():
        result = result.replace(char, replacement)
    # Other accents (é, è, à, ç…) become their base letter: "Météo" -> "meteo"
    result = "".join(
        c for c in unicodedata.normalize("NFKD", result) if not unicodedata.combining(c)
    )
    result = result.lower()
    result = re.sub(r"[^a-z0-9]", "_", result)
    result = re.sub(r"_+", "_", result)
    result = result.strip("_")
    return result or "unnamed"


def _rule_id_for_name(
    rule_id: str, name: str, project_id: str, rules: dict[str, Any]
) -> str:
    """Id a rule should have for its name.

    The current id is kept when it already is the sanitized name, or that
    name plus a numeric uniqueness suffix; otherwise a unique id is derived
    from the name (ignoring the rule itself).
    """
    desired = scoped_id(project_id, _sanitize_id(name))
    if rule_id == desired or re.fullmatch(re.escape(desired) + r"_\d+", rule_id):
        return rule_id
    others = {key: value for key, value in rules.items() if key != rule_id}
    return _unique_id(desired, others)


def _unique_id(base_id: str, existing: dict[str, Any]) -> str:
    """Ensure ID is unique by appending a numeric suffix if needed."""
    if base_id not in existing:
        return base_id
    counter = 2
    while f"{base_id}_{counter}" in existing:
        counter += 1
    return f"{base_id}_{counter}"


# Command statuses whose live target tells the values asked
_SHOW_EXPECTED = frozenset({"paused", "failed", "unconfirmed"})


def _build_config_response(
    storage: RulesStorage, coordinator: RulesCoordinator | None = None,
) -> dict[str, Any]:
    """Build full config response dict from storage."""
    version = getattr(coordinator, "version", None)
    result: dict[str, Any] = {
        "version": version if isinstance(version, str) else "0",
        "enabled": storage.enabled,
        "rules": {k: v.to_dict() for k, v in storage.rules.items()},
        "scenarios": {k: v.to_dict() for k, v in storage.scenarios.items()},
        "projects": {
            k: {**v.to_dict(), "active_scenario_id": storage.active_scenario_of(k)}
            for k, v in storage.projects.items()
        },
        "targets": dict(storage.targets),
        "settings": {key: getattr(storage, key) for key in GLOBAL_SETTING_KEYS},
    }
    if coordinator:
        # Validation status of native HA conditions: {rule_id: {idx: status}}
        status: dict[str, dict[str, Any]] = {}
        engine = getattr(coordinator, "engine", None)
        if engine is not None:
            # Rules, and the automatic scenario selection entries ("@sel:...")
            for rule in [*storage.rules.values(), *storage.selection_rules()]:
                for idx, cond in enumerate(rule.conditions):
                    if cond.type == ConditionType.HA_CONDITION:
                        status.setdefault(rule.id, {})[str(idx)] = engine.ha_condition_status(cond)
        result["condition_status"] = status
        result["active_rules"] = coordinator.get_active_rules()
        live_targets: dict[str, Any] = {}
        for target_id, live in coordinator.get_live_targets().items():
            command = coordinator.executor.status(target_id)
            item = {**live, "command": command}
            if command and command.get("status") in _SHOW_EXPECTED:
                # What the winner asks, where the target differs
                item["expected"] = coordinator.executor.wrong_values(target_id, live.get("rule_id"))
            live_targets[target_id] = item
        result["live_targets"] = live_targets
        for project_id, project in result["projects"].items():
            project["scenario_since"] = coordinator.scenario_since(project_id)
    return result


def _parse_conditions(raw: list[dict[str, Any]]) -> tuple[list[Condition], list[str]]:
    """Parse condition dicts, collecting errors for invalid ones."""
    conditions: list[Condition] = []
    errors: list[str] = []
    if not isinstance(raw, list):
        return conditions, [f"conditions must be a list, got {type(raw).__name__}"]
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            errors.append(f"Condition {idx}: must be a dict, got {type(item).__name__}")
            continue
        try:
            conditions.append(Condition.from_dict(item))
        except (ValueError, KeyError, TypeError) as err:
            errors.append(f"Condition {idx}: {err}")
    return conditions, errors


def _unknown_channels(storage: RulesStorage, notifications: list[dict[str, Any]]) -> list[str]:
    """Channels named by notifications that the settings do not define."""
    known = {c["id"] for c in storage.notification_channels or []}
    return list(dict.fromkeys(c for n in notifications for c in n["channels"] if c not in known))


def _parse_selection(
    storage: RulesStorage, project_id: str, raw: list[Any]
) -> tuple[list[ScenarioChoice], str | None]:
    """Automatic scenario selection of a project message, with the first error."""
    own = storage.scenarios_of(project_id)
    choices: list[ScenarioChoice] = []
    for idx, item in enumerate(raw):
        try:
            choice = ScenarioChoice.from_dict(item)
        except (ValueError, KeyError, TypeError) as err:
            return [], f"Entry {idx + 1}: {err}"
        if choice.scenario_id not in own:
            return [], f"Entry {idx + 1}: unknown scenario '{choice.scenario_id}' in this project"
        choices.append(choice)
    return choices, None


def _missing_ids(ids: list[str], known: dict[str, Any]) -> list[str]:
    """Return the subset of ids that are not present as keys in known."""
    return [i for i in ids if i not in known]


def _scenarios_error(
    storage: RulesStorage, project_id: str, msg: dict[str, Any]
) -> tuple[str, str] | None:
    """Error when a rule message uses a scenario outside its project."""
    unknown = _missing_ids(msg.get("scenario_ids", []), storage.scenarios_of(project_id))
    if unknown:
        return "not_found", f"Unknown scenarios in this project: {', '.join(unknown)}"
    return None


async def _parse_rule_actions(
    hass: HomeAssistant, msg: dict[str, Any], existing: Rule | None = None
) -> dict[str, Any]:
    """Actions and entities of a rule message (ValueError when refused).

    An action already saved is kept even if its service is missing for now
    (integration not loaded): it is checked again when a command is sent.
    """
    result: dict[str, Any] = {}
    if "actions" in msg:
        result["actions"] = parse_actions(msg["actions"])
        saved = [action.command() for action in existing.actions] if existing else []
        for action in result["actions"]:
            if action.command() not in saved and (
                problem := await async_service_problem(hass, action.service)
            ):
                raise ValueError(problem)
    if "hold_ids" in msg:
        result["hold_ids"] = parse_entity_ids(msg["hold_ids"])
    return result


def _targets_error(
    hass: HomeAssistant, storage: RulesStorage, rule: Rule, existing: Rule | None = None
) -> tuple[str, str] | None:
    """Error when a rule uses a target of another project, or an unknown entity.

    Not async on purpose: without any await until the rule is stored, two
    rules saved at the same time cannot both take a target. An entity the
    rule already had may be missing for now.
    """
    known = set(existing.target_ids) if existing else set()
    registry = er.async_get(hass)
    for target_id in rule.target_ids:
        owner = storage.targets.get(target_id, rule.project_id)
        if owner != rule.project_id:
            project = storage.projects.get(owner)
            return "target_taken", f"{target_id} ({project.name if project else owner})"
        if (
            target_id not in known and hass.states.get(target_id) is None
            and registry.async_get(target_id) is None
        ):
            return "target_not_entity", target_id
    return None


# ---------------------------------------------------------------------------
# Handler functions (public for testability)
# ---------------------------------------------------------------------------

async def ws_get_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/config."""
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


def _project_name_taken(storage: RulesStorage, name: str, ignore: str | None = None) -> bool:
    """Whether another project has this name."""
    return any(
        same_name(project.name, name)
        for pid, project in storage.projects.items() if pid != ignore
    )


def _scenario_name_taken(
    storage: RulesStorage, project_id: str, name: str, ignore: str | None = None
) -> bool:
    """Whether another scenario of the project has this name."""
    return any(
        same_name(scenario.name, name)
        for sid, scenario in storage.scenarios_of(project_id).items() if sid != ignore
    )


async def ws_project_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/project/add: a new project starts with one active scenario."""
    name = msg["name"]
    if _project_name_taken(storage, name):
        connection.send_error(msg["id"], "name_taken", name)
        return
    project_id = _unique_id(_sanitize_id(name), storage.projects)
    scenario_name = i18n.text(hass, "scenario_default")
    scenario = Scenario(
        id=_unique_id(scoped_id(project_id, _sanitize_id(scenario_name)), storage.scenarios),
        name=scenario_name,
        project_id=project_id,
    )
    project = Project(id=project_id, name=name, icon=msg.get("icon") or DEFAULT_PROJECT_ICON)
    await storage.async_add_project(project, scenario)
    coordinator.async_sync_entities()
    await coordinator.async_request_refresh()
    response = _build_config_response(storage, coordinator)
    response["new_project_id"] = project_id
    connection.send_result(msg["id"], response)


async def ws_project_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/project/update (the id never changes)."""
    project_id = msg["project_id"]
    existing = storage.projects.get(project_id)
    if existing is None:
        connection.send_error(msg["id"], "not_found", f"Project '{project_id}' not found")
        return
    name = msg.get("name", existing.name)
    if _project_name_taken(storage, name, ignore=project_id):
        connection.send_error(msg["id"], "name_taken", name)
        return
    selection = existing.scenario_selection
    if "scenario_selection" in msg:
        selection, error = _parse_selection(storage, project_id, msg["scenario_selection"])
        if error:
            connection.send_error(msg["id"], "invalid_selection", error)
            return
    default = msg.get("default_scenario_id", existing.default_scenario_id) or None
    if default is not None and default not in storage.scenarios_of(project_id):
        connection.send_error(msg["id"], "not_found", f"Unknown scenario '{default}' in this project")
        return
    notify = parse_project_notify(msg["notify"]) if "notify" in msg else existing.notify
    # A channel removed from the settings may stay named by a saved project
    saved = existing.notify["channels"] if existing.notify else []
    unknown = [c for c in _unknown_channels(storage, [notify] if notify else []) if c not in saved]
    if unknown:
        connection.send_error(msg["id"], "unknown_channel", ", ".join(unknown))
        return
    updated = Project(
        id=project_id,
        name=name,
        icon=msg.get("icon") or existing.icon,
        enabled=msg.get("enabled", existing.enabled),
        active_scenario_id=existing.active_scenario_id,
        scenario_mode=msg.get("scenario_mode", existing.scenario_mode),
        scenario_selection=selection,
        default_scenario_id=default,
        notify=notify,
        manual_pause=(parse_manual_pause(msg["manual_pause"]) if "manual_pause" in msg
                      else existing.manual_pause),
    )
    selection_changed = any(
        updated.to_dict()[key] != existing.to_dict()[key]
        for key in ("scenario_mode", "scenario_selection", "default_scenario_id")
    )
    await storage.async_update_project(updated)
    if selection_changed:
        # The selection chooses again (also over a scenario chosen by hand)
        storage.forget_scenario_choice(project_id)
        await _async_prepare_ha_conditions(coordinator)
        coordinator.refresh_state_tracking()
    coordinator.async_sync_entities()
    await coordinator.async_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_rule_execute(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/execute: send the commands again where the rule wins."""
    rule_id = msg["rule_id"]
    if coordinator.in_startup_grace:
        connection.send_error(msg["id"], "starting", "Startup in progress")
        return
    await coordinator.async_refresh()
    rule = storage.rules.get(rule_id)
    if rule is None:
        connection.send_error(msg["id"], "not_found", f"Rule '{rule_id}' not found")
        return
    targets = coordinator.get_active_rules().get(rule_id, [])
    if not targets:
        connection.send_error(msg["id"], "rule_not_winning", "The rule wins no target")
        return
    targets = [t for t in targets if coordinator.executor.commands_for(rule_id, t)]
    if not targets:
        connection.send_error(msg["id"], "no_command", "No command for these targets")
        return
    for target_id in targets:
        coordinator.executor.execute(target_id, rule_id)
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_target_resume(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/target/resume: end the pause of a target."""
    if coordinator.in_startup_grace:
        connection.send_error(msg["id"], "starting", "Startup in progress")
        return
    # Applied with the current winner
    await coordinator.async_refresh()
    if not coordinator.executor.resume(msg["target_id"]):
        connection.send_error(msg["id"], "not_paused", "The target is not paused")
        return
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_target_execute(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/target/execute: send the commands of its winner again."""
    if coordinator.in_startup_grace:
        connection.send_error(msg["id"], "starting", "Startup in progress")
        return
    await coordinator.async_refresh()
    target_id = msg["target_id"]
    rule_id = (coordinator.get_live_targets().get(target_id) or {}).get("rule_id")
    if rule_id is None:
        connection.send_error(msg["id"], "no_rule", "No rule wins the target")
        return
    if not coordinator.executor.commands_for(rule_id, target_id):
        connection.send_error(msg["id"], "no_command", "No command for this target")
        return
    coordinator.executor.execute(target_id, rule_id)
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_command_services(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/command/services: services usable as commands, per domain."""
    connection.send_result(msg["id"], {"services": await async_target_services(hass)})


async def ws_project_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/project/delete: refused while a safety rule holds a target."""
    project_id = msg["project_id"]
    if project_id not in storage.projects:
        connection.send_error(msg["id"], "not_found", f"Project '{project_id}' not found")
        return
    held = [t for t in storage.targets_of(project_id) if t in coordinator.latched]
    if held:
        connection.send_error(msg["id"], "target_held", ", ".join(held))
        return
    await storage.async_remove_project(project_id)
    coordinator.refresh_state_tracking()
    coordinator.async_sync_entities()
    await coordinator.async_request_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_rule_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/add."""
    name = msg["name"]
    conditions, errors = _parse_conditions(msg.get("conditions", []))
    if errors:
        connection.send_error(msg["id"], "invalid_conditions", "; ".join(errors))
        return

    try:
        # Before anything else: no await once the id is chosen
        actions = await _parse_rule_actions(hass, msg)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_actions", str(err))
        return
    project_id = msg["project_id"]
    if project_id not in storage.projects:
        connection.send_error(msg["id"], "not_found", f"Project '{project_id}' not found")
        return
    refs_error = _scenarios_error(storage, project_id, msg)
    if refs_error:
        connection.send_error(msg["id"], *refs_error)
        return
    # New rules belong to every scenario of the project unless told otherwise.
    scenario_ids = list(msg.get("scenario_ids", storage.scenarios_of(project_id)))
    notify = parse_rule_notify(msg.get("notify"))
    unknown = _unknown_channels(storage, notify)
    if unknown:
        connection.send_error(msg["id"], "unknown_channel", ", ".join(unknown))
        return

    rule = Rule(
        id=_unique_id(scoped_id(project_id, _sanitize_id(name)), storage.rules),
        name=name,
        project_id=project_id,
        enabled=msg.get("enabled", True),
        priority=msg.get("priority", 10),
        condition_operator=msg.get("condition_operator", "and"),
        # Without explicit groups the operator applies inside the single group.
        group_operators=list(msg.get("group_operators") or [msg.get("condition_operator", "and")]),
        conditions=conditions,
        scenario_ids=scenario_ids,
        independent=msg.get("independent", False),
        safety=bool(msg.get("safety", False)) and not msg.get("no_action", False),
        no_action=bool(msg.get("no_action", False)),
        manual_rearm=bool(msg.get("manual_rearm", False))
        and bool(msg.get("safety", False)) and not msg.get("no_action", False),
        notify=notify,
        **actions,
    )
    targets_error = _targets_error(hass, storage, rule)
    if targets_error:
        connection.send_error(msg["id"], *targets_error)
        return
    if "priority" in msg:
        await storage.async_add_rule(rule)
    else:
        # A new rule goes to the bottom of its part of the list with its own priority
        # (a shared default priority made its place depend on the id).
        order = storage.rule_order(project_id)
        await storage.async_add_rule(rule, save=False)
        storage.renumber_priorities([*order, rule.id])
        await storage.async_save()
    await _async_prepare_ha_conditions(coordinator)
    coordinator.refresh_state_tracking()
    await coordinator.async_request_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_rule_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/update."""
    rule_id = msg["rule_id"]
    try:
        # Before reading the rule: no await until it is stored
        actions = await _parse_rule_actions(hass, msg, storage.rules.get(rule_id))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_actions", str(err))
        return
    existing = storage.rules.get(rule_id)
    if existing is None:
        connection.send_error(msg["id"], "not_found", f"Rule '{rule_id}' not found")
        return

    # Parse conditions if provided
    conditions = existing.conditions
    if "conditions" in msg:
        conditions, errors = _parse_conditions(msg["conditions"])
        if errors:
            connection.send_error(msg["id"], "invalid_conditions", "; ".join(errors))
            return

    group_operators = existing.effective_group_operators()
    if "group_operators" in msg:
        group_operators = list(msg["group_operators"]) or ["and"]
    elif "condition_operator" in msg and len(existing.condition_groups()) <= 1:
        # Legacy clients: the operator of a single-group rule is its group's.
        group_operators = [msg["condition_operator"], *group_operators[1:]]

    refs_error = _scenarios_error(storage, existing.project_id, msg)
    if refs_error:
        connection.send_error(msg["id"], *refs_error)
        return
    scenario_ids = list(msg["scenario_ids"]) if "scenario_ids" in msg else existing.scenario_ids
    notify = parse_rule_notify(msg["notify"]) if "notify" in msg else existing.notify
    # A channel removed from the settings may stay named by a saved rule
    unknown = [c for c in _unknown_channels(storage, notify)
               if not any(c in n["channels"] for n in existing.notify)]
    if unknown:
        connection.send_error(msg["id"], "unknown_channel", ", ".join(unknown))
        return

    # The id follows a new name (only when the name actually changed: an
    # unchanged name keeps whatever id the rule has); references move with it
    name = msg.get("name", existing.name)
    new_id = rule_id
    if name != existing.name:
        new_id = _rule_id_for_name(rule_id, name, existing.project_id, storage.rules)
    updated = Rule(
        id=new_id,
        name=name,
        project_id=existing.project_id,
        enabled=msg.get("enabled", existing.enabled),
        priority=msg.get("priority", existing.priority),
        condition_operator=msg.get("condition_operator", existing.condition_operator),
        conditions=conditions,
        scenario_ids=scenario_ids,
        independent=msg.get("independent", existing.independent),
        group_operators=group_operators,
        # A "do nothing" rule is never a safety rule
        safety=(safety := bool(msg.get("safety", existing.safety))
                and not msg.get("no_action", existing.no_action)),
        no_action=bool(msg.get("no_action", existing.no_action)),
        # Manual re-arm only on a safety rule
        manual_rearm=bool(msg.get("manual_rearm", existing.manual_rearm)) and safety,
        notify=notify,
        **{"actions": existing.actions, "hold_ids": existing.hold_ids, **actions},
    )
    targets_error = _targets_error(hass, storage, updated, existing)
    if targets_error:
        connection.send_error(msg["id"], *targets_error)
        return
    if new_id != rule_id:
        await storage.async_rename_rule(rule_id, new_id, save=False)
        coordinator.rename_rule_references(rule_id, new_id)
        _LOGGER.info("Rule '%s' renamed: id %s -> %s", name, rule_id, new_id)
    if updated.independent == existing.independent:
        await storage.async_add_rule(updated)
    else:
        # It moves to the other part of the list: below the independent rules,
        # or above those that depend on the scenario
        await storage.async_add_rule(updated, save=False)
        storage.renumber_priorities(storage.rule_order(updated.project_id))
        await storage.async_save()
    await _async_prepare_ha_conditions(coordinator)
    coordinator.refresh_state_tracking()
    await coordinator.async_request_refresh()
    response = _build_config_response(storage, coordinator)
    if new_id != rule_id:
        response["renamed_rule"] = {"from": rule_id, "to": new_id}
    connection.send_result(msg["id"], response)


async def ws_rule_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/delete."""
    rule_id = msg["rule_id"]
    if rule_id not in storage.rules:
        connection.send_error(msg["id"], "not_found", f"Rule '{rule_id}' not found")
        return

    await storage.async_remove_rule(rule_id)
    coordinator.executor.forget_rule(rule_id)
    coordinator.refresh_state_tracking()
    await coordinator.async_request_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_rule_reorder(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/reorder.

    Array position determines priority: first = highest priority.
    Top of the list wins over bottom. Each project has its own order.
    """
    rule_ids: list[str] = list(dict.fromkeys(msg["rule_ids"]))  # drop duplicates
    rules_data = storage._data.get("rules", {})

    unknown = _missing_ids(rule_ids, rules_data)
    if unknown:
        connection.send_error(
            msg["id"], "not_found", f"Unknown rule(s): {', '.join(unknown)}"
        )
        return

    projects = {rules_data[rid]["project_id"] for rid in rule_ids}
    if len(projects) > 1:
        connection.send_error(
            msg["id"], "several_projects", "The rules belong to several projects"
        )
        return

    # Rules missing from a partial list keep their relative order below the
    # given ones, so no two rules end up sharing a priority.
    for project_id in projects:
        rest = [rid for rid in storage.rule_order(project_id) if rid not in rule_ids]
        storage.renumber_priorities([*rule_ids, *rest])

    storage._invalidate_cache()
    await storage.async_save()
    await coordinator.async_request_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


# Rule names: shown in entity states (max 255 chars), keep them readable
RULE_NAME_MAX = 100
_RULE_NAME = vol.All(str, vol.Length(min=1, max=RULE_NAME_MAX))
# Project and scenario names: trimmed, never blank
_NAME = vol.All(str, vol.Strip, vol.Length(min=1, max=100))


def _copy_name(base: str, rules: dict[str, Any]) -> str:
    """base, or base plus " 2", " 3"... when a rule already has that name."""
    taken = {getattr(rule, "name", None) for rule in rules.values()}
    if base not in taken:
        return base
    counter = 2
    while f"{base} {counter}" in taken:
        counter += 1
    return f"{base} {counter}"


async def ws_rule_duplicate(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/duplicate.

    The copy is placed right below the original and created active: with the
    same conditions it never wins over the original until it is edited.
    """
    rule_id = msg["rule_id"]
    original = storage.rules.get(rule_id)
    if original is None:
        connection.send_error(msg["id"], "not_found", f"Rule '{rule_id}' not found")
        return
    base = (msg.get("name") or "").strip() or f"{original.name} - copy"
    # Leave room for a " 99" uniqueness suffix within the name limit
    base = base[: RULE_NAME_MAX - 3].rstrip()
    name = _copy_name(base, storage.rules_of(original.project_id))
    new_id = _unique_id(scoped_id(original.project_id, _sanitize_id(name)), storage.rules)
    await storage.async_duplicate_rule(rule_id, new_id, name)
    await _async_prepare_ha_conditions(coordinator)
    coordinator.refresh_state_tracking()
    await coordinator.async_request_refresh()
    response = _build_config_response(storage, coordinator)
    response["new_rule_id"] = new_id
    connection.send_result(msg["id"], response)


async def ws_rule_preview_conditions(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rule/preview_conditions.

    Live preview for the rule editor: evaluate each given condition against the
    current state and return whether it matches plus the raw actual value.
    Read-only, no mutation.
    """
    conditions, errors = _parse_conditions(msg.get("conditions", []))
    if errors:
        connection.send_error(msg["id"], "invalid_conditions", "; ".join(errors))
        return
    await _async_prepare_ha_conditions(coordinator, conditions)
    results = [coordinator.engine.preview_condition(c, msg.get("project_id")) for c in conditions]
    connection.send_result(msg["id"], {"results": results})


async def _async_prepare_ha_conditions(
    coordinator: RulesCoordinator, conditions: list[Condition] | None = None
) -> None:
    """Compile native HA conditions so their status/preview is current."""
    engine = getattr(coordinator, "engine", None)
    prepare = getattr(engine, "async_prepare_ha_conditions", None)
    if prepare is None:
        return
    try:
        await prepare(conditions)
    except TypeError:
        pass  # mocked engine in tests


async def ws_condition_validate(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/condition/validate.

    Validates a native Home Assistant condition given as YAML text or as a
    config dict (read-only, nothing is stored). Returns the parsed config, a
    YAML rendering of it, the referenced entities (and those that do not
    exist), the validation error if any, and whether it is met right now.
    """
    yaml_error = None
    if "yaml" in msg:
        text = msg["yaml"]
        config, yaml_error = hac.parse_yaml(text)
    else:
        config = msg.get("config")
        text = hac.dump_yaml(config) if isinstance(config, dict) else ""

    response: dict[str, Any] = {
        "valid": False,
        "config": config,
        "yaml": text,
        "error": None,
        "error_code": None,
        "error_line": None,
        "error_column": None,
        "entities": [],
        "unknown_entities": [],
        "matched": None,
    }
    if yaml_error:
        response.update(
            error=yaml_error["detail"], error_code=yaml_error["code"],
            error_line=yaml_error["line"], error_column=yaml_error["column"],
        )
        connection.send_result(msg["id"], response)
        return

    compiled = await hac.async_compile(hass, config)
    entities = sorted(compiled.entities)
    response.update(
        valid=compiled.valid,
        error=compiled.error,
        error_code=compiled.error_code,
        entities=entities,
        unknown_entities=[e for e in entities if hass.states.get(e) is None],
        matched=hac.evaluate(hass, compiled) if compiled.valid else None,
    )
    connection.send_result(msg["id"], response)


async def ws_scenario_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/scenario/add."""
    name = msg["name"]
    project_id = msg["project_id"]
    if project_id not in storage.projects:
        connection.send_error(msg["id"], "not_found", f"Project '{project_id}' not found")
        return
    if _scenario_name_taken(storage, project_id, name):
        connection.send_error(msg["id"], "name_taken", name)
        return
    rules_disabled = msg.get("rules_disabled", [])
    unknown = _missing_ids(rules_disabled, storage.rules_of(project_id))
    if unknown:
        connection.send_error(
            msg["id"], "not_found", f"Unknown rule(s): {', '.join(unknown)}"
        )
        return
    scenario = Scenario(
        id=_unique_id(scoped_id(project_id, _sanitize_id(name)), storage.scenarios),
        name=name,
        project_id=project_id,
        icon=msg.get("icon", "mdi:home"),
        rules_disabled=rules_disabled,
    )
    await storage.async_add_scenario(scenario)
    await coordinator.async_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_scenario_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/scenario/update."""
    scenario_id = msg["scenario_id"]
    existing = storage.scenarios.get(scenario_id)
    if existing is None:
        connection.send_error(msg["id"], "not_found", f"Scenario '{scenario_id}' not found")
        return

    name = msg.get("name", existing.name)
    if _scenario_name_taken(storage, existing.project_id, name, ignore=scenario_id):
        connection.send_error(msg["id"], "name_taken", name)
        return
    if "rules_disabled" in msg:
        unknown = _missing_ids(msg["rules_disabled"], storage.rules_of(existing.project_id))
        if unknown:
            connection.send_error(
                msg["id"], "not_found", f"Unknown rule(s): {', '.join(unknown)}"
            )
            return

    updated = Scenario(
        id=scenario_id,
        name=name,
        project_id=existing.project_id,
        icon=msg.get("icon", existing.icon),
        rules_disabled=msg.get("rules_disabled", existing.rules_disabled),
    )
    await storage.async_add_scenario(updated)
    if msg.get("activate"):
        await storage.async_activate_scenario(scenario_id)
    await coordinator.async_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_scenario_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/scenario/delete.

    A project always has one active scenario: the active one (so the last
    one too) is refused, another has to be activated first.
    """
    scenario_id = msg["scenario_id"]
    existing = storage.scenarios.get(scenario_id)
    if existing is None:
        connection.send_error(msg["id"], "not_found", f"Scenario '{scenario_id}' not found")
        return
    if storage.active_scenario_of(existing.project_id) == scenario_id:
        connection.send_error(msg["id"], "scenario_active", existing.name)
        return

    await storage.async_remove_scenario(scenario_id)
    await coordinator.async_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_settings_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/settings/update."""
    for key in GLOBAL_SETTING_KEYS:
        if key in msg:
            setattr(storage, key, msg[key])

    await storage.async_save()
    coordinator.refresh_state_tracking()
    await coordinator.async_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


async def ws_channel_test(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/channel/test: answers once the message is sent."""
    try:
        error = await coordinator.notifier.async_test(msg["channel_id"])
    except KeyError:
        connection.send_error(msg["id"], "unknown_channel", msg["channel_id"])
        return
    connection.send_result(msg["id"], {"error": error})


async def ws_rearm(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/rearm (all latched targets without target_ids)."""
    result = coordinator.rearm(msg.get("target_ids"))
    if result["rearmed"]:
        await coordinator.async_request_refresh()
    response = _build_config_response(storage, coordinator)
    response["rearm"] = result
    connection.send_result(msg["id"], response)


async def ws_get_log(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/log."""
    if not coordinator.log_storage:
        connection.send_result(msg["id"], {"entries": []})
        return
    entries = coordinator.log_storage.get_entries(
        event_type=msg.get("event_type"),
        project_id=msg.get("project_id"),
        limit=msg.get("limit", 500),
    )
    connection.send_result(msg["id"], {"entries": entries})


async def ws_clear_log(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/log/clear."""
    if coordinator.log_storage:
        await coordinator.log_storage.async_clear()
    connection.send_result(msg["id"], {"success": True})


async def ws_export_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/export: the whole configuration, or a part of it."""
    try:
        data = storage.get_export_data(msg.get("projects"), general=msg["general"])
    except KeyError as err:
        connection.send_error(msg["id"], "not_found", f"Project '{err.args[0]}' not found")
        return
    connection.send_result(msg["id"], {"data": data})


_MAX_IMPORT_ENTRIES = 1000


async def ws_import_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    storage: RulesStorage,
    coordinator: RulesCoordinator,
) -> None:
    """Handle project_rules/import.

    With projects: only these are added or replaced (and the general
    configuration, with general). Without: everything is replaced.
    """
    data = msg["data"]
    # Guard against oversized payloads that would block the event loop in deepcopy.
    total_entries = sum(
        len(data.get(k, {})) if isinstance(data.get(k), dict) else 0
        for k in ("projects", "rules", "scenarios")
    )
    if total_entries > _MAX_IMPORT_ENTRIES:
        connection.send_error(msg["id"], "too_large", "Import payload exceeds entry limits")
        return
    try:
        if "projects" in msg:
            await storage.async_import_selection(
                data, msg["projects"], general=msg["general"],
                on_replaced=coordinator.executor.reset_projects,
            )
        else:
            await storage.async_import_data(data, coordinator.executor.reset)
    except TargetConflictError as err:
        connection.send_error(msg["id"], "target_conflict", str(err))
        return
    except (ValueError, TypeError) as err:
        connection.send_error(msg["id"], "invalid_data", str(err))
        return
    coordinator.refresh_state_tracking()
    coordinator.async_sync_entities()
    await coordinator.async_request_refresh()
    connection.send_result(msg["id"], _build_config_response(storage, coordinator))


@callback
def ws_subscribe_updates(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle project_rules/subscribe -- push a message on every data update.

    Uses a dispatcher signal (not a bus event) so updates are not written to
    the recorder database, and the subscription survives entry reloads.
    """

    @callback
    def _forward() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_DATA_UPDATED, _forward
    )
    connection.send_result(msg["id"])


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def async_setup_api(
    hass: HomeAssistant,
    storage: RulesStorage,
    coordinator: RulesCoordinator,
    version: str = "0",
) -> None:
    """Register all WebSocket commands.

    version comes from the integration manifest, resolved by the caller so no
    file is read inside the event loop.
    """
    coordinator.version = version

    # Command definitions: (command_type, handler, extra_schema)
    commands: list[tuple[str, Any, dict[str, Any]]] = [
        (
            f"{DOMAIN}/config",
            ws_get_config,
            {},
        ),
        (
            f"{DOMAIN}/project/add",
            ws_project_add,
            {
                vol.Required("name"): _NAME,
                vol.Optional("icon"): str,
            },
        ),
        (
            f"{DOMAIN}/project/update",
            ws_project_update,
            {
                vol.Required("project_id"): str,
                vol.Optional("name"): _NAME,
                vol.Optional("icon"): str,
                vol.Optional("enabled"): bool,
                vol.Optional("scenario_mode"): vol.In(SCENARIO_MODES),
                vol.Optional("scenario_selection"): vol.All(list, vol.Length(max=MAX_SCENARIO_CHOICES)),
                vol.Optional("default_scenario_id"): vol.Any(None, str),
                vol.Optional("notify"): vol.Any(None, dict),
                vol.Optional("manual_pause"): vol.Any(None, dict),
            },
        ),
        (
            f"{DOMAIN}/target/resume",
            ws_target_resume,
            {vol.Required("target_id"): str},
        ),
        (
            f"{DOMAIN}/target/execute",
            ws_target_execute,
            {vol.Required("target_id"): str},
        ),
        (
            f"{DOMAIN}/rule/execute",
            ws_rule_execute,
            {
                vol.Required("rule_id"): str,
            },
        ),
        (
            f"{DOMAIN}/command/services",
            ws_command_services,
            {},
        ),
        (
            f"{DOMAIN}/project/delete",
            ws_project_delete,
            {
                vol.Required("project_id"): str,
            },
        ),
        (
            f"{DOMAIN}/rule/add",
            ws_rule_add,
            {
                vol.Required("project_id"): str,
                vol.Required("name"): _RULE_NAME,
                vol.Optional("enabled"): bool,
                vol.Optional("priority"): int,
                vol.Optional("condition_operator"): vol.In(["and", "or"]),
                vol.Optional("group_operators"): vol.All(
                    [vol.In(["and", "or"])], vol.Length(max=MAX_CONDITION_GROUPS)
                ),
                vol.Optional("conditions"): list,
                vol.Optional("scenario_ids"): [str],
                vol.Optional("independent"): bool,
                vol.Optional("safety"): bool,
                vol.Optional("no_action"): bool,
                vol.Optional("manual_rearm"): bool,
                vol.Optional("actions"): list,
                vol.Optional("hold_ids"): list,
                # A single mapping: former format
                vol.Optional("notify"): vol.Any(None, dict, [dict]),
            },
        ),
        (
            f"{DOMAIN}/rule/update",
            ws_rule_update,
            {
                vol.Required("rule_id"): str,
                vol.Optional("name"): _RULE_NAME,
                vol.Optional("enabled"): bool,
                vol.Optional("priority"): int,
                vol.Optional("condition_operator"): vol.In(["and", "or"]),
                vol.Optional("group_operators"): vol.All(
                    [vol.In(["and", "or"])], vol.Length(max=MAX_CONDITION_GROUPS)
                ),
                vol.Optional("conditions"): list,
                vol.Optional("scenario_ids"): [str],
                vol.Optional("independent"): bool,
                vol.Optional("safety"): bool,
                vol.Optional("no_action"): bool,
                vol.Optional("manual_rearm"): bool,
                vol.Optional("actions"): list,
                vol.Optional("hold_ids"): list,
                # A single mapping: former format
                vol.Optional("notify"): vol.Any(None, dict, [dict]),
            },
        ),
        (
            f"{DOMAIN}/rule/delete",
            ws_rule_delete,
            {
                vol.Required("rule_id"): str,
            },
        ),
        (
            f"{DOMAIN}/rule/duplicate",
            ws_rule_duplicate,
            {
                vol.Required("rule_id"): str,
                vol.Optional("name"): vol.All(str, vol.Length(max=200)),  # truncated below
            },
        ),
        (
            f"{DOMAIN}/rule/reorder",
            ws_rule_reorder,
            {
                vol.Required("rule_ids"): [str],
            },
        ),
        (
            f"{DOMAIN}/rule/preview_conditions",
            ws_rule_preview_conditions,
            {
                vol.Optional("conditions"): list,
                vol.Optional("project_id"): str,
            },
        ),
        (
            f"{DOMAIN}/condition/validate",
            ws_condition_validate,
            {
                vol.Exclusive("yaml", "source"): str,
                vol.Exclusive("config", "source"): vol.Any(dict, None),
            },
        ),
        (
            f"{DOMAIN}/scenario/add",
            ws_scenario_add,
            {
                vol.Required("project_id"): str,
                vol.Required("name"): _NAME,
                vol.Optional("icon"): str,
                vol.Optional("rules_disabled"): [str],
            },
        ),
        (
            f"{DOMAIN}/scenario/update",
            ws_scenario_update,
            {
                vol.Required("scenario_id"): str,
                vol.Optional("name"): _NAME,
                vol.Optional("icon"): str,
                vol.Optional("rules_disabled"): [str],
                vol.Optional("activate"): bool,
            },
        ),
        (
            f"{DOMAIN}/scenario/delete",
            ws_scenario_delete,
            {
                vol.Required("scenario_id"): str,
            },
        ),
        (
            f"{DOMAIN}/settings/update",
            ws_settings_update,
            {
                # Same bounds as the import (storage.SETTING_VALIDATORS)
                **{vol.Optional(key): validator for key, validator in SETTING_VALIDATORS.items()},
            },
        ),
        (
            f"{DOMAIN}/channel/test",
            ws_channel_test,
            {
                vol.Required("channel_id"): str,
            },
        ),
        (
            f"{DOMAIN}/rearm",
            ws_rearm,
            {
                vol.Optional("target_ids"): [str],
            },
        ),
        (
            f"{DOMAIN}/log",
            ws_get_log,
            {
                vol.Optional("event_type"): str,
                vol.Optional("project_id"): str,
                vol.Optional("limit"): vol.All(int, vol.Range(min=1, max=2000)),
            },
        ),
        (
            f"{DOMAIN}/log/clear",
            ws_clear_log,
            {},
        ),
        (
            f"{DOMAIN}/export",
            ws_export_config,
            {
                vol.Optional("projects"): [str],
                vol.Optional("general", default=True): bool,
            },
        ),
        (
            f"{DOMAIN}/import",
            ws_import_config,
            {
                vol.Required("data"): dict,
                vol.Optional("projects"): [str],
                vol.Optional("general", default=True): bool,
            },
        ),
    ]

    # Read-only commands stay accessible to all authenticated HA users.
    # Every other command (writes, log clear, export, import, re-arm) requires
    # admin privileges -- the sidebar panel is admin-only, so the WS API must
    # mirror that gate to prevent privilege escalation via Long-Lived Tokens.
    read_only_commands = frozenset({f"{DOMAIN}/config", f"{DOMAIN}/log"})

    for command_type, handler_fn, extra_schema in commands:
        # Closure to bind storage and coordinator with async_response decorator
        def _make_handler(fn: Any, ct: str) -> Any:
            @websocket_api.async_response
            async def _handler(
                hass: HomeAssistant,
                connection: websocket_api.ActiveConnection,
                msg: dict[str, Any],
            ) -> None:
                # After the entry was unloaded (and not set up again, which
                # re-registers these commands) the bound storage/coordinator
                # are dead: refuse instead of mutating and saving them.
                entry = getattr(coordinator, "config_entry", None)
                state = getattr(entry, "state", None)
                if isinstance(state, ConfigEntryState) and state is not ConfigEntryState.LOADED:
                    connection.send_error(
                        msg["id"], "not_loaded", f"{NAME} is not loaded"
                    )
                    return
                await fn(hass, connection, msg, storage, coordinator)
            if ct not in read_only_commands:
                return websocket_api.require_admin(_handler)
            return _handler

        schema = websocket_api.BASE_COMMAND_MESSAGE_SCHEMA.extend(
            {vol.Required("type"): command_type, **extra_schema}
        )
        websocket_api.async_register_command(
            hass, command_type, _make_handler(handler_fn, command_type), schema
        )

    websocket_api.async_register_command(
        hass,
        f"{DOMAIN}/subscribe",
        ws_subscribe_updates,
        websocket_api.BASE_COMMAND_MESSAGE_SCHEMA.extend(
            {vol.Required("type"): f"{DOMAIN}/subscribe"}
        ),
    )
