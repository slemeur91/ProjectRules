"""Ids of the rules and scenarios: each one starts with the id of its project.

"chauffage_rdc__confort": the same name can be used in several projects, and a
project keeps its ids wherever it is imported. A generated id never holds two
underscores in a row, so the separator cannot be part of a name. These ids are
never shown."""
from __future__ import annotations

from typing import Any

from .const import (
    FORMER_SCENARIOS_KEY,
    HANDLED_RULES_KEY,
    NOTIFIED_RULES_KEY,
    NOTIFY_SINCE_KEY,
    PAUSED_TARGETS_KEY,
    RULE_SINCE_KEY,
    SAFETY_LATCH_KEY,
    SCENARIO_CHOICE_KEY,
    SCENARIO_SINCE_KEY,
    STABLE_SINCE_KEY,
)

_SEPARATOR = "__"


def scoped_id(project_id: str, base: str) -> str:
    """Id of a rule or scenario of a project."""
    return f"{project_id}{_SEPARATOR}{base}"


def former_id(project_id: str, scoped: str) -> str:
    """Id without its project: what it was before the ids had one."""
    return scoped.removeprefix(scoped_id(project_id, ""))


def _new_ids(section: Any) -> dict[str, str]:
    """Former id -> new id of the entries whose id lacks their project."""
    result: dict[str, str] = {}
    if not isinstance(section, dict):
        return result
    taken = set(section)
    for key, entry in section.items():
        project_id = entry.get("project_id") if isinstance(entry, dict) else None
        if not isinstance(project_id, str) or key.startswith(scoped_id(project_id, "")):
            continue
        # The whole former id is kept: same order between rules of the same
        # priority, and automations naming a scenario by its id still work
        base = new = scoped_id(project_id, key)
        counter = 2
        while new in taken:
            new = f"{base}_{counter}"
            counter += 1
        taken.add(new)
        result[key] = new
    return result


def _rekey(mapping: Any, ids: dict[str, str]) -> Any:
    """Mapping whose keys are ids, in the same order."""
    if not isinstance(mapping, dict):
        return mapping
    return {ids.get(key, key): value for key, value in mapping.items()}


def _swap(container: Any, key: Any, ids: dict[str, str]) -> None:
    """Replace the id held by container[key] (in place, anything else is left)."""
    try:
        value = container[key]
    except (KeyError, IndexError, TypeError):
        return
    if isinstance(value, str) and value in ids:
        container[key] = ids[value]


def _swap_all(container: Any, ids: dict[str, str]) -> None:
    """Replace every id of a list, or every id that is a value of a mapping."""
    if isinstance(container, dict):
        for key in container:
            _swap(container, key, ids)
    elif isinstance(container, list):
        for index in range(len(container)):
            _swap(container, index, ids)


def _entries(container: Any) -> list[Any]:
    if isinstance(container, dict):
        return list(container.values())
    return container if isinstance(container, list) else []


def convert_ids(data: dict[str, Any]) -> bool:
    """Put the project in the ids of rules and scenarios (in place).

    data: a store (its runtime state follows, so nothing is sent again) or
    an imported configuration. Returns True if something changed.
    """
    rules, scenarios = _new_ids(data.get("rules")), _new_ids(data.get("scenarios"))
    if not rules and not scenarios:
        return False
    for section, ids in (("rules", rules), ("scenarios", scenarios)):
        data[section] = _rekey(data.get(section), ids)
        for new in ids.values():
            data[section][new]["id"] = new
    for rule in _entries(data.get("rules")):
        if isinstance(rule, dict):
            _swap_all(rule.get("scenario_ids"), scenarios)
    for scenario in _entries(data.get("scenarios")):
        if isinstance(scenario, dict):
            _swap_all(scenario.get("rules_disabled"), rules)
    for project in _entries(data.get("projects")):
        if isinstance(project, dict):
            _swap(project, "active_scenario_id", scenarios)
            _swap(project, "default_scenario_id", scenarios)
            for choice in _entries(project.get("scenario_selection")):
                _swap(choice, "scenario_id", scenarios)
    _convert_runtime(data, rules, scenarios)
    keep_former_scenarios(data, scenarios)
    return True


def keep_former_scenarios(data: dict[str, Any], former: Any) -> None:
    """Remember the former ids of the scenarios that exist (in place).

    Once several projects have a scenario of the same name, the former id
    alone no longer tells which one an automation means. The ids already
    remembered are replaced only by these.
    """
    scenarios = data.get("scenarios") or {}
    result: dict[str, str] = {}
    for ids in (data.get(FORMER_SCENARIOS_KEY), former):
        if isinstance(ids, dict):
            result.update({
                old: new for old, new in ids.items()
                if isinstance(new, str) and new in scenarios
            })
    if result:
        data[FORMER_SCENARIOS_KEY] = result
    else:
        data.pop(FORMER_SCENARIOS_KEY, None)


def _convert_runtime(
    data: dict[str, Any], rules: dict[str, str], scenarios: dict[str, str]
) -> None:
    """The state kept in the store follows the new ids (in place)."""
    _swap_all(data.get(SAFETY_LATCH_KEY), rules)
    _swap_all(data.get(HANDLED_RULES_KEY), rules)
    _swap_all(data.get(NOTIFIED_RULES_KEY), rules)
    _swap_all(data.get(SCENARIO_CHOICE_KEY), scenarios)
    if NOTIFY_SINCE_KEY in data:
        data[NOTIFY_SINCE_KEY] = _rekey(data[NOTIFY_SINCE_KEY], rules)
    for pause in _entries(data.get(PAUSED_TARGETS_KEY)):
        _swap(pause, "rule_id", rules)
    for entry in _entries(data.get(RULE_SINCE_KEY)):
        _swap(entry, 0, rules)
    for entry in _entries(data.get(SCENARIO_SINCE_KEY)):
        _swap(entry, 0, scenarios)
    for entry in _entries(data.get(STABLE_SINCE_KEY)):
        _swap(entry, 0, rules)
