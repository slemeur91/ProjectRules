"""Covers and valves that stop a little beside the position asked."""
from __future__ import annotations

import pytest
from homeassistant.core import State

from custom_components.project_rules import verify
from custom_components.project_rules.verify import Check
from tests.test_earlier_command import SENT, VOLET, _position, _two_rules, volet  # noqa: F401
from tests.test_executor import _action, _when
from tests.test_verify_pause import home  # noqa: F401

TILT = f"cover.set_cover_tilt_position {VOLET}"


def _tilt(position: int) -> list[dict]:
    return [_action("cover.set_cover_tilt_position", VOLET, data={"tilt_position": position})]


async def _sent(home, actions: list[dict]) -> None:  # noqa: F811
    await home.rule("A", conditions=_when("input.a"), actions=actions)
    await home.set("input.a", "on")
    assert home.sent()


def _verified(home) -> bool:  # noqa: F811
    watch = home.coordinator.executor._watches.get(VOLET)
    return watch is not None and watch.verified


class TestAccepted:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("stop", [40, 45, 55, 60])
    async def test_position(self, home, volet, stop) -> None:  # noqa: F811
        await _sent(home, _position(50))
        volet.report(stop)
        await home.later(11)
        assert _verified(home) and not volet.outside and home.sent() == []

    @pytest.mark.asyncio
    async def test_slats(self, home, volet) -> None:  # noqa: F811
        volet.report(0, tilt=0)
        await _sent(home, _tilt(50))
        volet.report(0, tilt=45)
        await home.later(11)
        assert _verified(home) and not volet.outside and home.sent() == []

    @pytest.mark.asyncio
    async def test_closed_but_for_a_few_percent(self, home, volet) -> None:  # noqa: F811
        await _sent(home, [_action("cover.close_cover", VOLET)])
        volet.report(4)
        await home.later(11)
        assert _verified(home) and not volet.outside and home.sent() == []

    @pytest.mark.asyncio
    async def test_still_moving_at_the_check(self, home, volet) -> None:  # noqa: F811
        await _sent(home, _position(50))
        volet.report(60, "closing")
        await home.later(11)
        assert not _verified(home)
        volet.report(46)
        await home.settle()
        assert _verified(home) and not volet.outside

    @pytest.mark.asyncio
    async def test_followed_from_its_real_position(self, home, volet) -> None:  # noqa: F811
        await _sent(home, _position(50))
        volet.report(45)
        await home.later(11)
        for position in (46, 44, 50, 45):  # as stopped, or as asked
            volet.report(position)
            await home.settle()
            assert not volet.outside
        volet.report(41)
        await home.settle()
        assert volet.outside

    @pytest.mark.asyncio
    async def test_slats_lost_the_position_is_kept(self, home, volet) -> None:  # noqa: F811
        """Sent again for the slats: the cover, already there, does not move."""
        volet.report(70, tilt=0)
        await _sent(home, _position(50, tilt=100))
        volet.report(45, tilt=0)
        await home.later(11)
        assert home.sent() == [SENT, TILT]
        volet.report(45, tilt=100)
        await home.later(11)
        assert _verified(home) and home.sent() == []

    @pytest.mark.asyncio
    async def test_another_rule_asks_the_same(self, home, volet) -> None:  # noqa: F811
        await home.rule("B", conditions=_when("input.b"), actions=_position(50))
        await _sent(home, _position(50))
        volet.report(45)
        await home.later(11)
        await home.set("input.b", "on")
        assert home.sent() == [SENT]
        await home.later(11)
        assert _verified(home) and home.sent() == []

    @pytest.mark.asyncio
    async def test_back_to_the_stop_resumes(self, home, volet) -> None:  # noqa: F811
        await _sent(home, _position(50))
        volet.report(45)
        await home.later(11)
        volet.report(10)
        await home.settle()
        assert volet.outside
        volet.report(45)
        await home.settle()
        assert not volet.outside


class TestNotAccepted:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("stop", [39, 61, 75])
    async def test_too_far_or_the_other_way(self, home, volet, stop) -> None:  # noqa: F811
        await _sent(home, _position(50))
        volet.report(stop)
        await home.later(11)
        assert volet.outside

    @pytest.mark.asyncio
    async def test_moved_away_from_the_target(self, home, volet) -> None:  # noqa: F811
        volet.report(45)
        await _sent(home, _position(50))
        volet.report(41)
        await home.later(11)
        assert volet.outside

    @pytest.mark.asyncio
    async def test_did_not_move(self, home, volet) -> None:  # noqa: F811
        volet.report(45)
        await _sent(home, _position(50))
        await home.later(11)
        assert home.sent() == [SENT] and not volet.outside

    @pytest.mark.asyncio
    async def test_moved_a_little_once_checked(self, home, volet) -> None:  # noqa: F811
        await _sent(home, _position(50))
        volet.report(50)
        await home.later(11)
        volet.report(45)
        await home.settle()
        assert volet.outside

    @pytest.mark.asyncio
    async def test_end_of_the_previous_command(self, home, volet) -> None:  # noqa: F811
        """At 40 % as the previous rule asked: the command for 50 % was lost."""
        await _two_rules(home, _position(40), _position(50))
        await home.set("input.b", "on")
        home.sent()
        volet.report(40)
        await home.later(11)
        assert home.sent() == [SENT] and not volet.outside

    @pytest.mark.asyncio
    async def test_other_value_asked(self, home, volet) -> None:  # noqa: F811
        """The stop accepted for 50 % says nothing of 54 %."""
        await home.rule("B", conditions=_when("input.b"), actions=_position(54))
        await _sent(home, _position(50))
        volet.report(45)
        await home.later(11)
        await home.set("input.b", "on")
        home.sent()
        await home.later(11)
        assert home.sent() == [SENT]


@pytest.mark.parametrize(("entity", "check", "before", "after", "stopped"), [
    ("valve.eau", Check("@current_position", 50, 2), 0, 45, 45),
    ("valve.eau", Check("state", "closed"), 100, 6, 6),
    ("cover.volet", Check("state", "open"), 0, 95, None),
    ("cover.volet", Check("@current_position", 50, 2), None, 45, None),
    ("cover.volet", Check("@current_position", 50, 2), 0, "nan", None),
    ("fan.salon", Check("@current_position", 50, 2), 0, 45, None),
])
def test_near_stop(entity, check, before, after, stopped) -> None:
    states = [State(entity, "open", {"current_position": value}) for value in (before, after)]
    found = verify.near_stop(check, states[1], states[0])
    assert (found and found.stopped) == stopped


def test_light_is_not_concerned() -> None:
    """10 % only holds for covers and valves."""
    assert verify.near_stop(
        Check("@brightness", 128, 3), State("light.a", "on", {"brightness": 120}),
        State("light.a", "on", {"brightness": 0}),
    ) is None
