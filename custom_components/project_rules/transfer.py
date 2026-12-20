"""Notification channels of an export or import limited to some projects.

Without the general configuration, only the name and the type of the channels
travel (their recipient or data may be private, and make no sense in another
installation)."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .models import NotifyChannel, parse_channels, same_name


def _notifications(rules: Iterable[dict[str, Any]], projects: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Everything that names channels in (normalised) rules and projects."""
    result = [notify for rule in rules for notify in rule.get("notify") or []]
    return result + [project["notify"] for project in projects if project.get("notify")]


def used_channels(rules: Iterable[dict[str, Any]], projects: Iterable[dict[str, Any]]) -> set[str]:
    """Ids of the channels named by rules and projects."""
    return {c for notify in _notifications(rules, projects) for c in notify["channels"]}


def replace_channels(
    rules: Iterable[dict[str, Any]], projects: Iterable[dict[str, Any]], ids: dict[str, str]
) -> None:
    """Name other channels in rules and projects (in place)."""
    for notify in _notifications(rules, projects):
        notify["channels"] = list(dict.fromkeys(ids.get(c, c) for c in notify["channels"]))


def channel_stub(channel: dict[str, Any]) -> dict[str, Any]:
    """Channel to complete: its name and type only, disabled."""
    return {"id": channel["id"], "name": channel["name"], "kind": channel["kind"], "enabled": False}


def merge_channels(
    local: list[dict[str, Any]], imported: list[dict[str, Any]], *, update: bool
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Add imported channels to those of this installation.

    The same channel is found by its id, else by its name and type. update:
    it takes the imported settings; otherwise it stays as it is, and a new
    channel is only a stub. Every local channel is kept. Returns the channels
    and, for those found, the local id of each imported one.
    """
    result = [dict(channel) for channel in local]
    by_id = {channel["id"]: channel for channel in result}
    # A channel is never taken for two imported ones
    free = [c for c in result if c["id"] not in {i["id"] for i in imported}]
    ids: dict[str, str] = {}
    for channel in imported:
        match = by_id.get(channel["id"]) or next(
            (c for c in free if c["kind"] == channel["kind"] and same_name(c["name"], channel["name"])),
            None,
        )
        if match is None:
            new = dict(channel if update else channel_stub(channel))
            new["name"] = _free_name(channel["name"], result)
            result.append(new)
            continue
        free = [c for c in free if c is not match]
        ids[channel["id"]] = match["id"]
        # Never erase a recipient with a channel that has none
        if update and NotifyChannel.from_dict(channel).complete:
            others = [c for c in result if c is not match]
            match.update({**channel, "id": match["id"], "name": _free_name(channel["name"], others)})
    return parse_channels(result), ids


def _free_name(name: str, channels: list[dict[str, Any]]) -> str:
    """The name, with a number when another channel has it."""
    result, counter = name, 2
    while any(same_name(c["name"], result) for c in channels):
        result = f"{name} {counter}"
        counter += 1
    return result
