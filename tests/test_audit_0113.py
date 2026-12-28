"""Values that cannot be saved, a weather condition without any choice, large numbers."""
from __future__ import annotations

import pytest
from homeassistant.helpers.json import json_bytes

from custom_components.project_rules import api
from custom_components.project_rules.commands import parse_action
from custom_components.project_rules.models import Condition, ConditionType
from custom_components.project_rules.target_notify import _number
from tests.test_executor import ON, SALON
from tests.test_verify_pause import home  # noqa: F401

TOO_BIG = 12345678901234567890123


def _light(**data) -> dict:
    return {"service": "light.turn_on", "entity_ids": [SALON], **data}


class TestValuesThatCannotBeSaved:
    @pytest.mark.parametrize("text", [
        f"code: {TOO_BIG}", f"code: -{TOO_BIG}", f"codes: [1, {TOO_BIG}]",
        'effect: "\\ud83d"', '"\\ud83d": 1',
    ])
    def test_refused_in_an_action(self, text) -> None:
        with pytest.raises(ValueError, match="cannot be saved"):
            parse_action(_light(data_yaml=text))

    @pytest.mark.parametrize("value", [2**64 - 1, -(2**63), 1.5, "été 🙂"])
    def test_others_are_kept(self, value) -> None:
        action = parse_action(_light(data={"value": value}))
        assert action.data == {"value": value}
        json_bytes(action.to_dict())

    @pytest.mark.asyncio
    async def test_import(self, home) -> None:  # noqa: F811
        await home.rule("Soir", actions=ON)
        data = home.storage.get_export_data()
        rule = next(iter(data["rules"].values()))
        rule["priority"] = 1e30
        await home.api(api.ws_import_config, data=data, general=True)
        json_bytes(home.storage.get_raw_data())
        rule["name"] = "\ud83d"
        with pytest.raises(ValueError, match="cannot be saved"):
            await home.storage.async_import_data(data)
        assert [r.name for r in home.storage.rules.values()] == ["Soir"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("params", "met", "negated"), [
    ({"weather": []}, False, False),
    ({}, False, False),
    ({"weather": ["sunny"]}, True, False),
    ({"weather": "rainy"}, False, True),
    ({"states": ["rainy"]}, False, True),
])
async def test_weather_without_any_choice(home, params, met, negated) -> None:  # noqa: F811
    home.storage.weather_entity = "weather.maison"
    home.hass.states.async_set("weather.maison", "sunny")
    for negate, expected in ((False, met), (True, negated)):
        condition = Condition(type=ConditionType.WEATHER_IS, params=params, negate=negate)
        assert home.coordinator.engine.preview_condition(condition)["matched"] is expected


def test_large_numbers_in_full(hass) -> None:
    values = (20, 20.5, 1234.56, 123456.7, 1500000, 1234567.8)
    assert [_number(hass, v) for v in values] == ["20", "20,5", "1234,6", "123456,7", "1500000", "1234567,8"]
