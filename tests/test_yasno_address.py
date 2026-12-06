"""Unit-тести API адрес Yasno (моки aiohttp, без мережі).

Ендпоінти перевірено живцем 03.12.2026 (див. yasno_address.py):
regions, streets, houses, group.
"""

import re

import pytest
from homeassistant.core import HomeAssistant

from custom_components.ha_power_outage_clock.yasno_address import (
    YasnoAddressError,
    YasnoAddressNotFoundError,
    async_fetch_group_by_address,
    async_fetch_houses,
    async_fetch_regions,
    async_fetch_streets,
)

BASE = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2"
)


async def test_regions(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        f"{BASE}/regions",
        json=[
            {
                "id": 25,
                "value": "Київ",
                "dsos": [{"id": 902, "name": "ТОВ «ДТЕК КИЇВСЬКІ ЕЛЕКТРОМЕРЕЖІ»"}],
            },
            {
                "id": 3,
                "value": "Дніпро",
                "dsos": [
                    {"id": 301, "name": "ДнЕМ"},
                    {"id": 303, "name": "ЦЕК"},
                ],
            },
        ],
    )
    regions = await async_fetch_regions(hass)
    assert regions[0]["id"] == 25
    assert regions[0]["dsos"][0]["id"] == 902
    assert [d["id"] for d in regions[1]["dsos"]] == [301, 303]


async def test_streets(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    streets = await async_fetch_streets(hass, 25, 902, "Хрещатик")
    assert streets == [{"id": 907, "value": "вул. Хрещатик"}]


async def test_houses(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[
            {"id": 41682, "value": "1"},
            {"id": 41683, "value": "1/2"},
            {"id": 41686, "value": "10Б"},
        ],
    )
    houses = await async_fetch_houses(hass, 25, 902, 907, "1")
    assert [h["value"] for h in houses] == ["1", "1/2", "10Б"]


async def test_group_by_address(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        re.compile(r"addresses/v2/group.*"),
        json={"group": 19, "subgroup": 1},
    )
    assert await async_fetch_group_by_address(hass, 25, 902, 907, 41682) == "19.1"


async def test_group_not_found(hass: HomeAssistant, aioclient_mock):
    """404 на /group — окремий YasnoAddressNotFoundError, а не
    загальна помилка з'єднання (Дніпро, перевірено живцем 06.12)."""
    aioclient_mock.get(re.compile(r"addresses/v2/group.*"), status=404)
    with pytest.raises(YasnoAddressNotFoundError):
        await async_fetch_group_by_address(hass, 25, 902, 907, 1)


async def test_group_server_error(hass: HomeAssistant, aioclient_mock):
    """500 на /group — звичайний YasnoAddressError, не NotFound."""
    aioclient_mock.get(re.compile(r"addresses/v2/group.*"), status=500)
    with pytest.raises(YasnoAddressError) as excinfo:
        await async_fetch_group_by_address(hass, 25, 902, 907, 1)
    assert not isinstance(excinfo.value, YasnoAddressNotFoundError)


async def test_streets_not_found(hass: HomeAssistant, aioclient_mock):
    """404 кидається з _get_json для всіх ендпоінтів, не тільки /group."""
    aioclient_mock.get(re.compile(r"addresses/v2/streets.*"), status=404)
    with pytest.raises(YasnoAddressNotFoundError):
        await async_fetch_streets(hass, 25, 902, "Хрещатик")


async def test_regions_bad_format(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(f"{BASE}/regions", json={"unexpected": True})
    with pytest.raises(YasnoAddressError):
        await async_fetch_regions(hass)
