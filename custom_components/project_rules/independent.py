"""Rules independent of the scenario: they apply whatever the active scenario.

They always come before the rules that depend on the scenario."""
from __future__ import annotations

from typing import Any

from .models import _to_bool


def _raw_order(entry: tuple[str, dict[str, Any]]) -> tuple[float, str]:
    """Order of a rule before this setting existed: priority, then id."""
    key, rule = entry
    try:
        priority = float(rule.get("priority", 10))
    except (TypeError, ValueError):
        priority = 10.0
    return (-priority, str(rule.get("id", key)))


def _everywhere(
    rule_id: str, rule: dict[str, Any], scenarios: dict[str, dict[str, Any]]
) -> bool:
    """Whether a rule applies in every scenario of its project."""
    if _to_bool(rule.get("safety"), False) and not _to_bool(rule.get("no_action"), False):
        return True
    ids = rule.get("scenario_ids")
    if isinstance(ids, list) and not all(sid in ids for sid in scenarios):
        return False
    return not any(
        isinstance(off := scenario.get("rules_disabled"), list) and rule_id in off
        for scenario in scenarios.values()
    )


def mark_independent_rules(data: dict[str, Any]) -> bool:
    """Choose the independent rules of a store or file older than the setting.

    In each project, the rules at the top of the list that apply in every
    scenario (in place). One placed below a rule of some scenarios only stays
    with them: moving it up would change which rule wins. Nothing is done with
    a single scenario, where every rule applies in all of them. Returns True
    if something changed.
    """
    rules, scenarios = data.get("rules"), data.get("scenarios")
    if not isinstance(rules, dict) or not isinstance(scenarios, dict):
        return False
    by_project: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for key, rule in rules.items():
        if isinstance(rule, dict) and isinstance(rule.get("project_id"), str):
            by_project.setdefault(rule["project_id"], []).append((key, rule))
    changed = False
    for project_id, entries in by_project.items():
        known = any("independent" in rule for _key, rule in entries)
        members = {
            key: scenario for key, scenario in scenarios.items()
            if isinstance(scenario, dict) and scenario.get("project_id") == project_id
        }
        top = not known and len(members) > 1
        for key, rule in sorted(entries, key=_raw_order):
            top = top and _everywhere(key, rule, members)
            if "independent" not in rule:
                # Chosen once: written even when False
                rule["independent"] = top
                changed = True
    return changed
