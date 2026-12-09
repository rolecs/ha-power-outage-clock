"""Живий тест: потік налаштувань (шестерня запису) на HA 2026.11.

Options flow — меню «Розклад» / «Сповіщення»:
- гілка розкладу: область -> випадаючий список груп -> сповіщення;
- гілка сповіщень: одразу крок сповіщень, налаштування розкладу
  зберігаються.
Відтворює помилку 500 при відкритті «Налаштувати»: OptionsFlow
у HA 2026.11 не має атрибута _config_entry — запис доступний
тільки через властивість config_entry.
"""

import pytest
import voluptuous as vol
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_power_outage_clock.config_flow import (
    _notify_schema,
)
from custom_components.ha_power_outage_clock.const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_LANGUAGE,
    CONF_NOTIFY_MOBILE_APP,
    CONF_NOTIFY_TELEGRAM,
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
        "custom_components.ha_power_outage_clock.JSModuleRegistration.async_register",
        new=AsyncMock(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _open_menu(hass: HomeAssistant, entry: MockConfigEntry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return result


async def _choose(
    hass: HomeAssistant, flow_id: str, step_id: str
):
    result = await hass.config_entries.options.async_configure(
        flow_id, {"next_step_id": step_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == step_id
    return result


async def test_options_flow_schedule_branch_saves(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    result = await _open_menu(hass, entry)
    result = await _choose(hass, result["flow_id"], "schedule")
    # Змінити чергу 3.2 -> 1.1 (список груп — з джерела).
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_REGION: "vinnytsia",
            CONF_USE_CUSTOM_SOURCE: False,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "group"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_GROUP: "1.1", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_ENABLED: False,
            CONF_NOTIFY_TELEGRAM: "",
            CONF_NOTIFY_MOBILE_APP: "",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    state = hass.states.get("sensor.ha_power_outage_schedule")
    assert state is not None and state.state == "1.1 черга"


async def test_options_flow_notify_branch_preserves_schedule(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    # Служба notify.telegram має існувати, інакше випадаючий список
    # у кроці сповіщень її не запропонує.
    hass.services.async_register("notify", "telegram", lambda call: None)

    result = await _open_menu(hass, entry)
    result = await _choose(hass, result["flow_id"], "notify")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_ENABLED: True,
            CONF_NOTIFY_TELEGRAM: "notify.telegram",
            CONF_NOTIFY_MOBILE_APP: "",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_NOTIFY_ENABLED] is True
    assert entry.options[CONF_NOTIFY_TELEGRAM] == "notify.telegram"
    # Налаштування розкладу не затерлися.
    assert entry.options[CONF_REGION] == "vinnytsia"
    assert entry.options[CONF_GROUP] == "3.2"
    state = hass.states.get("sensor.ha_power_outage_schedule")
    assert state is not None and state.state == "3.2 черга"


async def test_notify_service_fields_are_optional(
    hass: HomeAssistant, enable_custom_integrations
):
    """Служби — Optional, а не Required.

    Значення «Не надсилати» — порожній рядок, а фронтенд HA
    (ha-form.ts) вважає порожній рядок в обов'язковому полі
    незаповненим і не дає надіслати форму: «Не всі обов'язкові
    поля заповнені». Бекенд при цьому порожній рядок приймав —
    помилка тільки у фронтенді, тому тест перевіряє саме схему.
    """
    schema = _notify_schema(hass, {})
    keys = {key.schema: key for key in schema.schema}
    assert isinstance(keys[CONF_NOTIFY_TELEGRAM], vol.Optional)
    assert isinstance(keys[CONF_NOTIFY_MOBILE_APP], vol.Optional)
    assert isinstance(keys[CONF_NOTIFY_ENABLED], vol.Required)
    assert isinstance(keys[CONF_NOTIFY_LANGUAGE], vol.Required)


async def test_notify_step_telegram_hint(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Крок сповіщень: без notify.telegram — підказка, де його взяти."""
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    result = await _open_menu(hass, entry)
    result = await _choose(hass, result["flow_id"], "notify")
    hint = result["description_placeholders"]["telegram_hint"]
    assert "Telegram" in hint and "notify.telegram" in hint

    # Служба з'явилася — підказки нема.
    hass.services.async_register("notify", "telegram", lambda call: None)
    result = await _open_menu(hass, entry)
    result = await _choose(hass, result["flow_id"], "notify")
    assert result["description_placeholders"]["telegram_hint"] == ""
