"""Automatic scenario selection and notifications, through a real Home Assistant core."""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime

import pytest
import pytest_asyncio
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.util import dt as dt_util

from custom_components.project_rules import api
from custom_components.project_rules.const import (
    NOTIFIED_RULES_KEY,
    SCENARIO_CHOICE_KEY,
    STARTUP_GRACE_PERIOD,
)
from custom_components.project_rules.models import (
    MAX_RULE_NOTIFICATIONS,
    NotifyChannel,
    parse_channels,
    parse_rule_notify,
)
from custom_components.project_rules.notify import render
from tests.test_executor import Home

LIGHT = "light.salon"
MAIL = {"id": "mail", "name": "Mail", "kind": "script", "target": "script.mail",
        "title_var": "message_type", "message_var": "message_corp"}
PHONE = {"id": "phone", "name": "Phone", "kind": "notify", "target": "notify.mobile_app_phone"}

FAMILY = {"id": "family", "name": "Famille", "kind": "entity",
          "targets": ["notify.paul", "notify.anne"]}
VOICE = {"id": "voice", "name": "Voix", "kind": "tts", "target": "tts.piper",
         "players": ["media_player.salon", "media_player.cuisine"]}
SATELLITE = {"id": "sat", "name": "Satellite", "kind": "satellite",
             "target": "assist_satellite.salon"}
OTHER = {"id": "other", "name": "Autre", "kind": "service",
         "target": "persistent_notification.create"}


def _when(entity: str, state: str = "on") -> list[dict]:
    return [{"type": "state_is", "params": {"entity_id": entity, "state": state}}]


class Notified(Home):
    """Home with a notification script and a notify service."""

    def __init__(self, hass, entry) -> None:
        super().__init__(hass, entry)
        self.notes: list[tuple[str, dict]] = []

        async def note(call) -> None:
            self.notes.append((f"{call.domain}.{call.service}", dict(call.data)))

        hass.services.async_register("script", "turn_on", note)
        async_set_service_schema(hass, "script", "turn_on", {"target": {"entity": {"domain": "script"}}})
        hass.services.async_register("notify", "mobile_app_phone", note)
        hass.states.async_set("script.mail", "off")
        self._note = note

    def listen(self, domain: str, service: str) -> None:
        """Another service whose calls are noted."""
        self.hass.services.async_register(domain, service, self._note)

    def notified(self) -> list[tuple[str, dict]]:
        notes, self.notes = self.notes, []
        return notes

    def scenario(self) -> str:
        return self.storage.active_scenario_of("maison")

    async def scenario_add(self, name: str) -> str:
        result = await self.api(api.ws_scenario_add, project_id="maison", name=name)
        return next(sid for sid, s in result["scenarios"].items() if s["name"] == name)


@pytest_asyncio.fixture
async def home(hass, entry):
    """Project "Maison" with the scenarios Défaut and Absent, two channels."""
    home = Notified(hass, entry)
    home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
    await home.api(api.ws_project_add, name="Maison")
    home.default = home.scenario()
    home.away = await home.scenario_add("Absent")
    await home.api(api.ws_settings_update, notification_channels=[MAIL, PHONE])
    hass.states.async_set("input_boolean.absent", "off")
    await home.cycle()
    return home


async def _auto(home, **extra) -> None:
    selection = [{"scenario_id": home.away, "conditions": _when("input_boolean.absent")}]
    await home.api(api.ws_project_update, project_id="maison", scenario_mode="auto",
                   scenario_selection=selection, **extra)
    await home.cycle()


class TestChannels:
    def test_service_calls(self) -> None:
        assert NotifyChannel.from_dict(MAIL).service_call("T", "M") == (
            "script", "turn_on",
            {"entity_id": "script.mail", "variables": {"message_corp": "M", "message_type": "T"}},
        )
        assert NotifyChannel.from_dict(PHONE).service_call("", "M") == (
            "notify", "mobile_app_phone", {"message": "M"},
        )
        entity = {"id": "e", "name": "E", "kind": "entity", "target": "notify.tv"}
        assert NotifyChannel.from_dict(entity).service_call("T", "M") == (
            "notify", "send_message", {"entity_id": ["notify.tv"], "message": "M", "title": "T"},
        )

    def test_voice_calls(self) -> None:
        # The title is not read out
        assert NotifyChannel.from_dict(VOICE).service_call("T", "M", {"language": "fr"}) == (
            "tts", "speak",
            {"entity_id": "tts.piper", "media_player_entity_id": VOICE["players"],
             "message": "M", "language": "fr"},
        )
        assert NotifyChannel.from_dict(SATELLITE).service_call("T", "M") == (
            "assist_satellite", "announce",
            {"entity_id": "assist_satellite.salon", "message": "M"},
        )

    def test_data_never_replaces_the_target_nor_the_message(self) -> None:
        extra = {"message": "x", "entity_id": "tts.other", "media_player_entity_id": "x"}
        assert NotifyChannel.from_dict(VOICE).service_call("T", "M", extra)[2] == {
            "entity_id": "tts.piper", "media_player_entity_id": VOICE["players"], "message": "M"}
        assert NotifyChannel.from_dict(MAIL).service_call("T", "M", {"a": 1})[2]["variables"] == {
            "a": 1, "message_corp": "M", "message_type": "T"}

    def test_channel_saved_before_the_voice_kinds(self) -> None:
        channel = parse_channels([PHONE])[0]
        assert (channel["players"], channel["data"]) == ([], {})
        assert parse_channels([channel]) == [channel]

    def test_data_written_in_yaml(self) -> None:
        channel = parse_channels([{**PHONE, "data_yaml": "target: [a]\ndata: {type: tts}"}])[0]
        assert channel["data"] == {"target": ["a"], "data": {"type": "tts"}}
        assert "data_yaml" not in channel

    @pytest.mark.parametrize("bad", [
        {**PHONE, "kind": "sms"},
        {**PHONE, "target": "script.mail"},
        {**PHONE, "target": "notify.send_message"},
        {**MAIL, "target": "notify.x"},
        {**MAIL, "message_var": "with space"},
        {**MAIL, "name": " "},
        {**VOICE, "players": []},
        {**FAMILY, "targets": []},
        {**FAMILY, "targets": ["notify.paul", "light.salon"]},
        {**VOICE, "players": ["light.salon"]},
        {**VOICE, "target": "media_player.salon"},
        {**SATELLITE, "target": "tts.piper"},
        {**OTHER, "target": "nonsense"},
        {**PHONE, "data": ["a"]},
        {**PHONE, "data_yaml": "a: [b"},
        {**PHONE, "data_yaml": "juste un texte"},
        {**PHONE, "kind": ["notify"]},
    ])
    def test_invalid_channel(self, bad) -> None:
        with pytest.raises(ValueError):
            parse_channels([bad])

    def test_duplicates_refused(self) -> None:
        with pytest.raises(ValueError):
            parse_channels([MAIL, {**PHONE, "id": "mail"}])
        with pytest.raises(ValueError):
            parse_channels([MAIL, {**PHONE, "name": "mail"}])

    def test_render_keeps_unknown_placeholders(self) -> None:
        assert render("{rule} {x} {}", {"rule": "R"}) == "R {x} {}"

    @pytest.mark.asyncio
    async def test_settings_refuse_invalid_channels(self, home) -> None:
        msg = {"notification_channels": [{**PHONE, "kind": "sms"}]}
        schema = api.vol.Schema({api.vol.Optional(k): v for k, v in api.SETTING_VALIDATORS.items()})
        with pytest.raises(api.vol.Invalid):
            schema(msg)

    @pytest.mark.asyncio
    async def test_import_drops_invalid_channels_only(self, home) -> None:
        data = home.storage.get_export_data()
        assert data["notification_channels"] == parse_channels([MAIL, PHONE])
        data["notification_channels"] = [MAIL, {**PHONE, "kind": "sms"}, "nonsense"]
        await home.api(api.ws_import_config, data=data)
        assert [c["id"] for c in home.storage.notification_channels] == ["mail"]

    @pytest.mark.asyncio
    async def test_unknown_channel_refused(self, home) -> None:
        notify = {"channels": ["fax"]}
        await home.api(api.ws_rule_add, project_id="maison", name="R", notify=notify,
                       error="unknown_channel")
        await home.api(api.ws_project_update, project_id="maison", notify=notify,
                       error="unknown_channel")


class TestRuleNotifications:
    @pytest.mark.asyncio
    async def test_start_and_end(self, home) -> None:
        notify = {"channels": ["mail"], "on_start": True, "on_end": True,
                  "title": "Chauffage {project}", "message": "{rule} sur {targets} ({scenario})"}
        home.hass.states.async_set(LIGHT, "off", {"friendly_name": "Salon"})
        await home.rule("Soir", conditions=_when("input_boolean.soir"),
                        actions=[{"service": "light.turn_on", "entity_ids": [LIGHT]}], notify=notify)
        await home.set("input_boolean.soir", "on")
        assert home.notified() == [("script.turn_on", {"entity_id": "script.mail", "variables": {
            "message_corp": "Soir sur Salon (Par défaut)", "message_type": "Chauffage Maison"}})]
        await home.set("input_boolean.soir", "off")
        # No message_end: the message is used again
        assert home.notified()[0][1]["variables"]["message_corp"] == "Soir sur Salon (Par défaut)"
        logged = [e["data"]["key"] for e in home.coordinator.log_storage.get_entries("notification")]
        assert logged == ["notify_sent", "notify_sent"]

    @pytest.mark.asyncio
    async def test_default_texts_and_end_only(self, home) -> None:
        await home.rule("Soir", conditions=_when("input_boolean.soir"),
                        actions=[{"service": "light.turn_on", "entity_ids": [LIGHT]}],
                        notify={"channels": ["phone"], "on_start": False, "on_end": True})
        await home.set("input_boolean.soir", "on")
        assert home.notified() == []
        await home.set("input_boolean.soir", "off")
        assert home.notified() == [("notify.mobile_app_phone",
                                    {"message": "Soir : terminée", "title": "Maison"})]

    @pytest.mark.asyncio
    async def test_rule_without_target_notifies(self, home) -> None:
        await home.rule("Alerte", conditions=_when("binary_sensor.porte"),
                        notify={"channels": ["phone"], "message": "Porte ouverte"})
        await home.set("binary_sensor.porte", "on")
        assert [n[1]["message"] for n in home.notified()] == ["Porte ouverte"]
        await home.set("binary_sensor.porte", "off")
        assert home.notified() == []

    @pytest.mark.asyncio
    async def test_losing_to_a_higher_rule_ends(self, home) -> None:
        """Only the rule acting on the target notifies."""
        on = [{"service": "light.turn_on", "entity_ids": [LIGHT]}]
        await home.rule("Bas", conditions=_when("input_boolean.bas"), actions=on,
                        notify={"channels": ["phone"], "on_end": True})
        await home.rule("Haut", conditions=_when("input_boolean.haut"), actions=on, priority=100)
        await home.set("input_boolean.bas", "on")
        assert [n[1]["message"] for n in home.notified()] == ["Bas : activée"]
        await home.set("input_boolean.haut", "on")
        assert [n[1]["message"] for n in home.notified()] == ["Bas : terminée"]

    @pytest.mark.asyncio
    async def test_switching_off_notifies_nothing(self, home) -> None:
        await home.rule("Soir", conditions=_when("input_boolean.soir"),
                        actions=[{"service": "light.turn_on", "entity_ids": [LIGHT]}],
                        notify={"channels": ["phone"], "on_end": True})
        await home.set("input_boolean.soir", "on")
        home.notified()
        await home.api(api.ws_project_update, project_id="maison", enabled=False)
        await home.cycle()
        await home.api(api.ws_project_update, project_id="maison", enabled=True)
        await home.cycle()
        assert home.notified() == []
        await home.api(api.ws_rule_update, rule_id="maison__soir", enabled=False)
        await home.cycle()
        assert home.notified() == []

    @pytest.mark.asyncio
    async def test_nothing_after_import_then_changes(self, home) -> None:
        await home.rule("Soir", conditions=_when("input_boolean.soir"),
                        actions=[{"service": "light.turn_on", "entity_ids": [LIGHT]}],
                        notify={"channels": ["phone"], "on_end": True})
        data = home.storage.get_export_data()
        await home.set("input_boolean.soir", "on")
        home.notified()
        await home.api(api.ws_import_config, data=data)
        await home.cycle()
        assert home.notified() == []
        assert home.storage._data[NOTIFIED_RULES_KEY] == ["maison__soir"]
        await home.set("input_boolean.soir", "off")
        assert [n[1]["message"] for n in home.notified()] == ["Soir : terminée"]

    @pytest.mark.asyncio
    async def test_failures_are_logged(self, home) -> None:
        await home.api(api.ws_settings_update, notification_channels=[
            MAIL, {**PHONE, "target": "notify.gone"}])
        await home.rule("Alerte", conditions=_when("binary_sensor.porte"),
                        notify={"channels": ["phone"]})
        await home.set("binary_sensor.porte", "on")
        entry = home.coordinator.log_storage.get_entries("notification")[0]["data"]
        assert entry["key"] == "notify_error"
        assert "notify.gone" in entry["error"]

    @pytest.mark.asyncio
    async def test_voice_and_any_service(self, home) -> None:
        home.listen("tts", "speak")
        home.listen("assist_satellite", "announce")
        home.listen("persistent_notification", "create")
        for entity in ("tts.piper", "media_player.salon", "assist_satellite.salon"):
            home.hass.states.async_set(entity, "idle")
        home.hass.states.async_set("input_number.volume", "40")
        await home.api(api.ws_settings_update, notification_channels=[
            {**VOICE, "data": {"options": {"volume": "{{ states('input_number.volume') }}"}}},
            SATELLITE,
            {**OTHER, "data": {"title": "[{title}]", "message": "{message}", "notification_id": "x"}},
        ])
        await home.rule("Alerte", conditions=_when("binary_sensor.porte"), notify={
            "channels": ["voice", "sat", "other"], "title": "Porte {{ 1 }}",
            "message": "Ouverte {title}"})
        await home.set("binary_sensor.porte", "on")
        # Neither a template nor a placeholder of the message is run
        assert dict(home.notified()) == {
            "tts.speak": {"entity_id": "tts.piper", "media_player_entity_id": VOICE["players"],
                          "message": "Ouverte {title}", "options": {"volume": 40}},
            "assist_satellite.announce": {"entity_id": "assist_satellite.salon",
                                          "message": "Ouverte {title}"},
            "persistent_notification.create": {"title": "[Porte {{ 1 }}]",
                                               "message": "Ouverte {title}",
                                               "notification_id": "x"},
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", [None, "unavailable"])
    @pytest.mark.parametrize("missing", ["tts.piper", "media_player"])
    async def test_silent_speaker_is_a_failure(self, home, state, missing) -> None:
        """Home Assistant skips it without error: not logged as sent."""
        home.listen("tts", "speak")
        for entity in ("tts.piper", *VOICE["players"]):
            if not entity.startswith(missing):
                home.hass.states.async_set(entity, "idle")
            elif state:
                home.hass.states.async_set(entity, state)
        await home.api(api.ws_settings_update, notification_channels=[VOICE])
        await home.rule("Alerte", notify={"channels": ["voice"]})
        assert home.notified() == []
        entry = home.coordinator.log_storage.get_entries("notification")[0]["data"]
        assert entry["key"] == "notify_error"
        assert missing in entry["error"]

    @pytest.mark.asyncio
    async def test_several_notify_entities(self, home) -> None:
        home.listen("notify", "send_message")
        home.hass.states.async_set("notify.paul", "unknown")
        await home.api(api.ws_settings_update, notification_channels=[FAMILY])
        saved = home.storage.notification_channels[0]
        assert (saved["target"], saved["targets"]) == ("notify.paul", FAMILY["targets"])

        async def sent() -> tuple[list, dict]:
            await home.api(api.ws_channel_test, channel_id="family")
            return ([n[1]["entity_id"] for n in home.notified()],
                    home.coordinator.log_storage.get_entries("notification")[0]["data"])

        # One is missing: the other gets the message, the log tells it
        calls, entry = await sent()
        assert calls == [["notify.paul"]]
        assert (entry["key"], "notify.anne" in entry["error"]) == ("notify_error", True)
        home.hass.states.async_set("notify.anne", "unknown")
        calls, entry = await sent()
        assert (calls, entry["key"]) == ([FAMILY["targets"]], "notify_sent")
        for entity in FAMILY["targets"]:
            home.hass.states.async_set(entity, "unavailable")
        calls, entry = await sent()
        assert (calls, entry["key"]) == ([], "notify_error")

    @pytest.mark.asyncio
    async def test_bad_template_is_a_failure(self, home) -> None:
        await home.api(api.ws_settings_update, notification_channels=[
            {**PHONE, "data": {"data": "{{ 1 / 0 }}"}}])
        await home.rule("Alerte", notify={"channels": ["phone"]})
        assert home.notified() == []
        entry = home.coordinator.log_storage.get_entries("notification")[0]["data"]
        assert entry["key"] == "notify_error"

    @pytest.mark.asyncio
    async def test_satellite_speaks_one_message_at_a_time(self, home) -> None:
        speaking = 0
        heard: list[str] = []

        async def announce(call) -> None:
            nonlocal speaking
            assert not speaking, "busy"
            speaking += 1
            await asyncio.sleep(0.01)
            speaking -= 1
            heard.append(call.data["message"])

        home.hass.services.async_register("assist_satellite", "announce", announce)
        home.hass.states.async_set("assist_satellite.salon", "idle")
        await home.api(api.ws_settings_update, notification_channels=[
            SATELLITE, {**SATELLITE, "id": "sat2", "name": "Satellite 2"}])
        await home.rule("Alerte", notify={"channels": ["sat", "sat2"], "message": "Alerte"})
        await home.until(lambda: len(heard) == 2)
        assert heard == ["Alerte", "Alerte"]
        keys = [e["data"]["key"] for e in home.coordinator.log_storage.get_entries("notification")]
        assert keys == ["notify_sent", "notify_sent"]

    @pytest.mark.asyncio
    async def test_several_notifications(self, home) -> None:
        """Same texts to several channels, other texts to another one."""
        await home.rule("Alerte", conditions=_when("binary_sensor.porte"), notify=[
            {"channels": ["mail", "phone"], "title": "Porte", "message": "Ouverte",
             "message_end": "Fermée", "on_end": True},
            {"channels": ["phone"], "message": "Vite"},
            {"channels": ["phone"], "on_start": False, "on_end": True, "message": "Ouf"},
        ])
        await home.set("binary_sensor.porte", "on")
        notes = home.notified()
        assert len(notes) == 3
        assert notes[0][1]["variables"] == {"message_corp": "Ouverte", "message_type": "Porte"}
        assert [n[1] for n in notes[1:]] == [
            {"title": "Porte", "message": "Ouverte"}, {"title": "Maison", "message": "Vite"}]
        await home.set("binary_sensor.porte", "off")
        notes = home.notified()
        assert notes[0][1]["variables"]["message_corp"] == "Fermée"
        assert [n[1]["message"] for n in notes[1:]] == ["Fermée", "Ouf"]

    @pytest.mark.asyncio
    async def test_single_notification_of_a_former_export(self, home) -> None:
        await home.rule("Alerte", conditions=_when("binary_sensor.porte"))
        data = home.storage.get_export_data()
        data["rules"]["maison__alerte"]["notify"] = {"channels": ["phone"], "message": "Ouverte"}
        await home.api(api.ws_import_config, data=data)
        saved = home.storage.rules["maison__alerte"].notify
        assert [(n["channels"], n["message"], n["on_start"], n["on_end"]) for n in saved] == [
            (["phone"], "Ouverte", True, False)]
        assert home.storage.get_export_data()["rules"]["maison__alerte"]["notify"] == saved

    def test_notifications_read(self) -> None:
        phone = {"channels": ["phone"]}
        assert parse_rule_notify(None) == parse_rule_notify("x") == []
        # Never sent: without a channel, without a moment
        assert len(parse_rule_notify([phone, {"channels": []}, "x", {**phone, "on_start": False}])) == 1
        assert len(parse_rule_notify([phone] * 30)) == MAX_RULE_NOTIFICATIONS
        # Only at the end: a single message
        only_end = parse_rule_notify({**phone, "on_start": False, "on_end": True,
                                      "message": "a", "message_end": "b"})[0]
        assert (only_end["message"], only_end["message_end"]) == ("b", "")

    @pytest.mark.asyncio
    async def test_unknown_channel_of_any_notification(self, home) -> None:
        notify = [{"channels": ["phone"]}, {"channels": ["fax"]}]
        assert await home.api(api.ws_rule_add, project_id="maison", name="R", notify=notify,
                              error="unknown_channel") == "fax"
        # A channel deleted since may stay named by the saved rule
        await home.rule("R", notify=[{"channels": ["phone"]}, {"channels": ["mail"]}])
        await home.api(api.ws_settings_update, notification_channels=[PHONE])
        await home.api(api.ws_rule_update, rule_id="maison__r", notify=[{"channels": ["mail"]}])
        await home.api(api.ws_rule_update, rule_id="maison__r", notify=notify, error="unknown_channel")

    @pytest.mark.asyncio
    async def test_channel_tried_from_the_settings(self, home) -> None:
        # Even while nothing is automated
        home.storage.enabled = False
        assert await home.api(api.ws_channel_test, channel_id="phone") == {"error": None}
        assert home.notified() == [("notify.mobile_app_phone", {
            "title": "Project Rules", "message": "Essai du canal Phone"})]
        log = home.coordinator.log_storage.get_entries("notification")
        assert log[0]["data"]["key"] == "notify_sent"

    @pytest.mark.asyncio
    async def test_channel_tried_fails(self, home) -> None:
        await home.api(api.ws_settings_update, notification_channels=[
            {**PHONE, "target": "notify.gone"}])
        result = await home.api(api.ws_channel_test, channel_id="phone")
        assert "notify.gone" in result["error"]
        log = home.coordinator.log_storage.get_entries("notification")
        assert log[0]["data"]["key"] == "notify_error"
        await home.api(api.ws_channel_test, channel_id="fax", error="unknown_channel")

    @pytest.mark.asyncio
    async def test_renamed_rule_is_not_a_new_start(self, home) -> None:
        await home.rule("Alerte", conditions=_when("binary_sensor.porte"),
                        notify={"channels": ["phone"]})
        await home.set("binary_sensor.porte", "on")
        home.notified()
        await home.api(api.ws_rule_update, rule_id="maison__alerte", name="Porte")
        await home.cycle()
        assert home.notified() == []


class TestScenarioSelection:
    @pytest.mark.asyncio
    async def test_first_matching_entry_else_default(self, home) -> None:
        await _auto(home, default_scenario_id=home.default)
        assert home.scenario() == home.default
        await home.set("input_boolean.absent", "on")
        assert home.scenario() == home.away
        await home.set("input_boolean.absent", "off")
        assert home.scenario() == home.default
        log = home.coordinator.log_storage.get_entries("scenario")[0]["data"]
        assert log["auto"] is True

    @pytest.mark.asyncio
    async def test_without_default_the_scenario_stays(self, home) -> None:
        await _auto(home)
        await home.set("input_boolean.absent", "on")
        await home.set("input_boolean.absent", "off")
        assert home.scenario() == home.away

    @pytest.mark.asyncio
    async def test_manual_choice_kept_until_the_selection_changes(self, home) -> None:
        await _auto(home, default_scenario_id=home.default)
        await home.api(api.ws_scenario_update, scenario_id=home.away, activate=True)
        await home.cycle()
        assert home.scenario() == home.away
        assert home.storage._data[SCENARIO_CHOICE_KEY] == {"maison": home.default}
        await home.set("input_boolean.absent", "on")
        await home.set("input_boolean.absent", "off")
        assert home.scenario() == home.default

    @pytest.mark.asyncio
    async def test_no_other_scenario_between_two_windows(self, home, monkeypatch) -> None:
        """"22:00-23:59" then "00:00-06:59": the last second belongs to the first."""
        def between(start: str, end: str) -> list[dict]:
            return [{"type": "time_between", "params": {"start_time": start, "end_time": end}}]
        zone = dt_util.get_default_time_zone()
        clock = [datetime(2026, 12, 4, 23, 30, tzinfo=zone)]
        monkeypatch.setattr(dt_util, "now", lambda *_: clock[0])
        await home.api(api.ws_project_update, project_id="maison", scenario_mode="auto", scenario_selection=[
            {"scenario_id": home.away, "conditions": between("22:00", "23:59")},
            {"scenario_id": home.away, "conditions": between("00:00", "06:59")},
            {"scenario_id": home.default, "conditions": between("00:00", "00:00")},
        ])
        await home.cycle()
        for moment in ((4, 23, 59, 59, 200000), (4, 23, 59, 59, 999999), (5, 0, 0, 0, 200000)):
            clock[0] = datetime(2026, 12, *moment, tzinfo=zone)
            await home.cycle()
            assert home.scenario() == home.away
        clock[0] = datetime(2026, 12, 5, 7, 0, tzinfo=zone)
        await home.cycle()
        assert home.scenario() == home.default

    @pytest.mark.asyncio
    async def test_saving_the_selection_applies_it(self, home) -> None:
        await _auto(home, default_scenario_id=home.default)
        await home.api(api.ws_scenario_update, scenario_id=home.away, activate=True)
        await home.api(api.ws_project_update, project_id="maison", default_scenario_id=home.default,
                       scenario_selection=[])
        await home.cycle()
        assert home.scenario() == home.default

    @pytest.mark.asyncio
    async def test_manual_mode_and_project_off_choose_nothing(self, home) -> None:
        await _auto(home, enabled=False)
        await home.set("input_boolean.absent", "on")
        assert home.scenario() == home.default
        await home.api(api.ws_project_update, project_id="maison", enabled=True, scenario_mode="manual")
        await home.cycle()
        assert home.scenario() == home.default

    @pytest.mark.asyncio
    async def test_scenario_change_notified(self, home) -> None:
        await _auto(home, notify={"channels": ["phone"], "message": "{previous} -> {scenario}"})
        await home.set("input_boolean.absent", "on")
        assert home.notified() == [("notify.mobile_app_phone",
                                    {"message": "Par défaut -> Absent", "title": "Maison"})]

    @pytest.mark.asyncio
    async def test_conditions_with_duration(self, home) -> None:
        selection = [{"scenario_id": home.away, "conditions": [{
            "type": "state_is",
            "params": {"entity_id": "input_boolean.absent", "state": "on", "for_minutes": 5}}]}]
        await home.api(api.ws_project_update, project_id="maison", scenario_mode="auto",
                       scenario_selection=selection)
        engine = home.coordinator.engine
        await home.set("input_boolean.absent", "on")
        assert home.scenario() == home.default
        for key in engine._stable_since:
            engine._stable_since[key] -= 301
        await home.cycle()
        assert home.scenario() == home.away

    @pytest.mark.asyncio
    async def test_invalid_selection_refused(self, home) -> None:
        bad = [{"scenario_id": "other", "conditions": []}]
        await home.api(api.ws_project_update, project_id="maison", scenario_selection=bad,
                       error="invalid_selection")
        bad = [{"scenario_id": home.away, "conditions": [{"type": "nope", "params": {}}]}]
        await home.api(api.ws_project_update, project_id="maison", scenario_selection=bad,
                       error="invalid_selection")
        await home.api(api.ws_project_update, project_id="maison", default_scenario_id="other",
                       error="not_found")

    @pytest.mark.asyncio
    async def test_removed_scenario_leaves_the_selection(self, home) -> None:
        other = await home.scenario_add("Vacances")
        await _auto(home, default_scenario_id=other)
        await home.api(api.ws_scenario_update, scenario_id=home.default, activate=True)
        await home.api(api.ws_scenario_delete, scenario_id=home.away)
        assert [c.scenario_id for c in home.storage.projects["maison"].scenario_selection] == []
        await home.api(api.ws_scenario_delete, scenario_id=other)
        project = home.storage.projects["maison"]
        assert project.scenario_selection == []
        assert project.default_scenario_id is None

    @pytest.mark.asyncio
    async def test_export_import(self, home) -> None:
        await _auto(home, default_scenario_id=home.default)
        data = home.storage.get_export_data()
        assert data["projects"]["maison"]["scenario_mode"] == "auto"
        broken = copy.deepcopy(data)
        broken["projects"]["maison"]["scenario_selection"].append({"scenario_id": "ailleurs"})
        broken["projects"]["maison"]["default_scenario_id"] = "ailleurs"
        await home.api(api.ws_import_config, data=broken)
        project = home.storage.projects["maison"]
        assert [c.scenario_id for c in project.scenario_selection] == [home.away]
        assert project.default_scenario_id is None
        assert SCENARIO_CHOICE_KEY not in home.storage._data

    @pytest.mark.asyncio
    async def test_ha_condition_status_and_tracking(self, home) -> None:
        selection = [{"scenario_id": home.away, "conditions": [{"type": "ha_condition", "params": {
            "config": {"condition": "state", "entity_id": "input_select.mode", "state": "Absent"}}}]}]
        result = await home.api(api.ws_project_update, project_id="maison", scenario_mode="auto",
                                scenario_selection=selection)
        assert result["condition_status"]["@sel:maison:0"]["0"]["valid"] is True
        await home.set("input_select.mode", "Absent")
        assert home.scenario() == home.away
        assert "input_select.mode" in home.coordinator._tracked_entities
