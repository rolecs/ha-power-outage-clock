"""Опитування джерела розкладу відключень.

Координатор тягне JSON звичайним GET (без ключа і авторизації),
розбирає його розбірником з parsers.py і рахує похідні дані:
статистику, diff/appeared проти попереднього розкладу і смужки
історії змін (slivers). При недоступному або застарілому джерелі
координатор не оновлює дані — сенсор тримає останній добрий
розклад, як робив сервер v3.4.21 і як робить ha-svitlo-yeah.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_USE_CUSTOM_SOURCE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FORMAT_GPV,
    FORMAT_YASNO,
    resolve_source,
)
from .parsers import (
    KYIV,
    compute_appeared,
    compute_diff,
    parse_gpv,
    parse_yasno,
    stats_for_days,
    update_slivers,
)

_LOGGER = logging.getLogger(__name__)

# Дані старші за це — застарілі: тримаємо останній розклад, як у
# ha-svitlo-yeah (поріг свіжості там теж 2 дні за fact.update).
STALE_AFTER = timedelta(days=2)


def get_config_value(
    entry: ConfigEntry, key: str, default: Any = None
) -> Any:
    """Значення налаштування: options перебивають data (як у ha-yasno-outages)."""
    return entry.options.get(key, entry.data.get(key, default))


async def async_fetch_schedule(
    hass: HomeAssistant, url: str, fmt: str, group: str
) -> dict:
    """Завантажити JSON з джерела і розібрати його. UpdateFailed — при
    будь-якій проблемі (мережа, формат, невідома група)."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(60):
            async with session.get(url) as response:
                response.raise_for_status()
                text = await response.text()
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise UpdateFailed(f"Не вдалося отримати розклад з {url}: {err}") from err
    # GitHub віддає raw-JSON з Content-Type: text/plain, а aiohttp
    # response.json() такий тип відхиляє — тому розбираємо текст самі.
    try:
        doc = json.loads(text)
    except ValueError as err:
        raise UpdateFailed(f"Джерело повернуло не JSON: {err}") from err
    try:
        if fmt == FORMAT_GPV:
            return parse_gpv(doc, group)
        if fmt == FORMAT_YASNO:
            return parse_yasno(doc, group)
        raise UpdateFailed(f"Невідомий формат джерела: {fmt}")
    except ValueError as err:
        raise UpdateFailed(str(err)) from err


class PowerOutageClockCoordinator(DataUpdateCoordinator[dict]):
    """Координатор розкладу відключень для однієї черги/групи."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Ініціалізувати координатор."""
        self.entry = entry
        scan_interval = int(
            get_config_value(entry, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            or DEFAULT_SCAN_INTERVAL
        )
        super().__init__(
            hass,
            _LOGGER,
            name="Power Outage Clock",
            update_interval=timedelta(minutes=scan_interval),
        )
        self._prev_days: list[dict] = []
        self._slivers: dict = {"today": [], "tomorrow": []}
        self._slivers_date: str | None = None

    def _settings(self) -> tuple[str, str, str, str]:
        """(область, група, URL, формат) з налаштувань запису."""
        region = str(get_config_value(self.entry, CONF_REGION, "vinnytsia"))
        group = str(get_config_value(self.entry, CONF_GROUP, "3.2"))
        use_custom = bool(
            get_config_value(self.entry, CONF_USE_CUSTOM_SOURCE, False)
        )
        custom_url = str(get_config_value(self.entry, CONF_CUSTOM_URL, "") or "")
        custom_format = str(
            get_config_value(self.entry, CONF_CUSTOM_FORMAT, FORMAT_GPV)
        )
        url, fmt = resolve_source(region, use_custom, custom_url, custom_format)
        return region, group, url, fmt

    async def _async_update_data(self) -> dict:
        """Опитати джерело і зібрати дані для сенсора."""
        region, group, url, fmt = self._settings()
        parsed = await async_fetch_schedule(self.hass, url, fmt, group)
        last_update_dt = parsed.get("last_update_dt")
        if isinstance(last_update_dt, datetime):
            if dt_util.now(KYIV) - last_update_dt > STALE_AFTER:
                raise UpdateFailed(
                    f"Дані джерела застарілі: {parsed.get('last_update')}"
                )
        days = parsed["days"]
        today_label = days[0]["date"] if days else None
        if self._slivers_date is not None and today_label != self._slivers_date:
            # Настав новий день — історія смужок починається заново.
            self._slivers = {"today": [], "tomorrow": []}
        self._slivers = update_slivers(
            self._slivers,
            parsed["halves"]["today"],
            parsed["halves"]["tomorrow"],
        )
        self._slivers_date = today_label
        data = {
            **parsed,
            "region": region,
            "stats": stats_for_days(days),
            "diff": compute_diff(self._prev_days, days),
            "appeared": compute_appeared(self._prev_days, days),
            "slivers": self._slivers,
        }
        self._prev_days = days
        return data
