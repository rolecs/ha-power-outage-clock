"""Живий тест: потік налаштувань (шестерня запису) на HA 2026.11.

Відтворює помилку 500 при відкритті «Налаштувати»: OptionsFlow
у HA 2026.11 не має атрибута _config_entry — запис доступний
тільки через властивість config_entry.
"""

from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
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


def _entry_data(group: str = "3.2"):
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
        "custom_components.power_outage_clock.JSModuleRegistration.async_register",
        new=AsyncMock(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_options_flow_opens_and_saves(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    # Відкрити «Налаштувати» (шестерня запису).
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    # Змінити чергу 3.2 -> 1.1 і зберегти.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_REGION: "vinnytsia",
            CONF_GROUP: "1.1",
            CONF_SCAN_INTERVAL: 15,
            CONF_USE_CUSTOM_SOURCE: False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    state = hass.states.get("sensor.power_outage_schedule")
    assert state is not None and state.state == "1.1 черга"
