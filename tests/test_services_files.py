"""Import and export services: failures reach the caller."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.project_rules import services
from custom_components.project_rules.const import DOMAIN
from tests.test_executor import home  # noqa: F401

PANEL = Path(services.__file__).parent


async def _call(home, service: str, **data) -> None:  # noqa: F811
    await home.hass.services.async_call(DOMAIN, service, data, blocking=True)


async def _refused(home, service: str, key: str, **data) -> str:  # noqa: F811
    with pytest.raises(HomeAssistantError) as err:
        await _call(home, service, **data)
    assert err.value.translation_key == key
    # Only a file that cannot be written is not the caller's error
    assert isinstance(err.value, ServiceValidationError) == (key != "export_failed")
    return err.value.translation_placeholders.get("error", "")


@pytest.mark.asyncio
async def test_export_then_import(home, tmp_path) -> None:  # noqa: F811
    home.hass.config.config_dir = str(tmp_path)
    await _call(home, "export_config", path="sauvegarde.yaml")
    file = tmp_path / DOMAIN / "sauvegarde.yaml"
    assert "Maison" in file.read_text()
    await _call(home, "import_config", path=str(file))
    assert list(home.storage.projects) == ["maison"]
    # Relative: found where the export wrote it, else in the config folder
    await _call(home, "import_config", path="sauvegarde.yaml")
    (tmp_path / "ailleurs.yaml").write_text(file.read_text())
    await _call(home, "import_config", path="ailleurs.yaml")
    assert list(home.storage.projects) == ["maison"]


@pytest.mark.asyncio
async def test_refused(home, tmp_path, monkeypatch) -> None:  # noqa: F811
    home.hass.config.config_dir = str(tmp_path)
    await _refused(home, "export_config", "export_path", path="../configuration.yaml")
    await _refused(home, "import_config", "import_path", path="/etc/hosts")
    await _refused(home, "import_config", "import_missing", path=str(tmp_path / "x.yaml"))

    file = tmp_path / "f.yaml"
    for content in (b"a: [", b"\xff\xfe\x00\xd8"):
        file.write_bytes(content)
        assert await _refused(home, "import_config", "import_unreadable", path=str(file))
    for content in ("", "a: 1", "projects: []"):
        file.write_text(content)
        assert await _refused(home, "import_config", "import_invalid", path=str(file))
    assert list(home.storage.projects) == ["maison"]  # untouched

    monkeypatch.setattr(services, "MAX_IMPORT_FILE_SIZE", 2)
    await _refused(home, "import_config", "import_too_large", path=str(file))
    # The export folder cannot be created
    (tmp_path / DOMAIN).write_text("")
    assert await _refused(home, "export_config", "export_failed")


@pytest.mark.parametrize("name", ["strings.json", *(f"translations/{x}.json" for x in ("de", "en", "fr"))])
def test_texts(name) -> None:
    texts = json.loads((PANEL / name).read_text())["exceptions"]
    for key, english in services._FILE_ERRORS.items():
        values = dict.fromkeys(("path", "folder", "error", "limit"), "x")
        assert texts[key]["message"].format(**values)
        for value in values:
            assert (f"{{{value}}}" in texts[key]["message"]) == (f"{{{value}}}" in english)
