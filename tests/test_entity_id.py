"""Живий тест entity_id сенсора на справжньому Home Assistant 2026.11.

Перевіряє виправлення v0.1.6:
1) нове встановлення реєструє сенсор як sensor.power_outage_schedule;
2) сенсор, зареєстрований раніше з довгим ім'ям
   sensor.power_outage_clock_vinnitska_oblast_3_2_power_outage_schedule,
   перейменовується автоматично при запуску.

Джерело підміняється локальним зразком (tests/samples/gpv-vinnytsia.json) —
без звернень в інтернет.

Запуск: pytest tests/test_entity_id.py (потрібні homeassistant і
pytest-homeassistant-custom-component тієї ж версії, що й у ХА).
"""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.power_outage_clock.const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_USE_CUSTOM_SOURCE,
    DOMAIN,
)

VINNYTSIA_URL = (
    "https://raw.githubusercontent.com/vn-progr/gpv-voe-vinnytsia/"
    "main/data/Vinnytsiaoblenerho.json"
)
SHORT_ID = "sensor.power_outage_schedule"
LONG_ID = "sensor.power_outage_clock_vinnitska_oblast_3_2_power_outage_schedule"


def _entry_data():
    return {
        CONF_REGION: "vinnytsia",
        CONF_GROUP: "3.2",
        CONF_SCAN_INTERVAL: 15,
        CONF_USE_CUSTOM_SOURCE: False,
        CONF_CUSTOM_URL: "",
        CONF_CUSTOM_FORMAT: "gpv",
    }


def _mock_source(aioclient_mock):
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)


async def _setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    # Реєстрація картки в Lovelace тут не тестується і в тестовому
    # оточенні не має http — відключаємо її.
    with patch(
        "custom_components.power_outage_clock.JSModuleRegistration.async_register",
        new=AsyncMock(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_fresh_install_gets_short_entity_id(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    _mock_source(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    state = hass.states.get(SHORT_ID)
    assert state is not None, "сенсор sensor.power_outage_schedule не створено"
    assert state.state == "3.2 черга"
    assert state.attributes["data"]["days"][0]["type"] == "current"
    assert hass.states.get(LONG_ID) is None


async def test_existing_long_id_is_renamed(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    _mock_source(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    # Імітація старої реєстрації: той самий unique_id, довгий entity_id.
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"power_outage_clock_{entry.entry_id}",
        suggested_object_id="power_outage_clock_vinnitska_oblast_3_2_power_outage_schedule",
        config_entry=entry,
        has_entity_name=True,
    )
    assert (
        registry.async_get_entity_id("sensor", DOMAIN, f"power_outage_clock_{entry.entry_id}")
        == LONG_ID
    )

    await _setup_entry(hass, entry)

    state = hass.states.get(SHORT_ID)
    assert state is not None, "сенсор не перейменовано у sensor.power_outage_schedule"
    assert state.state == "3.2 черга"
    assert hass.states.get(LONG_ID) is None
