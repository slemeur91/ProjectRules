"""Backend texts that Home Assistant's translation files cannot cover.

Entity names/states, device names, services and exceptions are translated
through strings.json / translations/*.json. The texts below are generated at
runtime and stored as plain strings (HA logbook entries, first
scenario name, device models), so they are localized here using the language
configured in Home Assistant (hass.config.language).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

SUPPORTED_LANGUAGES = ("en", "de", "fr")

_TEXTS: dict[str, dict[str, str]] = {
    "en": {
        # HA logbook entries
        "logbook_name": "Project Rules",
        "scenario_changed": "{project}: active scenario: {scenario}",
        # Default notification texts ({placeholders} filled when sent)
        "notify_title": "{project}",
        "notify_rule_start": "{rule}: started",
        "notify_rule_end": "{rule}: ended",
        "notify_scenario": "Scenario: {scenario}",
        "notify_test": "Test of the channel {channel}",
        "notify_rule_change": "{rule}: changed outside the rule – {changes}. {until}.",
        "notify_rule_resume": "{rule}: {targets} taken back ({reason})",
        "notify_change_item": "{name}: {state} (expected: {expected})",
        "notify_list_sep": "; ",
        "notify_until_time": "Taken back at {time}",
        "notify_until_first": "Taken back at {time} at the latest",
        "notify_until_rule": "Taken back when another rule wins",
        "notify_until_safety": "Respected until another rule wins",
        "notify_reason_timeout": "end of the delay",
        "notify_reason_match": "back to the expected state",
        "notify_reason_resumed": "Resume button",
        # Values of the targets in the notifications
        "percent": "{n}%",
        "not_value": "other than {value}",
        "attr_brightness": "brightness",
        "attr_current_position": "position",
        "attr_current_tilt_position": "tilt",
        "attr_temperature": "setpoint",
        "attr_target_temp_low": "low setpoint",
        "attr_target_temp_high": "high setpoint",
        "attr_percentage": "speed",
        "attr_humidity": "humidity",
        "attr_preset_mode": "preset",
        # First scenario of a new project
        # Device models
        "scenario_default": "Default",
        "model_project": "Project",
        "model_controller": "Controller",
    },
    "de": {
        "logbook_name": "Project Rules",
        "scenario_changed": "{project}: aktives Szenario: {scenario}",
        "notify_title": "{project}",
        "notify_rule_start": "{rule}: gestartet",
        "notify_rule_end": "{rule}: beendet",
        "notify_scenario": "Szenario: {scenario}",
        "notify_test": "Test des Kanals {channel}",
        "notify_rule_change": "{rule}: außerhalb der Regel geändert – {changes}. {until}.",
        "notify_rule_resume": "{rule}: {targets} wieder übernommen ({reason})",
        "notify_change_item": "{name}: {state} (erwartet: {expected})",
        "notify_list_sep": "; ",
        "notify_until_time": "Wieder übernommen um {time}",
        "notify_until_first": "Wieder übernommen spätestens um {time}",
        "notify_until_rule": "Wieder übernommen, wenn eine andere Regel gewinnt",
        "notify_until_safety": "Respektiert, bis eine andere Regel gewinnt",
        "notify_reason_timeout": "Ende der Frist",
        "notify_reason_match": "wieder im erwarteten Zustand",
        "notify_reason_resumed": "Schaltfläche Fortsetzen",
        "percent": "{n} %",
        "not_value": "nicht {value}",
        "attr_brightness": "Helligkeit",
        "attr_current_position": "Position",
        "attr_current_tilt_position": "Neigung",
        "attr_temperature": "Sollwert",
        "attr_target_temp_low": "unterer Sollwert",
        "attr_target_temp_high": "oberer Sollwert",
        "attr_percentage": "Geschwindigkeit",
        "attr_humidity": "Luftfeuchtigkeit",
        "attr_preset_mode": "Voreinstellung",
        "scenario_default": "Standard",
        "model_project": "Projekt",
        "model_controller": "Steuerung",
    },
    "fr": {
        "logbook_name": "Project Rules",
        "scenario_changed": "{project} : scénario actif : {scenario}",
        "notify_title": "{project}",
        "notify_rule_start": "{rule} : activée",
        "notify_rule_end": "{rule} : terminée",
        "notify_scenario": "Scénario : {scenario}",
        "notify_test": "Essai du canal {channel}",
        "notify_rule_change": "{rule} : modification hors de la règle – {changes}. {until}.",
        "notify_rule_resume": "{rule} : reprise de {targets} ({reason})",
        "notify_change_item": "{name} : {state} (attendu : {expected})",
        "notify_list_sep": " ; ",
        "notify_until_time": "Reprise à {time}",
        "notify_until_first": "Reprise à {time} au plus tard",
        "notify_until_rule": "Reprise au changement de règle",
        "notify_until_safety": "Respecté jusqu'au changement de règle",
        "notify_reason_timeout": "fin du délai",
        "notify_reason_match": "retour à l'état attendu",
        "notify_reason_resumed": "bouton Reprendre",
        "percent": "{n} %",
        "not_value": "autre que {value}",
        "attr_brightness": "luminosité",
        "attr_current_position": "position",
        "attr_current_tilt_position": "inclinaison",
        "attr_temperature": "consigne",
        "attr_target_temp_low": "consigne basse",
        "attr_target_temp_high": "consigne haute",
        "attr_percentage": "vitesse",
        "attr_humidity": "humidité",
        "attr_preset_mode": "préréglage",
        "scenario_default": "Par défaut",
        "model_project": "Projet",
        "model_controller": "Contrôleur",
    },
}

def language(hass: HomeAssistant | None) -> str:
    """Return the supported language matching the HA configuration (fallback en)."""
    lang = getattr(getattr(hass, "config", None), "language", None)
    if not isinstance(lang, str):
        return "en"
    lang = lang.lower()
    if lang in _TEXTS:
        return lang
    base = lang.split("-")[0].split("_")[0]
    return base if base in _TEXTS else "en"


def text(hass: HomeAssistant | None, key: str, **params: Any) -> str:
    """Return the localized text for key, formatted with params."""
    template = _TEXTS[language(hass)].get(key) or _TEXTS["en"].get(key, key)
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError):
        return template
