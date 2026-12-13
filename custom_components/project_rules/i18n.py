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
