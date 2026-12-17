"""State expected from the commands sent to a target.

After the commands of a rule were sent, the executor compares the state of
the target with what they should have given. Only the services known here
are checked; for any other service nothing is expected (never verified,
never paused).

A check reads either the state ("state") or an attribute ("@name").
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import State

    from .commands import Command

STATE = "state"
# Step of a thermostat that does not tell it, as assumed by Home Assistant
_TEMPERATURE_STEP = 0.5

# Domains whose state is simply "on" / "off"
_ON_OFF_DOMAINS = frozenset({
    "switch", "light", "fan", "input_boolean", "siren", "humidifier", "automation",
    "remote",
})


@dataclass(frozen=True, slots=True)
class Check:
    """Expected value of the state or of an attribute."""

    key: str
    value: Any
    # Numeric comparison with this tolerance (None: text comparison)
    tolerance: float | None = None
    # True: any value except this one
    negate: bool = False
    # Attribute holding the step of the target: it may round the value sent
    # to its step, so half a step is tolerated (default_step: when absent)
    step: str | None = None
    default_step: float = 0.0

    def _margin(self, state: State) -> float:
        """Largest difference with the expected value."""
        step = _num(state.attributes.get(self.step)) if self.step else None
        if step is None or not 0 < step < float("inf"):
            step = self.default_step
        return max(self.tolerance or 0.0, step / 2 + 1e-6 if step else 0.0)

    def matches(self, state: State | None) -> bool:
        """Whether the state of the target has the expected value."""
        actual = value_of(state, self.key)
        if actual is None:
            return False
        if self.tolerance is not None:
            try:
                return abs(float(actual) - float(self.value)) <= self._margin(state)
            except (TypeError, ValueError):
                return False
        same = str(actual).lower() == str(self.value).lower()
        return not same if self.negate else same

    def describe(self) -> str:
        """Short text for the logs."""
        name = self.key[1:] if self.key.startswith("@") else self.key
        return f"{name} {'≠' if self.negate else '='} {self.value}"


def value_of(state: State | None, key: str) -> Any:
    """Value of the state or of an attribute (None when absent)."""
    if state is None:
        return None
    if key == STATE:
        return state.state
    return state.attributes.get(key[1:])


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _numeric(
    key: str, value: Any, tolerance: float, step: str | None = None, default_step: float = 0.0
) -> list[Check]:
    number = _num(value)
    if number is None:
        return []
    return [Check(key, number, tolerance, step=step, default_step=default_step)]


def _climate_checks(domain: str, service: str, data: dict[str, Any]) -> list[Check]:
    checks: list[Check] = []
    if service == "set_temperature":
        for attr in ("temperature", "target_temp_low", "target_temp_high"):
            if attr in data:
                checks += _numeric(f"@{attr}", data[attr], 0.05, "target_temp_step", _TEMPERATURE_STEP)
        if data.get("hvac_mode"):
            checks.append(Check(STATE, data["hvac_mode"]))
    elif domain == "climate" and service == "set_hvac_mode" and data.get("hvac_mode"):
        checks.append(Check(STATE, data["hvac_mode"]))
    elif domain == "climate" and service == "set_preset_mode" and data.get("preset_mode"):
        checks.append(Check("@preset_mode", data["preset_mode"]))
    elif domain == "climate" and service in ("turn_on", "turn_off"):
        checks.append(Check(STATE, "off", negate=service == "turn_on"))
    return checks


def _light_checks(data: dict[str, Any]) -> list[Check]:
    brightness = _num(data.get("brightness"))
    if "brightness_pct" in data:
        pct = _num(data["brightness_pct"])
        brightness = None if pct is None else round(pct * 255 / 100)
    if brightness is None:
        return [Check(STATE, "on")]
    if brightness <= 0:
        # Home Assistant turns the light off
        return [Check(STATE, "off")]
    return [Check(STATE, "on"), Check("@brightness", brightness, 3)]


def _position_checks(domain: str, service: str, data: dict[str, Any]) -> list[Check]:
    if service in (f"open_{domain}", f"close_{domain}"):
        return [Check(STATE, "open" if service.startswith("open") else "closed")]
    if service == f"set_{domain}_position":
        return _numeric("@current_position", data.get("position"), 2)
    if service == "set_cover_tilt_position":
        return _numeric("@current_tilt_position", data.get("tilt_position"), 2)
    return []


def _value_checks(domain: str, service: str, data: dict[str, Any]) -> list[Check]:
    if domain in ("input_select", "select") and service == "select_option" and "option" in data:
        return [Check(STATE, data["option"])]
    if domain == "input_number" and service == "set_value":
        return _numeric(STATE, data.get("value"), 0.001)
    if domain == "number" and service == "set_value":
        return _numeric(STATE, data.get("value"), 0.001, "step")
    if domain in ("input_text", "text") and service == "set_value" and "value" in data:
        return [Check(STATE, data["value"])]
    if domain == "lock" and service in ("lock", "unlock"):
        return [Check(STATE, f"{service}ed")]
    if domain == "fan" and service == "set_percentage":
        return _numeric("@percentage", data.get("percentage"), 1, "percentage_step")
    if domain == "humidifier" and service == "set_humidity":
        return _numeric("@humidity", data.get("humidity"), 1)
    return []


def _checks(command: Command) -> list[Check]:
    """Checks of one command (none for an unknown service)."""
    domain, _, service = command.service.partition(".")
    data = command.data
    if domain in ("climate", "water_heater"):
        return _climate_checks(domain, service, data)
    if domain == "light" and service == "turn_on" and (
        "brightness_pct" in data or "brightness" in data
    ):
        return _light_checks(data)
    if domain in _ON_OFF_DOMAINS and service in ("turn_on", "turn_off"):
        return [Check(STATE, service[5:])]
    if domain in ("cover", "valve"):
        return _position_checks(domain, service, data)
    return _value_checks(domain, service, data)


def expected_checks(commands: list[Command]) -> dict[str, Check]:
    """Checks of the commands sent, in order: a later command wins."""
    merged: dict[str, Check] = {}
    for command in commands:
        for check in _checks(command):
            if check.key == STATE and check.value == "off" and not check.negate:
                # Switched off: what was asked before (brightness, set
                # point...) may no longer be shown, it is not checked
                merged = {key: value for key, value in merged.items() if key == STATE}
            merged[check.key] = check
    return merged


def transition_time(commands: list[Command]) -> float:
    """Longest transition asked to a light (seconds), before its final state."""
    times = [
        _num(command.data.get("transition")) or 0.0
        for command in commands if command.service.startswith("light.")
    ]
    # Bounds of Home Assistant
    return min(max([0.0, *times]), 6553.0)


def mismatches(checks: dict[str, Check], state: State | None) -> list[Check]:
    """Checks the state does not meet."""
    return [check for check in checks.values() if not check.matches(state)]
