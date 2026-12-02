"""Інтеграція Power Outage Clock — годинник відключень світла.

Один сенсор sensor.power_outage_schedule з розкладом на сьогодні
і завтра (той самий контракт data/stats/lastUpdate, що й у ланцюжка
power_outages v3.4.21) і вбудована картка-годинник, яку інтеграція
сама реєструє в Lovelace — користувачу не треба додавати ресурс
вручну. Без сервера, без e-svitlo, без календарів.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, Event, HomeAssistant
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED

from .const import DOMAIN
from .coordinator import PowerOutageClockCoordinator
from .frontend import JSModuleRegistration

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[str] = ["sensor"]

_FRONTEND_FLAG = f"{DOMAIN}_frontend_registered"


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Зареєструвати вбудовану картку (один раз на запуск ХА)."""
    if hass.data.get(_FRONTEND_FLAG):
        return
    hass.data[_FRONTEND_FLAG] = True
    await JSModuleRegistration(hass).async_register()


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Налаштувати інтеграцію: зареєструвати картку.

    Реєстрація — тут, а не в async_setup_entry, щоб вона відбувалась
    один раз на інтеграцію, а не на кожен запис, і щоб картка була
    доступна одразу після встановлення, ще до першого налаштування.
    """
    if hass.state == CoreState.running:
        await _async_register_frontend(hass)
    else:

        async def _setup_frontend(_event: Event) -> None:
            await _async_register_frontend(hass)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _setup_frontend)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Налаштувати запис: координатор + сенсор."""
    coordinator = PowerOutageClockCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_options))
    return True


async def _async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Перезавантажити запис після зміни налаштувань."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Вивантажити запис; якщо записів більше нема — прибрати картку."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data.get(DOMAIN):
            hass.data.pop(_FRONTEND_FLAG, None)
            await JSModuleRegistration(hass).async_unregister()
    return unload_ok
