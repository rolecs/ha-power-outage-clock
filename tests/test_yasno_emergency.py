"""Живий тест: Київ в режимі EmergencyShutdowns (Yasno, 02.12.2026).

Yasno повертає today/tomorrow без слотів взагалі. Сенсор мусить
показати день невідомим (усі години possible), а не «світло весь
день», і передати dayStatus далі в картку.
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

YASNO_KYIV_URL = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/"
    "regions/25/dsos/902/planned-outages"
)


async def test_yasno_emergency_sensor(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    text = (Path(__file__).parent / "samples" / "yasno-kyiv-emergency.json").read_text(
        encoding="utf-8"
    )
    aioclient_mock.get(YASNO_KYIV_URL, text=text)

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_REGION: "kyiv",
            CONF_GROUP: "1.1",
            CONF_SCAN_INTERVAL: 15,
            CONF_USE_CUSTOM_SOURCE: False,
            CONF_CUSTOM_URL: "",
            CONF_CUSTOM_FORMAT: "gpv",
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.ha_power_outage_clock.JSModuleRegistration.async_register",
        new=AsyncMock(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("sensor.ha_power_outage_schedule")
    assert state is not None and state.state == "1.1 черга"
    data = state.attributes["data"]
    assert data["dayStatus"] == {
        "today": "EmergencyShutdowns",
        "tomorrow": "EmergencyShutdowns",
    }
    today = data["days"][0]
    assert today["type"] == "current"
    assert all(
        slot["status"] == "possible_disconnection" for slot in today["schedule"]
    ), today["schedule"]
    assert state.attributes["stats"][0] == {
        "date": "ср 02.12",
        "confirmed": 0,
        "possible": 24,
        "available": 0,
    }
