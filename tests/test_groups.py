"""async_fetch_groups: список груп з документа джерела.

Список береться з живої відповіді джерела, а не вгадується:
GPV — ключі "GPV<черга>" з fact.data, Yasno — ключі верхнього рівня.
"""

import json
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.ha_power_outage_clock.coordinator import (
    async_fetch_groups,
    groups_from_doc,
)

VINNYTSIA_URL = (
    "https://raw.githubusercontent.com/vn-progr/gpv-voe-vinnytsia/"
    "main/data/Vinnytsiaoblenerho.json"
)
DNIPRO_YASNO_URL = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/"
    "regions/3/dsos/301/planned-outages"
)


def _sample(name: str) -> str:
    return (Path(__file__).parent / "samples" / name).read_text(encoding="utf-8")


def test_groups_from_gpv_doc():
    doc = json.loads(_sample("gpv-vinnytsia.json"))
    assert groups_from_doc(doc, "gpv") == ["1.1", "2.1", "3.2"]


def test_groups_from_yasno_doc():
    doc = json.loads(_sample("yasno-dnipro.json"))
    assert groups_from_doc(doc, "yasno") == ["1.1", "3.1"]


def test_groups_from_gpv_doc_invalid():
    with pytest.raises(ValueError, match="not a GPV document"):
        groups_from_doc({}, "gpv")


def test_groups_from_yasno_doc_invalid():
    with pytest.raises(ValueError, match="unexpected Yasno"):
        groups_from_doc([], "yasno")


async def test_fetch_groups_gpv(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))
    assert await async_fetch_groups(hass, VINNYTSIA_URL, "gpv") == [
        "1.1",
        "2.1",
        "3.2",
    ]


async def test_fetch_groups_yasno(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DNIPRO_YASNO_URL, text=_sample("yasno-dnipro.json"))
    assert await async_fetch_groups(hass, DNIPRO_YASNO_URL, "yasno") == [
        "1.1",
        "3.1",
    ]


async def test_fetch_groups_empty(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(VINNYTSIA_URL, text='{"fact": {"data": {}}}')
    with pytest.raises(UpdateFailed, match="жодної групи"):
        await async_fetch_groups(hass, VINNYTSIA_URL, "gpv")


async def test_fetch_groups_unreachable(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(VINNYTSIA_URL, status=500)
    with pytest.raises(UpdateFailed):
        await async_fetch_groups(hass, VINNYTSIA_URL, "gpv")
