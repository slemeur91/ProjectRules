"""Export and import of some projects, ids holding their project, disabled channels."""
from __future__ import annotations

import copy

import pytest
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError

from custom_components.project_rules import api
from custom_components.project_rules.const import (
    BASELINE_PROJECTS_KEY,
    DOMAIN,
    FORMER_SCENARIOS_KEY,
    HANDLED_RULES_KEY,
    NOTIFIED_RULES_KEY,
    NOTIFY_SINCE_KEY,
    PAUSED_TARGETS_KEY,
    RULE_SINCE_KEY,
    SAFETY_LATCH_KEY,
    SCENARIO_CHOICE_KEY,
    SCENARIO_SINCE_KEY,
    STABLE_SINCE_KEY,
)
from custom_components.project_rules.ids import convert_ids
from custom_components.project_rules.models import parse_channels
from custom_components.project_rules.transfer import merge_channels
from tests import test_executor
from tests.test_executor import (  # noqa: F401
    BUREAU,
    CUISINE,
    OFF,
    ON,
    SALON,
    _action,
    _when,
    home,
)

_reload = test_executor.TestRestart._reload
PHONE = {"id": "ch_phone", "name": "Téléphone", "kind": "notify", "target": "notify.phone"}
MAIL = {"id": "ch_mail", "name": "Mail", "kind": "notify", "target": "notify.mail",
        "data": {"password": "secret"}}


def _strip(data):
    """The same store or file, as saved before the ids held their project."""
    if isinstance(data, dict):
        return {_strip(k): _strip(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_strip(v) for v in data]
    return data.removeprefix("maison__") if isinstance(data, str) else data


async def _bureau(home, *, notify=None) -> None:  # noqa: F811
    """Second project "Bureau" with one rule, not applied yet."""
    await home.api(api.ws_project_add, name="Bureau")
    await home.api(
        api.ws_rule_add, project_id="bureau", name="Soir", conditions=_when("input.soir"),
        actions=[_action("light.turn_on", CUISINE)], **({"notify": notify} if notify else {}),
    )


async def _export(home, **msg) -> dict:  # noqa: F811
    return (await home.api(api.ws_export_config, **{"general": True, **msg}))["data"]


async def _import(home, data, projects, *, general=False, error=None):  # noqa: F811
    return await home.api(
        api.ws_import_config, data=copy.deepcopy(data), projects=projects, general=general, error=error
    )


class TestIds:
    def test_every_reference_follows(self) -> None:
        data = {
            "projects": {"p": {"active_scenario_id": "jour", "default_scenario_id": "jour",
                               "scenario_selection": [{"scenario_id": "nuit"}]}},
            "scenarios": {"jour": {"id": "jour", "project_id": "p", "rules_disabled": ["r"]},
                          "nuit": {"id": "nuit", "project_id": "p", "rules_disabled": []}},
            "rules": {"r": {"id": "r", "project_id": "p", "scenario_ids": ["jour", "nuit"]},
                      "p__q": {"id": "p__q", "project_id": "p", "scenario_ids": None}},
            SAFETY_LATCH_KEY: {"light.a": "r"},
            HANDLED_RULES_KEY: {"light.a": "r", "light.b": None, "light.c": "p__q"},
            NOTIFIED_RULES_KEY: ["r"],
            NOTIFY_SINCE_KEY: {"r": [1, 0]},
            RULE_SINCE_KEY: {"light.a": ["r", 1]},
            SCENARIO_SINCE_KEY: {"p": ["jour", 1]},
            SCENARIO_CHOICE_KEY: {"p": "nuit"},
            PAUSED_TARGETS_KEY: {"light.a": {"rule_id": "r"}},
            STABLE_SINCE_KEY: [["r", "light.a", 0, "x", 1], ["@sel:p:0", "", 0, "x", 1]],
        }
        assert convert_ids(data)
        assert data == {
            "projects": {"p": {"active_scenario_id": "p__jour", "default_scenario_id": "p__jour",
                               "scenario_selection": [{"scenario_id": "p__nuit"}]}},
            "scenarios": {"p__jour": {"id": "p__jour", "project_id": "p", "rules_disabled": ["p__r"]},
                          "p__nuit": {"id": "p__nuit", "project_id": "p", "rules_disabled": []}},
            "rules": {"p__r": {"id": "p__r", "project_id": "p", "scenario_ids": ["p__jour", "p__nuit"]},
                      "p__q": {"id": "p__q", "project_id": "p", "scenario_ids": None}},
            SAFETY_LATCH_KEY: {"light.a": "p__r"},
            HANDLED_RULES_KEY: {"light.a": "p__r", "light.b": None, "light.c": "p__q"},
            NOTIFIED_RULES_KEY: ["p__r"],
            NOTIFY_SINCE_KEY: {"p__r": [1, 0]},
            RULE_SINCE_KEY: {"light.a": ["p__r", 1]},
            SCENARIO_SINCE_KEY: {"p": ["p__jour", 1]},
            SCENARIO_CHOICE_KEY: {"p": "p__nuit"},
            PAUSED_TARGETS_KEY: {"light.a": {"rule_id": "p__r"}},
            STABLE_SINCE_KEY: [["p__r", "light.a", 0, "x", 1], ["@sel:p:0", "", 0, "x", 1]],
            FORMER_SCENARIOS_KEY: {"jour": "p__jour", "nuit": "p__nuit"},
        }
        assert not convert_ids(data)  # only once

    def test_damaged_entries_are_left(self) -> None:
        data = {"rules": {"a": None, "b": {"name": "B"}}, "scenarios": None, "projects": {"p": 3}}
        before = copy.deepcopy(data)
        assert not convert_ids(data)
        assert data == before

    @pytest.mark.asyncio
    async def test_update_sends_nothing(self, home) -> None:  # noqa: F811
        await home.rule("Soir", conditions=_when("input.soir"), actions=OFF)
        await home.rule("Defaut", actions=ON)
        await home.set("input.soir", "on")
        home.sent()
        home.storage._data = _strip(home.storage._data)
        home.storage._invalidate_cache()
        assert home.storage._data[HANDLED_RULES_KEY] == {SALON: "soir"}
        await _reload(home)
        assert home.sent() == []
        assert home.storage._data[HANDLED_RULES_KEY] == {SALON: "maison__soir"}
        assert set(home.storage.rules) == {"maison__soir", "maison__defaut"}
        await home.set("input.soir", "off")
        assert home.sent() == [f"light.turn_on {SALON}"]

    @pytest.mark.asyncio
    async def test_same_name_in_two_projects(self, home) -> None:  # noqa: F811
        await home.rule("Soir", actions=ON)
        await _bureau(home)
        assert set(home.storage.rules) == {"maison__soir", "bureau__soir"}

    @pytest.mark.asyncio
    async def test_service_still_accepts_the_former_scenario_id(self, home) -> None:  # noqa: F811
        await home.api(api.ws_scenario_add, project_id="maison", name="Été")
        await home.hass.services.async_call(DOMAIN, "set_scenario", {"scenario": "ete"}, blocking=True)
        assert home.storage.active_scenario_of("maison") == "maison__ete"

    @pytest.mark.asyncio
    async def test_former_scenario_id_keeps_its_project(self, home) -> None:  # noqa: F811
        async def choose(error=None) -> None:
            call = home.hass.services.async_call(DOMAIN, "set_scenario", {"scenario": "ete"}, blocking=True)
            if error:
                with pytest.raises(ServiceValidationError) as err:
                    await call
                assert err.value.translation_key == error
            else:
                await call

        await home.api(api.ws_scenario_add, project_id="maison", name="Été")
        home.storage._data = _strip(home.storage._data)
        home.storage._invalidate_cache()
        former = _strip(await _export(home))
        await _reload(home)
        # Another project has a scenario of the same name since
        await home.api(api.ws_project_add, name="Bureau")
        await home.api(api.ws_scenario_add, project_id="bureau", name="Été")
        await choose()
        assert home.storage.active_scenario_of("maison") == "maison__ete"
        assert home.storage.active_scenario_of("bureau") != "bureau__ete"
        # Still known after an import, of a project or of everything
        current = await _export(home)
        assert FORMER_SCENARIOS_KEY not in current
        await _import(home, current, ["maison"])
        assert home.storage.former_scenario_ids["ete"] == "maison__ete"
        await home.storage.async_import_data(current)
        assert home.storage.former_scenario_ids["ete"] == "maison__ete"
        # Learnt from a former file too
        home.storage._data.pop(FORMER_SCENARIOS_KEY)
        await choose("scenario_ambiguous")
        await _import(home, former, ["maison"])
        await choose()
        # Forgotten with its scenario
        home.storage._data[FORMER_SCENARIOS_KEY]["ete"] = "maison__gone"
        await choose("scenario_ambiguous")

    @pytest.mark.asyncio
    async def test_former_file_replaces_the_same_project(self, home) -> None:  # noqa: F811
        await home.rule("Soir", actions=ON)
        data = _strip(await _export(home))
        assert set(data["rules"]) == {"soir"}
        await _import(home, data, ["maison"])
        assert set(home.storage.rules) == {"maison__soir"}


class TestChannels:
    @pytest.mark.asyncio
    async def test_project_still_changes_without_its_channel(self, home) -> None:  # noqa: F811
        await home.api(api.ws_settings_update, notification_channels=[PHONE, MAIL])
        await home.api(api.ws_project_update, project_id="maison", notify={"channels": ["ch_phone"]})
        await home.api(api.ws_settings_update, notification_channels=[MAIL])
        await home.api(api.ws_project_update, project_id="maison", enabled=False)
        assert home.storage.projects["maison"].enabled is False
        both = {"channels": ["ch_phone", "ch_mail"]}
        await home.api(api.ws_project_update, project_id="maison", notify=both)
        await home.api(api.ws_project_update, project_id="maison", notify={"channels": ["ch_mail"]})
        # Once removed, it is refused as any unknown channel
        await home.api(api.ws_project_update, project_id="maison", notify=both, error="unknown_channel")

    def test_incomplete_only_when_disabled(self) -> None:
        for kind in ("notify", "entity", "tts", "satellite", "script", "service"):
            stub = {"id": "a", "name": "A", "kind": kind}
            [channel] = parse_channels([{**stub, "enabled": False}])
            assert channel["target"] == "" and channel["enabled"] is False
            assert parse_channels([channel]) == [channel]
            with pytest.raises(ValueError):
                parse_channels([{**channel, "enabled": True}])
        with pytest.raises(ValueError):
            parse_channels([{**PHONE, "target": "light.a", "enabled": False}])
        assert parse_channels([PHONE])[0]["enabled"] is True

    @pytest.mark.asyncio
    async def test_disabled_channel_is_silent(self, home) -> None:  # noqa: F811
        sent = []
        home.hass.services.async_register("notify", "phone", callback(lambda call: sent.append(dict(call.data))))
        home.storage.notification_channels = [{**PHONE, "enabled": False}]
        home.coordinator.notifier.send(["ch_phone"], "T", "M", {}, {})
        await home.settle()
        assert sent == [] and not home.coordinator.log_storage.get_entries("notify")
        # It can be tried before it is enabled, unless it has no recipient
        assert await home.coordinator.notifier.async_test("ch_phone") is None
        assert len(sent) == 1
        home.storage.notification_channels = [{**PHONE, "target": "", "enabled": False}]
        assert await home.coordinator.notifier.async_test("ch_phone") == "no recipient"

    def test_merge(self) -> None:
        local = parse_channels([PHONE, MAIL])
        other = {"id": "x", "name": "mail", "kind": "notify", "target": "notify.other"}
        # Same name and type: the local one, as it is
        channels, ids = merge_channels(local, parse_channels([other]), update=False)
        assert channels == local and ids == {"x": "ch_mail"}
        # Updated: it keeps its id
        channels, ids = merge_channels(local, parse_channels([other]), update=True)
        assert channels[1]["id"] == "ch_mail" and channels[1]["target"] == "notify.other"
        # Same name, another type: a new channel
        script = {"id": "x", "name": "Mail", "kind": "script", "target": "script.mail"}
        channels, ids = merge_channels(local, parse_channels([script]), update=False)
        assert ids == {} and channels[:2] == local
        assert (channels[2]["name"], channels[2]["target"], channels[2]["enabled"]) == ("Mail 2", "", False)
        # A channel without recipient never erases one
        stub = {"id": "ch_mail", "name": "Mail", "kind": "notify", "enabled": False}
        assert merge_channels(local, parse_channels([stub]), update=True)[0] == local
        # Found by id first: the same local channel is not taken twice
        imported = parse_channels([{**other, "name": "Téléphone"}, {**PHONE, "name": "Autre"}])
        channels, ids = merge_channels(local, imported, update=True)
        assert ids == {"ch_phone": "ch_phone"} and len(channels) == 3


class TestExport:
    @pytest.mark.asyncio
    async def test_parts(self, home) -> None:  # noqa: F811
        home.storage.notification_channels = [PHONE, MAIL]
        await home.rule("Soir", actions=ON)
        await _bureau(home, notify=[{"channels": ["ch_mail"]}])

        full = await _export(home)
        assert full == home.storage.get_export_data()
        assert set(full["projects"]) == {"maison", "bureau"}
        assert await _export(home, projects=["maison", "bureau"]) == full

        part = await _export(home, projects=["bureau"], general=False)
        assert set(part) == {"projects", "rules", "scenarios", "notification_channels"}
        assert set(part["projects"]) == {"bureau"} and set(part["rules"]) == {"bureau__soir"}
        assert {s["project_id"] for s in part["scenarios"].values()} == {"bureau"}
        assert part["notification_channels"] == [
            {"id": "ch_mail", "name": "Mail", "kind": "notify", "enabled": False}
        ]

        general = await _export(home, projects=[])
        assert "projects" not in general and len(general["notification_channels"]) == 2
        # Read as a complete configuration, it would remove every project
        await home.api(api.ws_import_config, data=general, error="invalid_data")
        await home.api(api.ws_export_config, projects=["x"], general=False, error="not_found")


class TestImport:
    @pytest.mark.asyncio
    async def test_other_projects_are_untouched(self, home) -> None:  # noqa: F811
        await home.rule("Defaut", actions=ON)
        await _bureau(home)
        await home.set("input.soir", "on")
        data = await _export(home, projects=["bureau"], general=False)
        data["rules"]["bureau__soir"]["actions"] = [
            _action("light.turn_off", CUISINE), _action("climate.set_hvac_mode", BUREAU, data={"hvac_mode": "heat"}),
        ]
        home.storage._data[PAUSED_TARGETS_KEY] = {SALON: {"rule_id": "maison__defaut"}}
        before = copy.deepcopy(home.storage._data)
        since = home.storage._data[RULE_SINCE_KEY][SALON]
        home.sent()

        await _import(home, data, ["bureau"])
        assert home.storage._data[BASELINE_PROJECTS_KEY] == ["bureau"]
        await home.cycle()
        assert home.sent() == []
        after = home.storage._data
        assert after["rules"]["maison__defaut"] == before["rules"]["maison__defaut"]
        assert after["projects"] == before["projects"]
        assert after[PAUSED_TARGETS_KEY] == before[PAUSED_TARGETS_KEY]
        assert after[RULE_SINCE_KEY][SALON] == since
        assert after[HANDLED_RULES_KEY] == {
            SALON: "maison__defaut", CUISINE: "bureau__soir", BUREAU: "bureau__soir",
        }
        assert BASELINE_PROJECTS_KEY not in after
        # A later change is sent as usual
        await home.set("input.soir", "off")
        await home.set("input.soir", "on")
        assert f"light.turn_off {CUISINE}" in home.sent()

    @pytest.mark.asyncio
    async def test_nothing_sent_after_a_restart_before_the_first_cycle(self, home) -> None:  # noqa: F811
        await home.rule("Defaut", actions=ON)
        await _bureau(home)
        await home.set("input.soir", "on")
        data = await _export(home, projects=["bureau"], general=False)
        home.coordinator._startup_time += 10**6  # startup grace period
        await _import(home, data, ["bureau"])
        home.sent()
        await _reload(home)
        assert home.sent() == []
        assert home.storage._data[HANDLED_RULES_KEY][CUISINE] == "bureau__soir"

    @pytest.mark.asyncio
    async def test_project_is_replaced_entirely(self, home) -> None:  # noqa: F811
        await _bureau(home)
        data = await _export(home, projects=["bureau"], general=False)
        await home.api(api.ws_rule_add, project_id="bureau", name="Autre", actions=ON)
        await home.api(api.ws_scenario_add, project_id="bureau", name="Nuit")
        await _import(home, data, ["bureau"])
        assert set(home.storage.rules) == {"bureau__soir"}
        assert len(home.storage.scenarios_of("bureau")) == 1
        assert home.storage.targets == {CUISINE: "bureau"}
        assert list(home.storage.projects) == ["maison", "bureau"]

    @pytest.mark.asyncio
    async def test_nothing_notified(self, home) -> None:  # noqa: F811
        sent = []
        # callback: called in the loop, not in a thread the test would not wait for
        home.hass.services.async_register("notify", "phone", callback(lambda call: sent.append(call.data["message"])))
        home.storage.notification_channels = [PHONE]
        await _bureau(home, notify=[{"channels": ["ch_phone"], "on_end": True}])
        data = await _export(home, projects=["bureau"], general=False)
        await home.api(api.ws_project_delete, project_id="bureau")
        await home.set("input.soir", "on")
        await _import(home, data, ["bureau"])
        await home.cycle()
        assert sent == []
        assert home.storage._data[NOTIFIED_RULES_KEY] == ["bureau__soir"]
        await home.set("input.soir", "off")
        assert len(sent) == 1

    @pytest.mark.asyncio
    async def test_settings_only_when_chosen(self, home) -> None:  # noqa: F811
        home.storage.notification_channels = [MAIL]
        await _bureau(home, notify=[{"channels": ["ch_mail"]}])
        data = await _export(home)
        home.storage.notification_channels = [PHONE]
        home.storage.threshold_hysteresis = 2

        await _import(home, data, ["bureau"])
        assert home.storage.threshold_hysteresis == 2
        phone, mail = home.storage.notification_channels
        assert phone["enabled"] and phone["target"] == "notify.phone"
        assert mail == {**mail, "id": "ch_mail", "enabled": False, "target": "", "data": {}}

        await _import(home, data, [], general=True)
        assert home.storage.threshold_hysteresis == data["threshold_hysteresis"] != 2
        phone, mail = home.storage.notification_channels
        assert mail["enabled"] and mail["target"] == "notify.mail"
        assert set(home.storage.projects) == {"maison", "bureau"}

    @pytest.mark.asyncio
    async def test_rules_name_the_local_channel(self, home) -> None:  # noqa: F811
        home.storage.notification_channels = [MAIL]
        await _bureau(home, notify=[{"channels": ["ch_mail"]}])
        data = await _export(home, projects=["bureau"], general=False)
        home.storage.notification_channels = [{**MAIL, "id": "here"}]
        await _import(home, data, ["bureau"])
        assert home.storage.rules["bureau__soir"].notify[0]["channels"] == ["here"]
        assert len(home.storage.notification_channels) == 1

    @pytest.mark.asyncio
    async def test_complete_import_of_a_project_file_keeps_the_channels(self, home) -> None:  # noqa: F811
        home.storage.notification_channels = [PHONE, MAIL]
        await _bureau(home, notify=[{"channels": ["ch_mail"]}])
        channels = home.storage.notification_channels
        data = await _export(home, projects=["bureau"], general=False)
        await home.api(api.ws_import_config, data=data)
        assert home.storage.notification_channels == channels
        assert list(home.storage.projects) == ["bureau"]

    @pytest.mark.asyncio
    async def test_refused(self, home) -> None:  # noqa: F811
        await _bureau(home)
        data = await _export(home)
        await home.rule("Salon", actions=ON)
        before = copy.deepcopy(home.storage._data)

        taken = copy.deepcopy(data)
        taken["rules"]["bureau__soir"]["actions"] = [_action("light.turn_on", SALON)]
        res = await _import(home, taken, ["bureau"], error="target_conflict")
        named = copy.deepcopy(data)
        named["projects"]["bureau"]["name"] = "maison"
        await _import(home, named, ["bureau"], error="invalid_data")
        for value, projects, general in (
            (data, ["gone"], False), (data, [], False), ({"a": 1}, [], True), ({"rules": []}, ["a"], False),
        ):
            await _import(home, value, projects, general=general, error="invalid_data")
        assert home.storage._data == before, res

        # A problem in a project that is not chosen does not matter
        data["projects"]["maison"]["name"] = " "
        await _import(home, data, ["bureau"])
