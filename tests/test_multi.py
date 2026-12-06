"""Живий тест: два записи з різними чергами — два сенсори.

Перший запис отримує sensor.ha_power_outage_schedule, другий —
sensor.ha_power_outage_schedule_2 (HA додає _2 при конфлікті).
Авто-перейменування другого сенсора не чіпає: його ID не підпадає
під шаблон старого довгого імені.

Запуск: pytest tests/test_multi.py (потрібні homeassistant і
pytest-homeassistant-custom-component тієї ж версії, що й у ХА).
"""

import pytest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_power_outage_clock.const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_USE_CUSTOM_SOURCE,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def _freeze_sample_date(freezer):
    """Зразки даних за 02.12.2026: координатор відкидає дані старші
    за 2 дні (STALE_AFTER), тому час заморожено на дату зразків."""
    freezer.move_to("2026-12-02 15:00:00")
    yield

VINNYTSIA_URL = (
    "https://raw.githubusercontent.com/vn-progr/gpv-voe-vinnytsia/"
    "main/data/Vinnytsiaoblenerho.json"
)


def _entry_data(group: str):
    return {
        CONF_REGION: "vinnytsia",
        CONF_GROUP: group,
        CONF_SCAN_INTERVAL: 15,
        CONF_USE_CUSTOM_SOURCE: False,
        CONF_CUSTOM_URL: "",
        CONF_CUSTOM_FORMAT: "gpv",
    }


async def _setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with patch(
        "custom_components.ha_power_outage_clock.JSModuleRegistration.async_register",
        new=AsyncMock(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_two_entries_two_sensors(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    entry1 = MockConfigEntry(domain=DOMAIN, data=_entry_data("3.2"))
    entry1.add_to_hass(hass)
    await _setup_entry(hass, entry1)

    entry2 = MockConfigEntry(domain=DOMAIN, data=_entry_data("1.1"))
    entry2.add_to_hass(hass)
    await _setup_entry(hass, entry2)

    s1 = hass.states.get("sensor.ha_power_outage_schedule")
    assert s1 is not None and s1.state == "3.2 черга"
    s2 = hass.states.get("sensor.ha_power_outage_schedule_2")
    assert s2 is not None and s2.state == "1.1 черга"
    assert s1.attributes["data"]["days"][0]["type"] == "current"
    assert s2.attributes["data"]["days"][0]["type"] == "current"
