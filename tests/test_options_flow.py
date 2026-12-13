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
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_power_outage_clock.config_flow import (
    _notify_service_schema,
)
from custom_components.ha_power_outage_clock.const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_NOTIFY_CHANNEL,
    CONF_NOTIFY_CLICK_PATH,
    CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_LANGUAGE,
    CONF_NOTIFY_MOBILE_APP,
    CONF_NOTIFY_SEND_TEST,
    CONF_NOTIFY_SERVICE,
    CONF_NOTIFY_TELEGRAM,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_USE_CUSTOM_SOURCE,
    DOMAIN,
    NOTIFY_CHANNEL_MOBILE_APP,
    NOTIFY_CHANNEL_NONE,
    NOTIFY_CHANNEL_TELEGRAM,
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
        {CONF_NOTIFY_CHANNEL: NOTIFY_CHANNEL_NONE},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_NOTIFY_ENABLED] is False
    assert entry.options[CONF_NOTIFY_CHANNEL] == NOTIFY_CHANNEL_NONE
    assert entry.options[CONF_NOTIFY_TELEGRAM] == ""
    assert entry.options[CONF_NOTIFY_MOBILE_APP] == ""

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
        {CONF_NOTIFY_CHANNEL: NOTIFY_CHANNEL_TELEGRAM},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify_service"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_SERVICE: "notify.telegram",
            CONF_NOTIFY_SEND_TEST: False,
            CONF_NOTIFY_LANGUAGE: "uk",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_NOTIFY_ENABLED] is True
    assert entry.options[CONF_NOTIFY_CHANNEL] == NOTIFY_CHANNEL_TELEGRAM
    assert entry.options[CONF_NOTIFY_TELEGRAM] == "notify.telegram"
    assert entry.options[CONF_NOTIFY_MOBILE_APP] == ""
    # Налаштування розкладу не затерлися.
    assert entry.options[CONF_REGION] == "vinnytsia"
    assert entry.options[CONF_GROUP] == "3.2"
    state = hass.states.get("sensor.ha_power_outage_schedule")
    assert state is not None and state.state == "3.2 черга"


async def test_notify_service_schema_field_order(
    hass: HomeAssistant, enable_custom_integrations
):
    """Крок служби: служба, шлях вкладки, тест, мова — мова внизу.

    Служба — Required: порожнього варіанта «Не надсилати»
    тут нема (вимкнути — це канал «Без сповіщень»), усі
    значення непорожні, тому пастка з v0.3.10 не діє.
    Шлях вкладки — тільки для каналу застосунку і Optional:
    порожнє значення (головна сторінка) має відправлятися.
    """
    hass.services.async_register("notify", "mobile_app_test", lambda call: None)
    hass.services.async_register("notify", "telegram", lambda call: None)
    schema = _notify_service_schema(
        hass, NOTIFY_CHANNEL_MOBILE_APP, {"notify_language": "auto"}
    )
    keys = [key.schema for key in schema.schema]
    assert keys == [
        CONF_NOTIFY_SERVICE,
        CONF_NOTIFY_CLICK_PATH,
        CONF_NOTIFY_SEND_TEST,
        CONF_NOTIFY_LANGUAGE,
    ]
    markers = {key.schema: key for key in schema.schema}
    assert isinstance(markers[CONF_NOTIFY_SERVICE], vol.Required)
    assert isinstance(markers[CONF_NOTIFY_CLICK_PATH], vol.Optional)
    assert isinstance(markers[CONF_NOTIFY_LANGUAGE], vol.Required)

    schema = _notify_service_schema(
        hass, NOTIFY_CHANNEL_TELEGRAM, {"notify_language": "auto"}
    )
    keys = [key.schema for key in schema.schema]
    assert keys == [
        CONF_NOTIFY_SERVICE,
        CONF_NOTIFY_SEND_TEST,
        CONF_NOTIFY_LANGUAGE,
    ]


async def test_notify_channel_no_service_error(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Канал без жодної служби: крок каналу показується знову
    з помилкою, до кроку служби не переходимо.

    «Не надсилати» на кроці служби нема — вимкнути сповіщення
    можна тільки каналом «Без сповіщень», тому порожній список
    служб ловиться тут, а не на службі.
    """
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    # Telegram не налаштовано — жодної служби.
    result = await _open_menu(hass, entry)
    result = await _choose(hass, result["flow_id"], "notify")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NOTIFY_CHANNEL: NOTIFY_CHANNEL_TELEGRAM},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify"
    assert result["errors"] == {"base": "telegram_not_configured"}
    assert entry.options == {}

    # Застосунок не підключено — жодної служби mobile_app_*.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NOTIFY_CHANNEL: NOTIFY_CHANNEL_MOBILE_APP},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify"
    assert result["errors"] == {"base": "mobile_app_not_configured"}
    assert entry.options == {}

    # Служба з'явилася — до кроку служби проходимо.
    hass.services.async_register("notify", "telegram", lambda call: None)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NOTIFY_CHANNEL: NOTIFY_CHANNEL_TELEGRAM},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify_service"


async def _open_notify_service(
    hass: HomeAssistant, entry: MockConfigEntry, channel: str
):
    """Меню -> канал -> крок служби; повертає FORM-результат кроку служби."""
    result = await _open_menu(hass, entry)
    result = await _choose(hass, result["flow_id"], "notify")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_NOTIFY_CHANNEL: channel}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify_service"
    return result


async def test_notify_test_message_sent(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Тестове сповіщення: прапорець увімкнено — служба викликається
    з тестовим текстом, налаштування зберігаються."""
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    calls: list[dict] = []

    async def _fake_notify(call):
        calls.append(dict(call.data))

    hass.services.async_register(
        "notify", "mobile_app_test", _fake_notify
    )

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    result = await _open_notify_service(
        hass, entry, NOTIFY_CHANNEL_MOBILE_APP
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_SERVICE: "notify.mobile_app_test",
            CONF_NOTIFY_SEND_TEST: True,
            CONF_NOTIFY_LANGUAGE: "uk",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert len(calls) == 1
    assert calls[0]["message"] == (
        "Тестове сповіщення: годинник відключень працює."
    )
    assert "data" not in calls[0]
    assert entry.options[CONF_NOTIFY_ENABLED] is True
    assert entry.options[CONF_NOTIFY_MOBILE_APP] == "notify.mobile_app_test"
    assert entry.options[CONF_NOTIFY_CLICK_PATH] == ""


async def test_notify_click_path(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Шлях вкладки: зберігається з «/» на початку, тестове
    сповіщення несе url/clickAction — натискання відкриє
    вкладку з годинником замість головної сторінки."""
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    calls: list[dict] = []

    async def _fake_notify(call):
        calls.append(dict(call.data))

    hass.services.async_register(
        "notify", "mobile_app_test", _fake_notify
    )

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    result = await _open_notify_service(
        hass, entry, NOTIFY_CHANNEL_MOBILE_APP
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_SERVICE: "notify.mobile_app_test",
            CONF_NOTIFY_CLICK_PATH: "my-ecoflow-river-2-pro",
            CONF_NOTIFY_SEND_TEST: True,
            CONF_NOTIFY_LANGUAGE: "uk",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_NOTIFY_CLICK_PATH] == (
        "/my-ecoflow-river-2-pro"
    )
    assert len(calls) == 1
    assert calls[0]["data"] == {
        "url": "/my-ecoflow-river-2-pro",
        "clickAction": "/my-ecoflow-river-2-pro",
    }


async def test_notify_telegram_entity(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Telegram у HA 2026.11 — сутність notify.* на чат бота,
    служби notify.telegram нема. Канал має запропонувати
    сутність, тест іде через notify.send_message з entity_id."""
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    registry = er.async_get(hass)
    registry.async_get_or_create(
        "notify",
        "telegram_bot",
        "123456789",
        suggested_object_id="rolbot",
    )
    hass.states.async_set(
        "notify.rolbot", "unknown", {"friendly_name": "ROLBOT"}
    )

    calls: list[dict] = []

    async def _fake_send_message(call):
        calls.append(dict(call.data))

    hass.services.async_register(
        "notify", "send_message", _fake_send_message
    )

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    result = await _open_notify_service(
        hass, entry, NOTIFY_CHANNEL_TELEGRAM
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_SERVICE: "notify.rolbot",
            CONF_NOTIFY_SEND_TEST: True,
            CONF_NOTIFY_LANGUAGE: "uk",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_NOTIFY_TELEGRAM] == "notify.rolbot"
    assert len(calls) == 1
    assert calls[0]["entity_id"] == "notify.rolbot"
    assert calls[0]["message"] == (
        "Тестове сповіщення: годинник відключень працює."
    )


async def test_notify_test_failed_service(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Тест у службу, яка падає при виклику: форма показується
    знову з помилкою, нічого не зберігається.

    Неіснуючу службу сюди не підсунути — селектор у схемі
    відхиляє значення не зі списку ще до кроку, тому служба
    зареєстрована, але кидає помилку при виклику.
    """
    text = (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(encoding="utf-8")
    aioclient_mock.get(VINNYTSIA_URL, text=text)

    async def _failing_notify(call):
        raise HomeAssistantError("push failed")

    hass.services.async_register(
        "notify", "mobile_app_broken", _failing_notify
    )

    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data())
    entry.add_to_hass(hass)
    await _setup_entry(hass, entry)

    result = await _open_notify_service(
        hass, entry, NOTIFY_CHANNEL_MOBILE_APP
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NOTIFY_SERVICE: "notify.mobile_app_broken",
            CONF_NOTIFY_SEND_TEST: True,
            CONF_NOTIFY_LANGUAGE: "uk",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notify_service"
    assert result["errors"] == {"base": "test_failed"}
    assert entry.options == {}
