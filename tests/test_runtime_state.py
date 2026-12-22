"""Runtime state kept in the store: one way to read it and to write it."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from custom_components.project_rules import api
from tests.helpers import _make_connection, _make_coordinator, _make_hass


@pytest.fixture
def store(storage):
    """Storage whose saves are counted."""
    storage._data = {}
    storage.schedule_save = MagicMock()
    return storage


def test_write_saves_only_a_change(store) -> None:
    store.write_state("k", {"a": 1})
    store.write_state("k", {"a": 1})
    assert store.schedule_save.call_count == 1
    store.write_state("k", None)
    store.write_state("k", None)
    assert store.schedule_save.call_count == 2 and "k" not in store._data


def test_an_empty_value_is_not_an_absent_one(store) -> None:
    """The first cycle after an import is recognized by the absence of the state."""
    store.write_state("k", [])
    assert store.read_state("k", list) == [] and store.schedule_save.called


def test_damaged_state_is_absent(store) -> None:
    store._data = {"k": "x"}
    assert store.read_state("k", dict) is None
    store.state_dict("k")["a"] = 1
    assert store.read_state("k", dict) == {"a": 1}


@pytest.mark.asyncio
async def test_failed_condition_preparation_is_not_hidden(store) -> None:
    """A TypeError used to be swallowed."""
    coordinator = _make_coordinator()
    coordinator.engine.async_prepare_ha_conditions.side_effect = TypeError("bug")
    with pytest.raises(TypeError, match="bug"):
        await api.ws_rule_preview_conditions(
            _make_hass(), _make_connection(), {"id": 1, "conditions": []}, store, coordinator
        )
