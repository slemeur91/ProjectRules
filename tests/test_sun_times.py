"""Hours of the sun given to the panel (time bars)."""
from __future__ import annotations

import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.util import dt as dt_util

from custom_components.project_rules import api, sun
from tests.test_executor import home  # noqa: F401

NOW = "custom_components.project_rules.sun.dt_util.now"
KEYS = {"dawn", "sunrise", "sunset", "dusk", "sunset_before", "dusk_before"}


@pytest.fixture
def place(hass):
    """Set where and when Home Assistant is."""
    zone = dt_util.DEFAULT_TIME_ZONE

    def _place(lat: float, lon: float, tz: str, day: tuple[int, int, int], hour: int = 12):
        hass.config.latitude, hass.config.longitude, hass.config.elevation = lat, lon, 0
        dt_util.set_default_time_zone(ZoneInfo(tz))
        hass.data.pop("astral_location_cache", None)
        return patch(NOW, return_value=datetime.datetime(*day, hour, tzinfo=ZoneInfo(tz)))

    yield _place
    dt_util.set_default_time_zone(zone)


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def test_same_hours_as_the_engine(hass, place) -> None:
    with place(48.85, 2.35, "Europe/Paris", (2026, 12, 28)):
        times = sun.get_sun_times(hass)
        assert set(times) == KEYS
        assert times["dawn"] < times["sunrise"] < times["sunset"] < times["dusk"]
        for key in ("dawn", "sunrise", "sunset", "dusk"):
            moment = dt_util.as_local(dt_util.utc_from_timestamp(sun.get_sun_event_time(hass, key)))
            assert _clock(times[key]) == moment.strftime("%H:%M")
        # Yesterday's evening, counted from today's midnight
        assert -1440 < times["sunset_before"] < times["dusk_before"] < 0
        assert abs(times["sunset"] - 1440 - times["sunset_before"]) <= 3


@pytest.mark.parametrize("day", [(2026, 3, 29), (2026, 10, 25)])
def test_change_of_time(hass, place, day) -> None:
    """Hours of the clock, also on the days of 23 and 25 hours."""
    with place(48.85, 2.35, "Europe/Paris", day):
        times = sun.get_sun_times(hass)
    assert 6 * 60 < times["sunrise"] < 8 * 60 and 17 * 60 < times["sunset"] < 21 * 60


def test_no_sunset(hass, place) -> None:
    with place(69.65, 18.96, "Europe/Oslo", (2026, 6, 21)):
        assert sun.get_sun_times(hass)["sunset"] is None


@pytest.mark.asyncio
async def test_given_to_the_panel(home) -> None:  # noqa: F811
    assert set(api._build_config_response(home.storage, home.coordinator)["sun_times"]) == KEYS


@pytest.mark.asyncio
async def test_error_does_not_block_the_panel(home) -> None:  # noqa: F811
    with patch.object(sun, "get_sun_event_time", side_effect=ValueError("no location")):
        assert api._build_config_response(home.storage, home.coordinator)["sun_times"] == {}
