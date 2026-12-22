"""Notifications of the rules and of the scenario changes.

The channels are defined once in the settings (NotifyChannel); rules and
projects only name them. A notification is not a target: it belongs to no
project, so the same channel serves every project.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context

from . import i18n
from .commands import render_data
from .const import LOG_EVENT_NOTIFY, NAME
from .models import (
    NOTIFY_KIND_ENTITY,
    NOTIFY_KIND_NOTIFY,
    NOTIFY_KIND_SATELLITE,
    NOTIFY_KIND_SERVICE,
    NOTIFY_KIND_TTS,
    NotifyChannel,
)

if TYPE_CHECKING:
    from .coordinator import RulesCoordinator

_LOGGER = logging.getLogger(__name__)

# A notification without answer for this long counts as failed (seconds)
NOTIFY_TIMEOUT = 30
# Longer when the answer may only come once the message has been spoken
VOICE_TIMEOUT = 120
_VOICE_KINDS = (NOTIFY_KIND_TTS, NOTIFY_KIND_SATELLITE, NOTIFY_KIND_SERVICE)

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def render(template: str, values: dict[str, str]) -> str:
    """Replace the {placeholders} of a text; unknown ones are left as they are."""
    return _PLACEHOLDER.sub(
        lambda m: values[m.group(1)] if m.group(1) in values else m.group(0), template
    )


def fill(value: Any, values: dict[str, str]) -> Any:
    """Data with the {placeholders} of its texts replaced."""
    if isinstance(value, dict):
        return {key: fill(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [fill(item, values) for item in value]
    return render(value, values) if isinstance(value, str) else value


class Notifier:
    """Send notifications through the channels of the settings."""

    def __init__(self, coordinator: RulesCoordinator) -> None:
        """Initialize the notifier."""
        self._coordinator = coordinator
        # A voice assistant refuses a message while it speaks: one at a time
        self._speaking: dict[str, asyncio.Lock] = {}

    @property
    def _hass(self) -> Any:
        return self._coordinator.hass

    def _channels(self) -> dict[str, NotifyChannel]:
        channels: dict[str, NotifyChannel] = {}
        for raw in self._coordinator.storage.notification_channels:
            try:
                channel = NotifyChannel.from_dict(raw)
            except ValueError as err:  # damaged store: logged, others still work
                _LOGGER.warning("Invalid notification channel %s: %s", raw, err)
                continue
            channels[channel.id] = channel
        return channels

    def entity_names(self, entity_ids: list[str]) -> str:
        """Friendly names of entities, comma separated."""
        names = []
        for entity_id in entity_ids:
            state = self._hass.states.get(entity_id)
            name = state.attributes.get("friendly_name") if state else None
            names.append(str(name) if name else entity_id)
        return ", ".join(names)

    def send(
        self,
        channel_ids: list[str],
        title: str,
        message: str,
        values: dict[str, str],
        log_data: dict[str, Any],
    ) -> list[asyncio.Task[Any]]:
        """Send a notification (in the background) through each channel."""
        tasks: list[asyncio.Task[Any]] = []
        title = render(title, values)
        message = render(message, values)
        channels = self._channels()
        for channel_id in channel_ids:
            channel = channels.get(channel_id)
            if channel is None:
                self._log(None, title, message, log_data, error="unknown channel", channel_id=channel_id)
                continue
            if not channel.enabled:
                continue  # on purpose: not an error
            tasks.append(self._coordinator.async_create_task(
                self._async_send(channel, title, message, log_data), "rules_notify"
            ))
        return tasks

    async def _async_send(
        self, channel: NotifyChannel, title: str, message: str, log_data: dict[str, Any]
    ) -> str | None:
        """Send through a channel and log it: why it failed, None when it worked."""
        if channel.kind == NOTIFY_KIND_SATELLITE:
            async with self._speaking.setdefault(channel.target, asyncio.Lock()):
                error = await self._async_call(channel, title, message)
        else:
            error = await self._async_call(channel, title, message)
        self._log(channel, title, message, log_data, error=error)
        return error

    async def async_test(self, channel_id: str) -> str | None:
        """Send a test message now: why it failed, None when it worked.

        A disabled channel can be tested before it is enabled. KeyError when
        the settings do not define the channel.
        """
        channel = self._channels()[channel_id]
        if not channel.complete:
            return "no recipient"
        message = render(default_text(self._coordinator, "notify_test"), {"channel": channel.name})
        return await self._async_send(channel, NAME, message, {})

    async def _async_call(self, channel: NotifyChannel, title: str, message: str) -> str | None:
        """Call the service of a channel: why it failed, None when it worked."""
        if missing := self._missing(channel):
            return f"{missing} not available"
        # The others still get the message, the log tells who did not
        absent = [e for e in channel.targets if not self._available(e)]
        if absent:
            channel = replace(channel, targets=[e for e in channel.targets if e not in absent])
        try:
            # Templates first: the title and the message are never run as one
            extra = fill(
                render_data(self._hass, channel.data, targets=True),
                {"title": title, "message": message},
            )
        except ValueError as err:
            return str(err)
        domain, service, data = channel.service_call(title, message, extra)
        if not self._hass.services.has_service(domain, service):
            return f"service {domain}.{service} not found"
        try:
            async with asyncio.timeout(
                VOICE_TIMEOUT if channel.kind in _VOICE_KINDS else NOTIFY_TIMEOUT
            ):
                await self._hass.services.async_call(
                    domain, service, data, blocking=True, context=Context()
                )
        except TimeoutError:
            return "no answer"
        except Exception as err:  # noqa: BLE001 -- reported in the log
            return str(err) or type(err).__name__
        return f"{', '.join(absent)} not available (sent to the others)" if absent else None

    def _available(self, entity_id: str) -> bool:
        state = self._hass.states.get(entity_id)
        return state is not None and state.state != STATE_UNAVAILABLE

    def _missing(self, channel: NotifyChannel) -> str | None:
        """Entity without which nothing is sent.

        Home Assistant skips it without any error: the log would tell the
        notification was sent.
        """
        if channel.kind in (NOTIFY_KIND_NOTIFY, NOTIFY_KIND_SERVICE):
            return None
        if channel.kind == NOTIFY_KIND_ENTITY:
            found = any(map(self._available, channel.targets))
            return None if found else ", ".join(channel.targets)
        if not self._available(channel.target):
            return channel.target
        if channel.players and not any(map(self._available, channel.players)):
            return ", ".join(channel.players)
        return None

    def _log(
        self,
        channel: NotifyChannel | None,
        title: str,
        message: str,
        log_data: dict[str, Any],
        *,
        error: str | None = None,
        channel_id: str | None = None,
    ) -> None:
        name = channel.name if channel else channel_id or "?"
        if error:
            _LOGGER.warning("Notification through '%s' failed: %s", name, error)
        data = {
            **log_data,
            "key": "notify_error" if error else "notify_sent",
            "channel": name,
            "title": title,
            "text": message,
        }
        if error:
            data["error"] = error
        self._coordinator._log(LOG_EVENT_NOTIFY, None, f"{name}: {message}", data)


def default_text(coordinator: RulesCoordinator, key: str) -> str:
    """Default title/message (with placeholders) in the language of Home Assistant."""
    return i18n.text(coordinator.hass, key)
