"""Notifications of the targets changed outside their rule, and taken back."""
from __future__ import annotations

import pytest
import pytest_asyncio
from homeassistant.util import dt as dt_util

from custom_components.project_rules import api, executor, target_notify
from custom_components.project_rules.const import STARTUP_GRACE_PERIOD
from custom_components.project_rules.models import parse_rule_notify
from custom_components.project_rules.verify import Check
from tests.test_executor import BUREAU, _when
from tests.test_notify_selection import PHONE
from tests.test_verify_pause import Thermostat, _heat

ALL = {"channels": ["phone"], "on_start": False, "on_change": True, "on_resume": True}


class Notified(Thermostat):
    """Thermostat home whose notify service notes the messages."""

    def __init__(self, hass, entry) -> None:
        super().__init__(hass, entry)
        self.notes: list[str] = []

        async def note(call) -> None:
            self.notes.append(call.data["message"])

        hass.services.async_register("notify", "mobile_app_phone", note)

    async def later(self, seconds: float) -> None:
        await super().later(seconds)
        # Sent in the background, once the translations of the states are loaded
        for _ in range(2):
            await self.hass.async_block_till_done(wait_background_tasks=True)
            await self.settle()

    def messages(self) -> list[str]:
        notes, self.notes = self.notes, []
        return notes


@pytest_asyncio.fixture
async def home(hass, entry, monkeypatch) -> Notified:
    """Project "Maison", a thermostat checked after 10 s, French texts."""
    hass.config.language = "fr"
    home = Notified(hass, entry)
    monkeypatch.setattr(executor, "async_call_later", home.call_later)
    monkeypatch.setattr(target_notify, "async_call_later", home.call_later)
    monkeypatch.setattr(target_notify, "_now", lambda: home.clock)
    home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
    home.storage.verify_delay = 10
    await home.api(api.ws_project_add, name="Maison")
    await home.api(api.ws_settings_update, notification_channels=[PHONE])
    await home.cycle()
    return home


async def _confort(home: Notified, notify: dict | None = None, **extra) -> None:
    """Rule "Confort" (21) applied and checked, "Reduit" (18) otherwise."""
    await home.rule("Confort", conditions=_when("input.soir"), actions=_heat(21),
                    notify=[notify or ALL], **extra)
    await home.rule("Reduit", actions=_heat(18))
    await home.set("input.soir", "on")
    await home.later(11)
    home.sent()


def _hhmm(timestamp: float) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(timestamp)).strftime("%H:%M")


class TestParse:
    def test_moments(self) -> None:
        [n] = parse_rule_notify([{"channels": ["a"], "on_start": False, "on_change": True,
                                  "message_change": " Hors ", "message_resume": "Repris"}])
        assert (n["on_change"], n["on_resume"]) == (True, False)
        assert (n["message_change"], n["message_resume"]) == ("Hors", "")
        # Former notifications have neither
        [n] = parse_rule_notify([{"channels": ["a"]}])
        assert (n["on_change"], n["on_resume"], n["message_change"]) == (False, False, "")
        assert parse_rule_notify([{"channels": ["a"], "on_start": False}]) == []


class TestChange:
    @pytest.mark.asyncio
    async def test_change_then_back_to_the_expected_state(self, home) -> None:
        await _confort(home)
        home.manual(19)
        await home.settle()
        assert home.messages() == []  # waits for the other targets
        until = home.coordinator.executor._paused[BUREAU]["until"]
        await home.later(10)
        assert home.messages() == [
            f"Confort : modification hors de la règle – {BUREAU} : consigne 19 °C "
            f"(attendu : consigne 21 °C). Reprise à {_hhmm(until)} au plus tard."
        ]
        home.manual(21)
        await home.settle()
        await home.later(10)
        assert home.messages() == [f"Confort : reprise de {BUREAU} (retour à l'état attendu)"]

    @pytest.mark.asyncio
    async def test_own_texts_and_fields(self, home) -> None:
        home.storage.manual_pause_mode = "rule"
        await _confort(home, {**ALL, "message_change": "{targets}|{state}|{expected}|{until}",
                              "message_resume": "{rule}|{reason}"})
        home.manual(19)
        await home.settle()
        await home.later(10)
        assert home.messages() == [f"{BUREAU}|consigne 19 °C|consigne 21 °C|Reprise au changement de règle"]
        await home.api(api.ws_target_resume, target_id=BUREAU)
        await home.settle()
        await home.later(10)
        assert home.messages() == ["Confort|bouton Reprendre"]

    @pytest.mark.asyncio
    async def test_end_of_the_delay(self, home) -> None:
        home.storage.manual_pause_mode = "duration"
        await _confort(home)
        home.manual(19)
        await home.settle()
        await home.later(10)
        home.messages()
        home.coordinator.executor._paused[BUREAU]["until"] = dt_util.utcnow().timestamp() - 1
        await home.cycle()
        await home.later(10)
        assert home.messages() == [f"Confort : reprise de {BUREAU} (fin du délai)"]

    @pytest.mark.asyncio
    async def test_no_resume_when_another_rule_takes_it(self, home) -> None:
        await _confort(home)
        home.manual(19)
        await home.settle()
        await home.later(10)
        home.messages()
        await home.set("input.soir", "off")  # Reduit wins
        await home.later(10)
        assert home.messages() == []
        assert home.logged("pause_end") == ["rule"]

    @pytest.mark.asyncio
    async def test_safety_rule_only_respects(self, home) -> None:
        await home.rule("HorsGel", conditions=_when("input.fenetre"), safety=True,
                        actions=_heat(7), notify=[ALL])
        await home.set("input.fenetre", "on")
        await home.later(11)
        home.manual(12)
        await home.settle()
        await home.later(10)
        assert home.messages() == [
            f"HorsGel : modification hors de la règle – {BUREAU} : consigne 12 °C "
            "(attendu : consigne 7 °C). Respecté jusqu'au changement de règle."
        ]

    @pytest.mark.asyncio
    async def test_nothing_without_these_moments(self, home) -> None:
        await _confort(home, {"channels": ["phone"], "on_start": False, "on_end": True})
        home.manual(19)
        await home.settle()
        assert home.coordinator.target_notices._groups == {}
        await home.later(10)
        assert home.messages() == []


class TestGroup:
    @pytest.mark.asyncio
    async def test_several_targets_in_one_notification(self, home) -> None:
        await _confort(home)
        hass = home.hass
        hass.states.async_set("light.salon", "off", {"friendly_name": "Salon"})
        hass.states.async_set("cover.cuisine", "open", {"friendly_name": "Cuisine", "current_position": 40})
        notify = home.coordinator.notify_target
        notify("maison__confort", "change", "light.salon", {
            "state": hass.states.get("light.salon"), "wrong": [Check("state", "on")],
            "mode": "rule", "until": None,
        })
        await home.later(5)
        notify("maison__confort", "change", "cover.cuisine", {
            "state": hass.states.get("cover.cuisine"), "wrong": [Check("@current_position", 100, 2)],
            "mode": "rule", "until": None,
        })
        await home.later(9)
        assert home.messages() == []  # 10 s after the last one
        await home.later(1)
        assert home.messages() == [
            "Confort : modification hors de la règle – Salon : Éteint (attendu : Allumé) ; "
            "Cuisine : position 40 % (attendu : position 100 %). Reprise au changement de règle."
        ]

    @pytest.mark.asyncio
    async def test_resumes_at_the_last_end(self, home) -> None:
        """Targets changed at different times: the latest end is given."""
        await _confort(home)
        hass = home.hass
        start = home.clock
        for second, entity in ((0, "light.a"), (30, "light.b")):
            hass.states.async_set(entity, "off")
            home.coordinator.notify_target("maison__confort", "change", entity, {
                "state": hass.states.get(entity), "wrong": [Check("state", "on")],
                "mode": "duration", "until": start + second + 3600,
            })
        await home.later(10)
        assert home.messages()[0].endswith(f"Reprise à {_hhmm(start + 3630)}.")

    @pytest.mark.asyncio
    async def test_placeholders_of_the_other_moment_are_emptied(self, home) -> None:
        await _confort(home, {**ALL, "message_resume": "{targets}|{changes}|{until}|{reason}"})
        home.coordinator.notify_target("maison__confort", "resume", BUREAU, {"reason": "timeout"})
        await home.later(10)
        message = home.messages()[0]
        assert "{" not in message and message.startswith(home.coordinator.notifier.entity_names([BUREAU]) + "||")

    @pytest.mark.asyncio
    async def test_never_waits_more_than_a_minute(self, home) -> None:
        await _confort(home)
        hass = home.hass
        for second in range(0, 70, 8):
            entity = f"light.l{second}"
            hass.states.async_set(entity, "off")
            home.coordinator.notify_target("maison__confort", "change", entity, {
                "state": hass.states.get(entity), "wrong": [Check("state", "on")],
                "mode": "rule", "until": None,
            })
            await home.later(8)
            if home.notes:
                break
        assert second == 56  # sent 60 s after the first one
        assert len(home.messages()) == 1

    @pytest.mark.asyncio
    async def test_rule_renamed_while_waiting(self, home) -> None:
        await _confort(home)
        home.manual(19)
        await home.settle()
        home.coordinator.rename_rule_references("maison__confort", "maison__confort_2")
        assert ("maison__confort_2", "change") in home.coordinator.target_notices._groups
