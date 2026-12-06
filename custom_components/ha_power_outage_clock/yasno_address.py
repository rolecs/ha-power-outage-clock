"""Адреси Yasno: група відключень за адресою будинку.

Публічний API app.yasno.ua, ключа не треба, звичайний GET
(перевірено живцем 03.12.2026):
- regions -> [{id, value, dsos: [{id, name}], hasCities: bool}]
  (Київ id 25, DSO 902; Дніпро id 3, DSO 301 DnEM і 303 ЦЕК);
- cities?regionId=&dsoId=&query= -> [{id, value}]
  (Дніпро: 1085 поселень; Київ: порожній список — міст нема);
- streets?regionId=&dsoId=&query=[&cityId=] -> [{id, value}];
- houses?regionId=&streetId=&dsoId=&query=[&cityId=] -> [{id, value}];
- group?regionId=&streetId=&houseId=&dsoId=[&cityId=]
  -> {"group": N, "subgroup": M}
  (група — "N.M", наприклад {"group": 19, "subgroup": 1} -> "19.1").

cityId обов'язковий для областей з населеними пунктами
(перевірено живцем 06.12.2026): без нього пошук вулиць дає
дублікати з усієї області, а /group — 404 для всіх адрес
Дніпра; з cityId=6 (м. Дніпро) «Вінницька» дає одну вулицю
id 548, будинок «1» id 22530 і групу 17.1. Для Києва міст
нема, cityId не передається.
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
CITIES_URL = f"{YASNO_ADDRESS_BASE}/cities"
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
    """Список областей Yasno з постачальниками (DSO).

    Кожна область має прапорець hasCities: true — в області є
    населені пункти, і адреси шукаються з cityId; false (Київ) —
    міст нема, cityId не передається.
    """
    data = await _get_json(hass, REGIONS_URL, {})
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (regions)")
    return data


async def async_fetch_cities(
    hass: HomeAssistant, region_id: int, dso_id: int, query: str
) -> list[dict]:
    """Населені пункти області за пошуковим запитом: [{id, value}]."""
    data = await _get_json(
        hass,
        CITIES_URL,
        {"regionId": region_id, "dsoId": dso_id, "query": query},
    )
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (cities)")
    return data


async def async_fetch_streets(
    hass: HomeAssistant,
    region_id: int,
    dso_id: int,
    query: str,
    city_id: int | None = None,
) -> list[dict]:
    """Вулиці за пошуковим запитом: [{id, value}].

    city_id — населений пункт (None — область без міст, як Київ).
    Без cityId для областей з містами пошук повертає дублікати
    з усієї області, а /group потім дає 404.
    """
    params: dict[str, Any] = {
        "regionId": region_id,
        "dsoId": dso_id,
        "query": query,
    }
    if city_id is not None:
        params["cityId"] = city_id
    data = await _get_json(hass, STREETS_URL, params)
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (streets)")
    return data


async def async_fetch_houses(
    hass: HomeAssistant,
    region_id: int,
    dso_id: int,
    street_id: int,
    query: str,
    city_id: int | None = None,
) -> list[dict]:
    """Будинки вулиці за пошуковим запитом: [{id, value}]."""
    params: dict[str, Any] = {
        "regionId": region_id,
        "streetId": street_id,
        "dsoId": dso_id,
        "query": query,
    }
    if city_id is not None:
        params["cityId"] = city_id
    data = await _get_json(hass, HOUSES_URL, params)
    if not isinstance(data, list):
        raise YasnoAddressError("Несподівана відповідь API адрес (houses)")
    return data


async def async_fetch_group_by_address(
    hass: HomeAssistant,
    region_id: int,
    dso_id: int,
    street_id: int,
    house_id: int,
    city_id: int | None = None,
) -> str:
    """Група відключень будинку: "19.1"."""
    params: dict[str, Any] = {
        "regionId": region_id,
        "streetId": street_id,
        "houseId": house_id,
        "dsoId": dso_id,
    }
    if city_id is not None:
        params["cityId"] = city_id
    data = await _get_json(hass, GROUP_URL, params)
    if not isinstance(data, dict):
        raise YasnoAddressError("Несподівана відповідь API адрес (group)")
    group, subgroup = data.get("group"), data.get("subgroup")
    if group is None or subgroup is None:
        raise YasnoAddressError("API адрес не повернув групу для будинку")
    return f"{group}.{subgroup}"
