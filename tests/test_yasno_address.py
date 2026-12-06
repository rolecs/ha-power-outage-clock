"""Unit-тести API адрес Yasno (моки aiohttp, без мережі).

Ендпоінти перевірено живцем 03.12.2026 (див. yasno_address.py):
regions, streets, houses, group. cities і cityId — живцем
06.12.2026: Дніпро без cityId дає дублікати і 404 на /group,
з cityId=6 (м. Дніпро) ланцюжок працює до групи 17.1.
"""

import re

import pytest
from homeassistant.core import HomeAssistant

from custom_components.ha_power_outage_clock.yasno_address import (
    YasnoAddressError,
    YasnoAddressNotFoundError,
    async_fetch_cities,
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
                "hasCities": False,
                "dsos": [{"id": 902, "name": "ТОВ «ДТЕК КИЇВСЬКІ ЕЛЕКТРОМЕРЕЖІ»"}],
            },
            {
                "id": 3,
                "value": "Дніпро",
                "hasCities": True,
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
    assert regions[0]["hasCities"] is False
    assert [d["id"] for d in regions[1]["dsos"]] == [301, 303]
    assert regions[1]["hasCities"] is True


async def test_cities(hass: HomeAssistant, aioclient_mock):
    """Живі значення Дніпра 06.12.2026: query=Дніпро, м. Дніпро id 6."""
    aioclient_mock.get(
        re.compile(r"addresses/v2/cities.*"),
        json=[{"id": 6, "value": "м. Дніпро"}],
    )
    cities = await async_fetch_cities(hass, 3, 301, "Дніпро")
    assert cities == [{"id": 6, "value": "м. Дніпро"}]
    url = str(aioclient_mock.mock_calls[0][1])
    assert "regionId=3" in url
    assert "dsoId=301" in url
    assert "query=" in url


async def test_cities_bad_format(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        re.compile(r"addresses/v2/cities.*"), json={"unexpected": True}
    )
    with pytest.raises(YasnoAddressError):
        await async_fetch_cities(hass, 3, 301, "Дніпро")


async def test_streets_with_city_id(hass: HomeAssistant, aioclient_mock):
    """cityId передається у запит вулиць (Дніпро), коли він заданий."""
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 548, "value": "вул. Вінницька"}],
    )
    streets = await async_fetch_streets(hass, 3, 301, "Вінницька", city_id=6)
    assert streets == [{"id": 548, "value": "вул. Вінницька"}]
    url = str(aioclient_mock.mock_calls[0][1])
    assert "cityId=6" in url


async def test_streets_without_city_id(hass: HomeAssistant, aioclient_mock):
    """Без cityId (Київ) параметр у запит не додається."""
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    await async_fetch_streets(hass, 25, 902, "Хрещатик")
    url = str(aioclient_mock.mock_calls[0][1])
    assert "cityId" not in url


async def test_houses_with_city_id(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 22530, "value": "1"}],
    )
    houses = await async_fetch_houses(hass, 3, 301, 548, "1", city_id=6)
    assert houses == [{"id": 22530, "value": "1"}]
    url = str(aioclient_mock.mock_calls[0][1])
    assert "cityId=6" in url


async def test_group_with_city_id(hass: HomeAssistant, aioclient_mock):
    """Живий ланцюжок Дніпра 06.12.2026: cityId=6 -> група 17.1."""
    aioclient_mock.get(
        re.compile(r"addresses/v2/group.*"),
        json={"group": 17, "subgroup": 1},
    )
    assert (
        await async_fetch_group_by_address(hass, 3, 301, 548, 22530, city_id=6)
        == "17.1"
    )
    url = str(aioclient_mock.mock_calls[0][1])
    assert "cityId=6" in url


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
