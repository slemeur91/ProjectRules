"""Action data read from entities through templates."""
from __future__ import annotations

import pytest
import pytest_asyncio

from custom_components.project_rules import api
from custom_components.project_rules.commands import parse_action
from custom_components.project_rules.const import HANDLED_RULES_KEY, STARTUP_GRACE_PERIOD
from tests.test_executor import BUREAU, Home, _action, _when

SETPOINT = "input_number.consigne"
HEAT = [_action("climate.set_temperature", BUREAU,
                data_yaml="temperature: \"{{ states('input_number.consigne') }}\"")]


@pytest_asyncio.fixture
async def home(hass, entry) -> Home:
    """Project "Maison", out of the grace period."""
    home = Home(hass, entry)
    home.coordinator._startup_time -= STARTUP_GRACE_PERIOD + 1
    await home.api(api.ws_project_add, name="Maison")
    await home.cycle()
    return home


async def _setpoint(home: Home, value: str) -> None:
    home.hass.states.async_set(SETPOINT, value)
    await home.cycle()


async def _winning(home: Home) -> None:
    home.hass.states.async_set(SETPOINT, "19.5")
    await home.rule("Confort", conditions=_when("input.soir"), actions=HEAT)
    await home.set("input.soir", "on")


class TestTemplates:
    @pytest.mark.asyncio
    async def test_rendered_when_sent(self, home) -> None:
        await _winning(home)
        assert home.calls == [("climate.set_temperature", {"temperature": 19.5, "entity_id": BUREAU})]
        # Stored and logged as rendered
        assert home.storage.rules["maison__confort"].actions[0].data == {
            "temperature": "{{ states('input_number.consigne') }}"}
        assert home.logged("command_sent") == ["climate.set_temperature (temperature: 19.5)"]

    @pytest.mark.asyncio
    async def test_sent_again_when_the_value_changes(self, home) -> None:
        await _winning(home)
        home.sent()
        assert SETPOINT in home.coordinator._tracked_entities
        await _setpoint(home, "21")
        assert home.calls == [("climate.set_temperature", {"temperature": 21, "entity_id": BUREAU})]
        assert home.logged("value_changed") == ["climate.set_temperature (temperature: 21)"]
        home.sent()
        # Same value (attribute change only), or a manual change of the target: nothing
        home.hass.states.async_set(SETPOINT, "21", {"min": 5})
        await home.cycle()
        await home.set(BUREAU, "heat")
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_not_sent_again_when_the_rule_no_longer_wins(self, home) -> None:
        await _winning(home)
        await home.set("input.soir", "off")
        home.sent()
        await _setpoint(home, "22")
        assert home.sent() == []

    @pytest.mark.asyncio
    async def test_import_baseline_then_change(self, home) -> None:
        await _winning(home)
        data = home.storage.get_export_data()
        home.sent()
        await home.api(api.ws_import_config, data=data)
        await home.cycle()
        await home.cycle()
        assert home.sent() == []
        assert home.storage._data[HANDLED_RULES_KEY] == {BUREAU: "maison__confort"}
        await _setpoint(home, "20")
        assert home.calls == [("climate.set_temperature", {"temperature": 20, "entity_id": BUREAU})]

    @pytest.mark.asyncio
    async def test_failing_template_is_an_error(self, home) -> None:
        bad = [_action("climate.set_temperature", BUREAU, data={"temperature": "{{ 1 / 0 }}"})]
        await home.rule("Confort", conditions=_when("input.soir"), actions=bad)
        await home.set("input.soir", "on")
        assert home.calls == []
        assert home.coordinator.executor.status(BUREAU)["status"] == "retry"
        assert "division by zero" in home.coordinator.executor.status(BUREAU)["error"]

    @pytest.mark.asyncio
    async def test_rendered_target_is_refused(self, home) -> None:
        sneaky = [_action("climate.set_temperature", BUREAU,
                          data={"x": "{{ {'entity_id': 'light.cuisine'} }}"})]
        await home.rule("Confort", conditions=_when("input.soir"), actions=sneaky)
        await home.set("input.soir", "on")
        assert home.calls == []
        assert "Rules chooses the target" in home.coordinator.executor.status(BUREAU)["error"]

    @pytest.mark.asyncio
    async def test_invalid_syntax_refused_when_saved(self, home) -> None:
        await home.api(api.ws_rule_add, project_id="maison", name="X",
                       actions=[_action("climate.set_temperature", BUREAU, data={"temperature": "{{ 1 "})],
                       error="invalid_actions")


@pytest.mark.parametrize("value", [
    "{% for x in [1, 2] %}{% if x == 2 %}{% break %}{% endif %}{{ x }}{% endfor %}",
    "{% set l = [] %}{% do l.append(1) %}{{ l[0] }}",
])
def test_extra_tags_of_home_assistant_are_accepted(value: str) -> None:
    action = {"service": "light.turn_on", "entity_ids": ["light.a"], "data": {"brightness": value}}
    assert parse_action(action).data == {"brightness": value}
