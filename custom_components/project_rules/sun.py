"""Sun position calculations for Project Rules."""
from __future__ import annotations

import logging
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
        return (float(azimuth_val), float(elevation_val))
    except (ValueError, TypeError) as err:
        _LOGGER.error("Error reading sun position: %s", err)
        return None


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


def get_sunrise_time(hass: HomeAssistant) -> float | None:
    """Get today's sunrise time as timestamp."""
    sunrise = get_astral_event_date(hass, SUN_EVENT_SUNRISE, dt_util.now())
    if sunrise is None:
        return None
    return sunrise.timestamp()


def get_sunset_time(hass: HomeAssistant) -> float | None:
    """Get today's sunset time as timestamp."""
    sunset = get_astral_event_date(hass, SUN_EVENT_SUNSET, dt_util.now())
    if sunset is None:
        return None
    return sunset.timestamp()


def get_dawn_time(hass: HomeAssistant) -> float | None:
    """Get today's dawn (civil twilight start, sun 6 deg below horizon)."""
    return get_sun_event_time(hass, SUN_EVENT_DAWN)


def get_dusk_time(hass: HomeAssistant) -> float | None:
    """Get today's dusk (civil twilight end, sun 6 deg below horizon)."""
    return get_sun_event_time(hass, SUN_EVENT_DUSK)
