"""Start notification sent after a delay, end notification right away."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from custom_components.project_rules import api
from custom_components.project_rules import coordinator as coordinator_mod
from custom_components.project_rules.const import NOTIFY_SINCE_KEY
from custom_components.project_rules.models import parse_rule_notify
from tests.test_notify_selection import LIGHT, _when, home  # noqa: F401

ON = [{"service": "light.turn_on", "entity_ids": [LIGHT]}]
BLOCKED = {"channels": ["phone"], "on_start": True, "on_end": True, "start_delay": 15,
           "message": "Bloqué depuis {minutes} min", "message_end": "Repris après {minutes} min"}


@pytest.fixture
def clock():
    now = [1_000_000.0]
    with patch.object(coordinator_mod, "_wall_now", side_effect=lambda: now[0]):
        yield now


async def _later(home, clock, minutes: float) -> None:  # noqa: F811
    clock[0] += minutes * 60
    await home.cycle()


def _messages(home) -> list[str]:  # noqa: F811
    return [n[1]["message"] for n in home.notified()]


class TestParse:
    def test_delay(self) -> None:
        [n] = parse_rule_notify([{"channels": ["a"], "start_delay": "15"}])
        assert n["start_delay"] == 15
        for raw, expected in ((None, 0), ("x", 0), (-5, 0), (5000, 1440), (12.7, 12)):
            assert parse_rule_notify([{"channels": ["a"], "start_delay": raw}])[0]["start_delay"] == expected
        # Only the start has a delay
        [n] = parse_rule_notify([{"channels": ["a"], "on_start": False, "on_end": True, "start_delay": 9}])
        assert n["start_delay"] == 0


class TestDelay:
    @pytest.mark.asyncio
    async def test_sent_if_still_acting_end_right_away(self, home, clock) -> None:  # noqa: F811
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[BLOCKED])
        await home.set("input_boolean.bloque", "on")
        assert _messages(home) == []
        await _later(home, clock, 14.9)
        assert _messages(home) == []
        await _later(home, clock, 0.1)
        assert _messages(home) == ["Bloqué depuis 15 min"]
        await _later(home, clock, 30)
        assert _messages(home) == []
        await home.set("input_boolean.bloque", "off")
        assert _messages(home) == ["Repris après 45 min"]
        assert NOTIFY_SINCE_KEY not in home.storage._data or home.storage._data[NOTIFY_SINCE_KEY] == {}

    @pytest.mark.asyncio
    async def test_woken_at_the_end_of_the_delay(self, home, clock) -> None:  # noqa: F811
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[BLOCKED])
        with patch.object(coordinator_mod, "async_track_point_in_utc_time") as track:
            await home.set("input_boolean.bloque", "on")
            when = track.call_args.args[2].timestamp()
            assert clock[0] + 15 * 60 < when < clock[0] + 15 * 60 + 1
            # Stopped: the wait is cancelled
            cancel = track.return_value
            await home.set("input_boolean.bloque", "off")
            cancel.assert_called()
            assert home.coordinator._unsub_notify_delay is None

    @pytest.mark.asyncio
    async def test_stopped_before_the_delay(self, home, clock) -> None:  # noqa: F811
        """The start is not sent; the end is, with no condition on the start."""
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[BLOCKED])
        await home.set("input_boolean.bloque", "on")
        await _later(home, clock, 8)
        await home.set("input_boolean.bloque", "off")
        assert _messages(home) == ["Repris après 8 min"]
        await _later(home, clock, 20)
        assert _messages(home) == []
        # Acting again: the delay starts from zero
        await home.set("input_boolean.bloque", "on")
        await _later(home, clock, 14)
        assert _messages(home) == []
        await _later(home, clock, 1)
        assert _messages(home) == ["Bloqué depuis 15 min"]

    @pytest.mark.asyncio
    async def test_several_delays(self, home, clock) -> None:  # noqa: F811
        now = {"channels": ["phone"], "message": "Tout de suite ({minutes})"}
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[
            now, BLOCKED, {**BLOCKED, "start_delay": 60, "on_end": False}])
        await home.set("input_boolean.bloque", "on")
        assert _messages(home) == ["Tout de suite (0)"]
        # Missed moments (Home Assistant stopped) are sent at once
        await _later(home, clock, 90)
        assert _messages(home) == ["Bloqué depuis 15 min", "Bloqué depuis 60 min"]
        await home.cycle()
        assert _messages(home) == []

    @pytest.mark.asyncio
    async def test_end_without_known_start(self, home, clock) -> None:  # noqa: F811
        """Acting before an import: {minutes} unknown, the default end text is sent."""
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[
            BLOCKED, {"channels": ["phone"], "on_start": False, "on_end": True, "message_end": "Fin de {rule}"}])
        data = home.storage.get_export_data()
        await home.set("input_boolean.bloque", "on")
        await home.api(api.ws_import_config, data=data)
        await home.cycle()
        home.notified()
        await home.set("input_boolean.bloque", "off")
        assert _messages(home) == ["Bloquer : terminée", "Fin de Bloquer"]

    @pytest.mark.asyncio
    async def test_switched_off_meanwhile(self, home, clock) -> None:  # noqa: F811
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[BLOCKED])
        await home.set("input_boolean.bloque", "on")
        await home.api(api.ws_rule_update, rule_id="maison__bloquer", enabled=False)
        await _later(home, clock, 20)
        await home.api(api.ws_rule_update, rule_id="maison__bloquer", enabled=True)
        await _later(home, clock, 1)
        assert _messages(home) == []

    @pytest.mark.asyncio
    async def test_kept_after_a_restart_and_a_rename(self, home, clock) -> None:  # noqa: F811
        await home.rule("Bloquer", conditions=_when("input_boolean.bloque"), actions=ON, notify=[BLOCKED])
        await home.set("input_boolean.bloque", "on")
        assert home.storage._data[NOTIFY_SINCE_KEY] == {"maison__bloquer": [clock[0], 0]}
        await home.api(api.ws_rule_update, rule_id="maison__bloquer", name="Bloqué")
        [rule_id] = home.storage._data[NOTIFY_SINCE_KEY]
        assert home.storage.rules[rule_id].name == "Bloqué"
        await _later(home, clock, 16)
        assert _messages(home) == ["Bloqué depuis 15 min"]
        assert home.storage._data[NOTIFY_SINCE_KEY][rule_id][1] == 15
        # Damaged state: dropped, nothing sent
        home.storage._data[NOTIFY_SINCE_KEY][rule_id] = "x"
        await _later(home, clock, 60)
        assert _messages(home) == []
