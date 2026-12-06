"""Реєстрація вбудованої картки Lovelace.

За зразком гайда спільноти «Embedded Lovelace Card in a Home Assistant
Integration» (https://community.home-assistant.io/t/developer-guide-embedded-lovelace-card-in-a-home-assistant-integration/974909)
і з урахуванням різниці версій HA (wiener-linien-austria):
- HA <= 2026.1: LovelaceData.mode == "storage";
- HA >= 2026.2: LovelaceData.resource_mode == "storage".

Механізм: інтеграція віддає JS картки зі своєї папки frontend/
за статичним шляхом /ha_power_outage_clock_static/ і додає його як
ресурс Lovelace (тип module, з ?v=<версія> проти кешу). Тому картка
завжди в тій самій версії, що й інтеграція, і користувачу не треба
нічого додавати вручну в ресурси. У режимі YAML ресурс не
створюється — тоді картку треба додати вручну (див. README).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_call_later

from ..const import JSMODULES, URL_BASE

_LOGGER = logging.getLogger(__name__)

# Скільки разів чекати, поки Lovelace завантажить ресурси (крок — 5 с).
_MAX_WAIT_TICKS = 24


class JSModuleRegistration:
    """Реєструє JS-модулі картки в Home Assistant."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Ініціалізувати реєстратор."""
        self.hass = hass

    def _lovelace(self) -> Any | None:
        """Об'єкт Lovelace або None, якщо ще не готовий."""
        return self.hass.data.get("lovelace")

    @staticmethod
    def _is_storage_mode(lovelace: Any) -> bool:
        """Чи Lovelace у режимі storage (ресурси — у сховищі, а не в YAML)."""
        mode = getattr(lovelace, "resource_mode", None) or getattr(
            lovelace, "mode", None
        )
        return mode == "storage"

    async def async_register(self) -> None:
        """Зареєструвати статичний шлях і модулі картки."""
        await self._async_register_path()
        await self._async_wait_for_lovelace_resources()

    async def _async_register_path(self) -> None:
        """Зареєструвати статичний HTTP-шлях до папки frontend/."""
        try:
            await self.hass.http.async_register_static_paths(
                [StaticPathConfig(URL_BASE, Path(__file__).parent, False)]
            )
            _LOGGER.debug("Path registered: %s -> %s", URL_BASE, Path(__file__).parent)
        except RuntimeError:
            # Статичні шляхи не можна перереєструвати — це нормально
            # при перезавантаженні запису.
            _LOGGER.debug("Path already registered: %s", URL_BASE)

    async def _async_wait_for_lovelace_resources(self) -> None:
        """Дочекатися завантаження ресурсів Lovelace і зареєструвати модулі."""

        async def _check_loaded(_now: Any, tick: int = 0) -> None:
            lovelace = self._lovelace()
            if lovelace is None or not self._is_storage_mode(lovelace):
                if lovelace is None and tick < _MAX_WAIT_TICKS:
                    async_call_later(
                        self.hass, 5, lambda now: _check_loaded(now, tick + 1)
                    )
                elif lovelace is not None:
                    _LOGGER.debug(
                        "Lovelace is not in storage mode — card resource "
                        "is not auto-registered (add it manually)"
                    )
                return
            resources = getattr(lovelace, "resources", None)
            if resources is None or not resources.loaded:
                if tick < _MAX_WAIT_TICKS:
                    _LOGGER.debug("Lovelace resources not loaded, retrying in 5s")
                    async_call_later(
                        self.hass, 5, lambda now: _check_loaded(now, tick + 1)
                    )
                return
            await self._async_register_modules(lovelace)

        await _check_loaded(0)

    async def _async_register_modules(self, lovelace: Any) -> None:
        """Зареєструвати або оновити JS-модулі картки."""
        _LOGGER.debug("Installing JavaScript modules")
        existing_resources = [
            r
            for r in lovelace.resources.async_items()
            if r["url"].startswith(URL_BASE)
        ]
        for module in JSMODULES:
            url = f"{URL_BASE}/{module['filename']}"
            registered = False
            for resource in existing_resources:
                if self._get_path(resource["url"]) == url:
                    registered = True
                    if self._get_version(resource["url"]) != module["version"]:
                        _LOGGER.info(
                            "Updating %s to version %s",
                            module["name"],
                            module["version"],
                        )
                        await lovelace.resources.async_update_item(
                            resource["id"],
                            {
                                "res_type": "module",
                                "url": f"{url}?v={module['version']}",
                            },
                        )
                    break
            if not registered:
                _LOGGER.info(
                    "Registering %s version %s", module["name"], module["version"]
                )
                await lovelace.resources.async_create_item(
                    {
                        "res_type": "module",
                        "url": f"{url}?v={module['version']}",
                    }
                )

    @staticmethod
    def _get_path(url: str) -> str:
        """Шлях URL без параметрів."""
        return url.split("?")[0]

    @staticmethod
    def _get_version(url: str) -> str:
        """Версія з URL (?v=...)."""
        parts = url.split("?")
        if len(parts) > 1 and parts[1].startswith("v="):
            return parts[1].replace("v=", "")
        return "0"

    async def async_unregister(self) -> None:
        """Видалити ресурси Lovelace, створені інтеграцією."""
        lovelace = self._lovelace()
        if lovelace is None or not self._is_storage_mode(lovelace):
            return
        resources = getattr(lovelace, "resources", None)
        if resources is None:
            return
        for module in JSMODULES:
            url = f"{URL_BASE}/{module['filename']}"
            for resource in [
                r for r in resources.async_items() if r["url"].startswith(url)
            ]:
                await resources.async_delete_item(resource["id"])
