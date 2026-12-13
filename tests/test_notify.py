"""Вбудовані сповіщення: координатор шле diff/appeared один раз.

Той самий текст, що в блюпринті notify.yaml; той самий diff
повторно не надсилається; на першому оновленні (нема попереднього
розкладу) нічого не йде.
"""

import json
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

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
from custom_components.ha_power_outage_clock.coordinator import (
    HaPowerOutageClockCoordinator,
    async_send_notification,
    format_notify_message,
    notify_call_data,
)
from custom_components.ha_power_outage_clock.parsers import parse_gpv


def test_notify_call_data():
    """Шлях вкладки — тільки застосунку і тільки непорожній."""
    assert notify_call_data(
        "notify.mobile_app_phone", "текст", "/lovelace/0"
    ) == {
        "message": "текст",
        "data": {"url": "/lovelace/0", "clickAction": "/lovelace/0"},
    }
    assert notify_call_data("notify.mobile_app_phone", "текст", "") == {
        "message": "текст"
    }
    assert notify_call_data("notify.telegram", "текст", "/lovelace/0") == {
        "message": "текст"
    }


async def test_async_send_notification(hass: HomeAssistant):
    """Служба викликається напряму; сутність notify.* (Telegram
    у HA 2026.11) — через notify.send_message з entity_id."""
    calls: list[tuple[str, dict]] = []

    async def _fake(call):
        calls.append((call.service, dict(call.data)))

    hass.services.async_register("notify", "mobile_app_phone", _fake)
    hass.services.async_register("notify", "send_message", _fake)

    await async_send_notification(
        hass, "notify.mobile_app_phone", "текст", "/lovelace/0"
    )
    await async_send_notification(hass, "notify.rolbot", "текст")
    await hass.async_block_till_done()

    assert calls[0] == (
        "mobile_app_phone",
        {
            "message": "текст",
            "data": {"url": "/lovelace/0", "clickAction": "/lovelace/0"},
        },
    )
    assert calls[1] == (
        "send_message",
        {"entity_id": "notify.rolbot", "message": "текст"},
    )


def test_format_notify_message():
    diff = [
        {
            "label": "ср 02.12",
            "changes": [
                {
                    "period": "12:00–13:30",
                    "old": "available",
                    "new": "confirmed_disconnection",
                }
            ],
        }
    ]
    appeared = [
        {
            "label": "чт 03.12",
            "intervals": [
                {"period": "06:00–08:00", "status": "confirmed_disconnection"}
            ],
        }
    ]
    assert format_notify_message(diff, appeared) == (
        "Зміни розкладу (ср 02.12): 12:00–13:30: є світло → "
        "відключення\n"
        "З\u02bcявився графік на завтра (чт 03.12): "
        "відключення 06:00–08:00"
    )
    assert format_notify_message([], []) == ""
    assert format_notify_message(diff, []) == (
        "Зміни розкладу (ср 02.12): 12:00–13:30: є світло → "
        "відключення"
    )
    assert format_notify_message(diff, appeared, "en") == (
        "Schedule changes (ср 02.12): 12:00–13:30: power on → "
        "outage\n"
        "Tomorrow's schedule is out (чт 03.12): "
        "outages 06:00–08:00"
    )
    # Статуси — словами, а не кодами: третій статус теж.
    diff_possible = [
        {
            "label": "ср 02.12",
            "changes": [
                {
                    "period": "14:00–15:00",
                    "old": "possible_disconnection",
                    "new": "available",
                }
            ],
        }
    ]
    assert format_notify_message(diff_possible, []) == (
        "Зміни розкладу (ср 02.12): 14:00–15:00: "
        "можливе відключення → є світло"
    )
    assert format_notify_message(diff_possible, [], "en") == (
        "Schedule changes (ср 02.12): 14:00–15:00: "
        "possible outage → power on"
    )
    assert format_notify_message(diff, appeared, "de") == format_notify_message(
        diff, appeared
    )


def test_notify_language(hass: HomeAssistant):
    """Мова сповіщень: ручна або за мовою інтерфейсу HA."""
    from custom_components.ha_power_outage_clock.const import (
        CONF_NOTIFY_LANGUAGE,
    )
    from custom_components.ha_power_outage_clock.coordinator import (
        notify_language,
    )

    entry_en = MockConfigEntry(
        domain=DOMAIN, data={CONF_NOTIFY_LANGUAGE: "en"}
    )
    assert notify_language(hass, entry_en) == "en"
    entry_uk = MockConfigEntry(
        domain=DOMAIN, data={CONF_NOTIFY_LANGUAGE: "uk"}
    )
    assert notify_language(hass, entry_uk) == "uk"
    entry_auto = MockConfigEntry(
        domain=DOMAIN, data={CONF_NOTIFY_LANGUAGE: "auto"}
    )
    hass.config.language = "uk"
    assert notify_language(hass, entry_auto) == "uk"
    hass.config.language = "en"
    assert notify_language(hass, entry_auto) == "en"
    hass.config.language = "de"
    assert notify_language(hass, entry_auto) == "en"
    entry_none = MockConfigEntry(domain=DOMAIN, data={})
    hass.config.language = "en"
    assert notify_language(hass, entry_none) == "en"


def _parsed_variants():
    doc = json.loads(
        (Path(__file__).parent / "samples" / "gpv-vinnytsia.json").read_text(
            encoding="utf-8"
        )
    )
    out = []
    for group in ("3.2", "1.1"):
        parsed = parse_gpv(doc, group)
        # Дата зразка фіксована — прибрати свіжість, щоб тест не
        # залежав від поточної дати.
        parsed["last_update_dt"] = None
        out.append(parsed)
    return out


def _entry_data(notify: bool):
    return {
        CONF_REGION: "vinnytsia",
        CONF_GROUP: "3.2",
        CONF_SCAN_INTERVAL: 15,
        CONF_USE_CUSTOM_SOURCE: False,
        CONF_CUSTOM_URL: "",
        CONF_CUSTOM_FORMAT: "gpv",
        CONF_NOTIFY_ENABLED: notify,
        CONF_NOTIFY_LANGUAGE: "uk",
        CONF_NOTIFY_TELEGRAM: "notify.telegram",
        CONF_NOTIFY_MOBILE_APP: "",
    }


async def test_maybe_notify_dedup(
    hass: HomeAssistant, enable_custom_integrations
):
    """Той самий diff двічі поспіль — одне сповіщення.

    Порівняння — з останніми відправленими значеннями: інший diff
    надсилається, повтор останнього — ні.
    """
    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data(notify=True))
    entry.add_to_hass(hass)
    coordinator = HaPowerOutageClockCoordinator(hass, entry)
    messages: list[str] = []

    async def _record(call):
        messages.append(call.data["message"])

    hass.services.async_register("notify", "telegram", _record)

    diff_a = [
        {
            "label": "ср 02.12",
            "changes": [
                {
                    "period": "06:00–07:00",
                    "old": "available",
                    "new": "confirmed_disconnection",
                }
            ],
        }
    ]
    diff_b = [
        {
            "label": "ср 02.12",
            "changes": [
                {
                    "period": "07:00–08:00",
                    "old": "available",
                    "new": "confirmed_disconnection",
                }
            ],
        }
    ]
    await coordinator._async_maybe_notify(diff_a, [])
    await coordinator._async_maybe_notify(diff_a, [])
    await coordinator._async_maybe_notify(diff_b, [])
    await coordinator._async_maybe_notify(diff_b, [])
    await hass.async_block_till_done()

    assert len(messages) == 2
    assert "06:00–07:00" in messages[0]
    assert "07:00–08:00" in messages[1]


async def test_coordinator_notifies_on_change_only(
    hass: HomeAssistant, enable_custom_integrations
):
    """Живий ланцюжок: зміна розкладу — сповіщення, той самий
    розклад наступного опитування — тиша."""
    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data(notify=True))
    entry.add_to_hass(hass)
    coordinator = HaPowerOutageClockCoordinator(hass, entry)
    parsed_32, parsed_11 = _parsed_variants()
    messages: list[str] = []

    async def _record(call):
        messages.append(call.data["message"])

    hass.services.async_register("notify", "telegram", _record)

    with patch(
        "custom_components.ha_power_outage_clock.coordinator.async_fetch_schedule",
        side_effect=[parsed_32, parsed_11, parsed_11],
    ):
        await coordinator._async_update_data()  # перше: diff порожній
        await coordinator._async_update_data()  # 3.2 -> 1.1: сповіщення
        await coordinator._async_update_data()  # 1.1 -> 1.1: тиша
    await hass.async_block_till_done()

    assert len(messages) == 1
    assert "Зміни розкладу" in messages[0]


async def test_coordinator_notifies_in_english(
    hass: HomeAssistant, enable_custom_integrations
):
    """Ручна мова «en» — текст сповіщення англійською."""
    data = _entry_data(notify=True)
    data[CONF_NOTIFY_LANGUAGE] = "en"
    entry = MockConfigEntry(domain=DOMAIN, data=data)
    entry.add_to_hass(hass)
    coordinator = HaPowerOutageClockCoordinator(hass, entry)
    parsed_32, parsed_11 = _parsed_variants()
    messages: list[str] = []

    async def _record(call):
        messages.append(call.data["message"])

    hass.services.async_register("notify", "telegram", _record)

    with patch(
        "custom_components.ha_power_outage_clock.coordinator.async_fetch_schedule",
        side_effect=[parsed_32, parsed_11],
    ):
        await coordinator._async_update_data()
        await coordinator._async_update_data()
    await hass.async_block_till_done()

    assert len(messages) == 1
    assert "Schedule changes" in messages[0]
    assert "Зміни розкладу" not in messages[0]


async def test_coordinator_no_notify_when_disabled(
    hass: HomeAssistant, enable_custom_integrations
):
    entry = MockConfigEntry(domain=DOMAIN, data=_entry_data(notify=False))
    entry.add_to_hass(hass)
    coordinator = HaPowerOutageClockCoordinator(hass, entry)
    parsed_32, parsed_11 = _parsed_variants()
    messages: list[str] = []

    async def _record(call):
        messages.append(call.data["message"])

    hass.services.async_register("notify", "telegram", _record)

    with patch(
        "custom_components.ha_power_outage_clock.coordinator.async_fetch_schedule",
        side_effect=[parsed_32, parsed_11],
    ):
        await coordinator._async_update_data()
        await coordinator._async_update_data()
    await hass.async_block_till_done()

    assert messages == []
