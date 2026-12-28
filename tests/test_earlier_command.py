"""Commands lost while another rule takes over, and targets still moving."""
from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
import pytest_asyncio
from homeassistant.helpers.service import async_set_service_schema

from custom_components.project_rules import api, executor
from tests.test_executor import BUREAU, _action, _when
from tests.test_verify_pause import _heat, home  # noqa: F401

VOLET = "cover.volet"
SENT = f"cover.set_cover_position {VOLET}"


class Shutter:
    """A cover that only does what the test tells it to do."""

    def __init__(self, home) -> None:  # noqa: F811
        self.home = home
        for service in ("set_cover_position", "set_cover_tilt_position", "open_cover", "close_cover"):
            home.hass.services.async_register("cover", service, home._handle)
            async_set_service_schema(
                home.hass, "cover", service, {"target": {"entity": {"domain": "cover"}}}
            )
        home.effect = None
        self.report(70)

    def report(self, position: int | None, state: str | None = None, tilt: int | None = None) -> None:
        attributes = {"current_position": position, "current_tilt_position": tilt}
        self.home.hass.states.async_set(
            VOLET, state or ("open" if position else "closed"),
            {key: value for key, value in attributes.items() if value is not None},
        )

    @property
    def outside(self) -> bool:
        return self.home.coordinator.executor.is_paused(VOLET)


def _position(position: int, **data) -> list[dict]:
    actions = [_action("cover.set_cover_position", VOLET, data={"position": position})]
    if "tilt" in data:
        actions.append(_action("cover.set_cover_tilt_position", VOLET, data={"tilt_position": data["tilt"]}))
    return actions


async def _two_rules(home, first: list[dict], second: list[dict]) -> None:  # noqa: F811
    """Rule A is sent, then B takes over before A is checked."""
    await home.rule("B", conditions=_when("input.b"), actions=second)
    await home.rule("A", conditions=_when("input.a"), actions=first)
    await home.set("input.a", "on")
    assert home.sent()


@pytest_asyncio.fixture
async def volet(home) -> Shutter:  # noqa: F811
    return Shutter(home)


class TestLostCommandOfTheNextRule:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("seen_moving", [True, False])
    async def test_cover_ends_the_move_of_the_previous_rule(self, home, volet, seen_moving) -> None:  # noqa: F811
        """seen_moving False: the command of A waited in a gateway, after the one of B."""
        await _two_rules(home, _position(0), _position(100))
        if seen_moving:
            volet.report(60, "closing")
        await home.set("input.b", "on")
        assert home.sent() == [SENT]
        volet.report(30, "closing")
        await home.later(11)
        volet.report(0)
        await home.settle()
        assert not volet.outside
        assert home.logged("not_applied") == ["current_position = 100.0 (0)"]
        assert home.calls == [("cover.set_cover_position", {"position": 100, "entity_id": VOLET})]
        volet.report(100)
        await home.later(11)
        assert home.coordinator.executor._watches[VOLET].verified and not volet.outside

    @pytest.mark.asyncio
    async def test_sent_again_twice_at_most(self, home, volet) -> None:  # noqa: F811
        await _two_rules(home, _position(0), _position(100))
        await home.set("input.b", "on")
        volet.report(0)
        for _ in range(4):
            await home.later(11)
        assert home.sent() == [SENT] * 3
        assert home.coordinator.executor.status(VOLET)["status"] == "unconfirmed"

    @pytest.mark.asyncio
    async def test_queued_command_done_after_the_first_resend(self, home, volet) -> None:  # noqa: F811
        await _two_rules(home, _position(0), _position(100))
        await home.set("input.b", "on")
        await home.later(11)  # nothing moved: B sent again
        volet.report(0)
        await home.later(11)
        assert not volet.outside and home.sent() == [SENT] * 3

    @pytest.mark.asyncio
    async def test_moved_by_hand_elsewhere(self, home, volet) -> None:  # noqa: F811
        await _two_rules(home, _position(0), _position(100))
        await home.set("input.b", "on")
        volet.report(40)
        await home.later(11)
        assert volet.outside

    @pytest.mark.asyncio
    async def test_checked_command_no_longer_counts(self, home, volet) -> None:  # noqa: F811
        """A was applied and checked: back to its value later is a manual change."""
        await _two_rules(home, _position(0), _position(100))
        volet.report(0)
        await home.later(11)
        volet.report(50)  # by hand, outside the rule until B
        await home.settle()
        await home.set("input.b", "on")
        volet.report(0)
        await home.later(11)
        assert volet.outside

    @pytest.mark.asyncio
    async def test_three_rules_in_a_row(self, home, volet) -> None:  # noqa: F811
        await home.rule("C", conditions=_when("input.c"), actions=_position(50))
        await _two_rules(home, _position(0), _position(100))
        await home.set("input.b", "on")
        await home.set("input.c", "on")
        home.sent()
        volet.report(0)
        await home.later(11)
        assert not volet.outside and home.calls[-1][1]["position"] == 50

    @pytest.mark.asyncio
    async def test_no_rule_in_between(self, home, volet) -> None:  # noqa: F811
        await _two_rules(home, _position(0), _position(100))
        await home.set("input.a", "off")
        await home.set("input.b", "on")
        volet.report(0)
        await home.later(11)
        assert not volet.outside and home.sent() == [SENT] * 2

    @pytest.mark.asyncio
    async def test_old_command_is_forgotten(self, home, volet) -> None:  # noqa: F811
        await _two_rules(home, _position(0), _position(100))
        await home.set("input.a", "off")
        later = executor._now() + executor.EARLIER_MAX_AGE + 1
        with patch.object(executor, "_now", return_value=later):
            await home.set("input.b", "on")
        volet.report(0)
        await home.later(11)
        assert volet.outside

    @pytest.mark.asyncio
    async def test_rules_renamed_meanwhile(self, home, volet) -> None:  # noqa: F811
        await _two_rules(home, _position(0), _position(100))
        await home.api(api.ws_rule_update, rule_id="maison__a", name="Autre")
        await home.set("input.b", "on")
        await home.api(api.ws_rule_update, rule_id="maison__b", name="Encore")
        volet.report(0)
        await home.later(11)
        assert not volet.outside and home.sent() == [SENT] * 2

    @pytest.mark.asyncio
    async def test_taken_over_while_the_command_is_being_sent(self, home, volet) -> None:  # noqa: F811
        """The job of A is replaced before its command answers."""
        answer = asyncio.Event()

        async def slow(call) -> None:
            if call.data["position"] == 0:
                await answer.wait()
        home.effect = slow
        await _two_rules(home, [*_position(0), *_position(10)], _position(100))
        await home.set("input.b", "on")
        assert home.sent() == []  # waits for the command being sent
        answer.set()
        await home.settle()
        assert home.sent() == [SENT]
        volet.report(0)
        await home.later(11)
        assert not volet.outside and home.sent() == [SENT]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("first", "second", "end"), [
        ([_action("cover.close_cover", VOLET)], _position(100), 0),
        (_position(0), [_action("cover.open_cover", VOLET)], 0),
        ([_action("cover.open_cover", VOLET)], _position(20), 100),
    ])
    async def test_other_service_same_effect(self, home, volet, first, second, end) -> None:  # noqa: F811
        await _two_rules(home, first, second)
        await home.set("input.b", "on")
        home.sent()
        volet.report(end)
        await home.later(11)
        assert not volet.outside and len(home.sent()) == 1

    @pytest.mark.asyncio
    async def test_opened_then_stopped_by_hand(self, home, volet) -> None:  # noqa: F811
        """Open at 60 % is "open", but not what "open the cover" gives."""
        await _two_rules(home, [_action("cover.open_cover", VOLET)], _position(20))
        await home.set("input.b", "on")
        volet.report(60)
        await home.later(11)
        assert volet.outside

    @pytest.mark.asyncio
    async def test_slats_follow_the_cover(self, home, volet) -> None:  # noqa: F811
        volet.report(70, tilt=100)
        await _two_rules(home, _position(0), _position(100, tilt=50))
        await home.set("input.b", "on")
        home.sent()
        volet.report(0, tilt=0)
        await home.later(11)
        assert not volet.outside and len(home.sent()) == 2


class TestOtherTargets:
    @pytest.mark.asyncio
    async def test_thermostat(self, home) -> None:  # noqa: F811
        home.lose = 2
        await _two_rules(home, _heat(18), _heat(21))
        await home.set("input.b", "on")
        home.sent()
        home.manual(18)
        await home.later(11)
        assert home.logged("manual_pause") == []
        assert home.sent() == [f"climate.set_temperature {BUREAU}"]
        assert home.hass.states.get(BUREAU).attributes["temperature"] == 21

    @pytest.mark.asyncio
    async def test_thermostat_set_by_hand(self, home) -> None:  # noqa: F811
        home.lose = 2
        await _two_rules(home, _heat(18), _heat(21))
        await home.set("input.b", "on")
        home.manual(19)
        await home.later(11)
        assert home.coordinator.executor.is_paused(BUREAU)

    @pytest.mark.asyncio
    async def test_light_switched_off_by_the_previous_rule(self, home) -> None:  # noqa: F811
        """Off, a light no longer shows its brightness."""
        lamp = "light.salon"
        home.effect = None
        home.hass.states.async_set(lamp, "on", {"brightness": 200})
        await _two_rules(home, [_action("light.turn_off", lamp)],
                         [_action("light.turn_on", lamp, data={"brightness_pct": 50})])
        await home.set("input.b", "on")
        home.sent()
        home.hass.states.async_set(lamp, "off")
        await home.later(11)
        assert not home.coordinator.executor.is_paused(lamp)
        assert home.sent() == [f"light.turn_on {lamp}"]


class TestPassingByTheExpectedValue:
    @pytest.mark.asyncio
    async def test_taken_back_only_once_stopped(self, home, volet) -> None:  # noqa: F811
        await home.rule("Moitie", actions=_position(50))
        volet.report(50)
        await home.later(11)
        volet.report(20)
        await home.settle()
        assert volet.outside
        since = home.coordinator.executor._paused[VOLET]["since"]
        volet.report(50, "opening")
        await home.cycle()
        assert volet.outside and home.logged("pause_end") == []
        volet.report(100)
        await home.cycle()
        assert home.coordinator.executor._paused[VOLET]["since"] == since
        volet.report(50)
        await home.cycle()
        assert not volet.outside and home.logged("pause_end") == ["match"]
