"""Адреси Yasno: група відключень за адресою будинку.

Публічний API app.yasno.ua, ключа не треба, звичайний GET
(перевірено живцем 03.12.2026):
- regions -> [{id, value, dsos: [{id, name}]}]
  (Київ id 25, DSO 902; Дніпро id 3, DSO 301 DnEM і 303 ЦЕК);
- streets?regionId=&dsoId=&query= -> [{id, value}];
- houses?regionId=&streetId=&dsoId=&query= -> [{id, value}];
- group?regionId=&streetId=&houseId=&dsoId= -> {"group": N, "subgroup": M}
  (група — "N.M", наприклад {"group": 19, "subgroup": 1} -> "19.1").
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

YASNO_ADDRESS_BASE = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2"
)
REGIONS_URL = f"{YASNO_ADDRESS_BASE}/regions"
STREETS_URL = f"{YASNO_ADDRESS_BASE}/streets"
HOUSES_URL = f"{YASNO_ADDRESS_BASE}/houses"
GROUP_URL = f"{YASNO_ADDRESS_BASE}/group"


class YasnoAddressError(Exception):
    """Помилка запиту до API адрес Yasno."""


class YasnoAddressNotFoundError(YasnoAddressError):
    """API адрес повернув 404: для цієї адреси даних нема.

    Це не проблема з мережею (404 — відповідь сервера, а не
    розрив з'єднання): наприклад, /group 06.12.2026 повертає 404
    для всіх перевірених адрес Дніпра, а для Києва працює.
    """


async def _get_json(
    hass: HomeAssistant, url: str, params: dict[str, Any]
) -> Any:
    """GET до API адрес, повернути розібраний JSON."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(30):
            async with session.get(url, params=params) as response:
                if response.status == 404:
                    raise YasnoAddressNotFoundError(
                        f"Не знайдено (404): {url}"
                    )
                response.raise_for_status()
                return await response.json()
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise YasnoAddressError(f"Не вдалося дістатись {url}: {err}") from err


async def async_fetch_regions(hass: HomeAssistant) -> list[dict]:
    """Список областей Yasno з постачальниками (DSO)."""
    data = await _get_json(hass, REGIONS_URL, {})
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (regions)")
    return data


async def async_fetch_streets(
    hass: HomeAssistant, region_id: int, dso_id: int, query: str
) -> list[dict]:
    """Вулиці за пошуковим запитом: [{id, value}]."""
    data = await _get_json(
        hass,
        STREETS_URL,
        {"regionId": region_id, "dsoId": dso_id, "query": query},
    )
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (streets)")
    return data


async def async_fetch_houses(
    hass: HomeAssistant, region_id: int, dso_id: int, street_id: int, query: str
) -> list[dict]:
    """Будинки вулиці за пошуковим запитом: [{id, value}]."""
    data = await _get_json(
        hass,
        HOUSES_URL,
        {
            "regionId": region_id,
            "streetId": street_id,
            "dsoId": dso_id,
            "query": query,
        },
    )
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (houses)")
    return data


async def async_fetch_group_by_address(
    hass: HomeAssistant,
    region_id: int,
    dso_id: int,
    street_id: int,
    house_id: int,
) -> str:
    """Група відключень будинку: "19.1"."""
    data = await _get_json(
        hass,
        GROUP_URL,
        {
            "regionId": region_id,
            "streetId": street_id,
            "houseId": house_id,
            "dsoId": dso_id,
        },
    )
    if not isinstance(data, dict):
        raise YasnoAddressError("Несподівана відповідь API адрес (group)")
    group, subgroup = data.get("group"), data.get("subgroup")
    if group is None or subgroup is None:
        raise YasnoAddressError("API адрес не повернув групу для будинку")
    return f"{group}.{subgroup}"
