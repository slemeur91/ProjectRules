"""Sun position calculations for Project Rules."""
from __future__ import annotations

import logging
import math
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
# The missing sun entity is reported once (it is read at every evaluation)
_warned: set[str] = set()

SUN_ENTITY_ID = "sun.sun"

# Astral event names (civil twilight: sun 6 degrees below the horizon)
SUN_EVENT_DAWN = "dawn"
SUN_EVENT_DUSK = "dusk"


def get_sun_position(hass: HomeAssistant) -> tuple[float, float] | None:
    """Get current sun azimuth and elevation.

    Returns:
        Tuple of (azimuth, elevation) in degrees, or None if unavailable.
    """
    sun_state = hass.states.get(SUN_ENTITY_ID)
    if sun_state is None:
        if SUN_ENTITY_ID not in _warned:
            _warned.add(SUN_ENTITY_ID)
            _LOGGER.warning("Sun entity not available")
        return None
    _warned.discard(SUN_ENTITY_ID)

    try:
        azimuth_val = sun_state.attributes.get("azimuth")
        elevation_val = sun_state.attributes.get("elevation")
        if azimuth_val is None or elevation_val is None:
            return None
        azimuth, elevation = float(azimuth_val), float(elevation_val)
    except (ValueError, TypeError) as err:
        _LOGGER.error("Error reading sun position: %s", err)
        return None
    if not (math.isfinite(azimuth) and math.isfinite(elevation)):
        return None
    return azimuth, elevation


def get_sun_event_time(
    hass: HomeAssistant, event: str, day_offset: int = 0
) -> float | None:
    """Get a sun event (sunrise/sunset) timestamp for today + day_offset days."""
    event_dt = get_astral_event_date(
        hass, event, dt_util.now() + timedelta(days=day_offset)
    )
    if event_dt is None:
        return None
    return event_dt.timestamp()


def get_sun_times(hass: HomeAssistant) -> dict[str, int | None]:
    """Sun events for the panel, in minutes since today's midnight (local clock).

    "..._before": yesterday's evening (negative), whose night ends today.
    None: the event does not happen (polar day or night).
    """
    today = dt_util.now().date()

    def _minutes(event: str, day_offset: int = 0) -> int | None:
        moment = get_sun_event_time(hass, event, day_offset)
        if moment is None:
            return None
        local = dt_util.as_local(dt_util.utc_from_timestamp(moment))
        return (local.date() - today).days * 1440 + local.hour * 60 + local.minute

    return {
        "dawn": _minutes(SUN_EVENT_DAWN),
        "sunrise": _minutes(SUN_EVENT_SUNRISE),
        "sunset": _minutes(SUN_EVENT_SUNSET),
        "dusk": _minutes(SUN_EVENT_DUSK),
        "sunset_before": _minutes(SUN_EVENT_SUNSET, -1),
        "dusk_before": _minutes(SUN_EVENT_DUSK, -1),
    }


def get_sunrise_time(hass: HomeAssistant) -> float | None:
    """Get today's sunrise time as timestamp."""
    return get_sun_event_time(hass, SUN_EVENT_SUNRISE)


def get_sunset_time(hass: HomeAssistant) -> float | None:
    """Get today's sunset time as timestamp."""
    return get_sun_event_time(hass, SUN_EVENT_SUNSET)


def get_dawn_time(hass: HomeAssistant) -> float | None:
    """Get today's dawn (civil twilight start, sun 6 deg below horizon)."""
    return get_sun_event_time(hass, SUN_EVENT_DAWN)


def get_dusk_time(hass: HomeAssistant) -> float | None:
    """Get today's dusk (civil twilight end, sun 6 deg below horizon)."""
    return get_sun_event_time(hass, SUN_EVENT_DUSK)
