"""Сенсор розкладу відключень: один сенсор на запис.

sensor.power_outage_schedule — той самий контракт, що й у
sensor.voe_api з ланцюжка power_outages v3.4.21, тільки під новим
іменем: стан "<черга> черга", атрибути data (days: 24 годинні слоти),
stats, lastUpdate, queue, source, tomorrowKnown, testMode, slivers
(JSON-рядок), diff, appeared. Тому картка-годинник і автоматизації
EcoFlow, які читали voe_api, працюють без змін — міняється тільки
ім'я сутності. tomorrowKnown/testMode — рядки "true"/"false", як
і було: шаблони порівнюють їх рядком.
"""

from __future__ import annotations

import json
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_GROUP, CONF_REGION, DOMAIN, REGIONS
from .coordinator import PowerOutageClockCoordinator, get_config_value


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Створити сенсор з координатора запису."""
    coordinator: PowerOutageClockCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([PowerOutageClockSensor(coordinator, entry)])


class PowerOutageClockSensor(
    CoordinatorEntity[PowerOutageClockCoordinator], SensorEntity
):
    """Сенсор розкладу відключень."""

    _attr_has_entity_name = True
    _attr_name = "Power outage schedule"

    def __init__(
        self, coordinator: PowerOutageClockCoordinator, entry: ConfigEntry
    ) -> None:
        """Ініціалізувати сенсор."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"power_outage_clock_{entry.entry_id}"
        # Короткий стабільний entity_id. Без цього HA генерує його
        # з імені пристрою — sensor.power_outage_clock_vinnitska_oblast_3_2_...,
        # і картка за документованим sensor.power_outage_schedule його не бачить
        # (сидить на «Завантаження...», бо stateObj не існує). Діє тільки
        # для нових встановлень; уже створений сенсор треба перейменувати
        # вручну в налаштуваннях сутності.
        self._attr_suggested_object_id = "power_outage_schedule"
        region = str(get_config_value(entry, CONF_REGION, "vinnytsia"))
        group = str(get_config_value(entry, CONF_GROUP, "3.2"))
        label = REGIONS.get(region, {}).get("name", region)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"Power Outage Clock {label} {group}",
            manufacturer="Power Outage Clock",
            model="GPV / Yasno schedule",
        )

    @property
    def native_value(self) -> str:
        """Стан: '<черга> черга', як у sensor.voe_api."""
        data = self.coordinator.data
        if data is None:
            return "—"
        return f"{data['group']} черга"

    @property
    def available(self) -> bool:
        """Доступний, поки є хоч одні отримані дані.

        На відміну від типового координатора, недоступність джерела
        НЕ гасить сенсор: показується останній добрий розклад.
        """
        return self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Атрибути сенсора — контракт v3.4.21."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {
            "data": {
                "queue": f"{data['group']} черга",
                "currentStatus": None,
                "reason": None,
                "startTime": None,
                "estimatedRestoration": None,
                "days": data["days"],
            },
            "lastUpdate": data["last_update"],
            "queue": data["group"],
            "region": data["region"],
            "source": data["source"],
            "tomorrowKnown": "true" if data["tomorrow_known"] else "false",
            "testMode": "false",
            "slivers": json.dumps(data["slivers"], ensure_ascii=False),
            "stats": data["stats"],
            "diff": data["diff"],
            "appeared": data["appeared"],
        }
