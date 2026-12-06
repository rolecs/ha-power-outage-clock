"""Сенсор розкладу відключень: один сенсор на запис.

sensor.ha_power_outage_schedule — стан "<черга> черга", атрибути data
(days: 24 годинні слоти), stats, lastUpdate, queue, source,
tomorrowKnown, testMode, slivers (JSON-рядок), diff, appeared.
tomorrowKnown/testMode — рядки "true"/"false": шаблони порівнюють
їх рядком.
"""

from __future__ import annotations

import json
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_ADDRESS_HOUSE,
    CONF_ADDRESS_STREET,
    CONF_GROUP,
    CONF_REGION,
    DOMAIN,
    REGIONS,
)
from .coordinator import HaPowerOutageClockCoordinator, get_config_value


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Створити сенсор з координатора запису."""
    coordinator: HaPowerOutageClockCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HaPowerOutageClockSensor(coordinator, entry)])


class HaPowerOutageClockSensor(
    CoordinatorEntity[HaPowerOutageClockCoordinator], SensorEntity
):
    """Сенсор розкладу відключень."""

    _attr_has_entity_name = True
    _attr_name = "Power outage schedule"

    def __init__(
        self, coordinator: HaPowerOutageClockCoordinator, entry: ConfigEntry
    ) -> None:
        """Ініціалізувати сенсор."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"ha_power_outage_clock_{entry.entry_id}"
        # Стабільний короткий entity_id. HA 2026.11 не читає
        # _attr_suggested_object_id: властивість suggested_object_id
        # рахується з імені сутності і стає object_id_base, а він
        # отримує префікс імені пристрою (звідси довге
        # sensor.ha_power_outage_clock_vinnitska_oblast_3_2_...). А от
        # entity_id, заданий самою сутністю, платформа бере як
        # підказку і не префіксує (entity_platform.py,
        # internal_integration_suggested_object_id).
        self.entity_id = "sensor.ha_power_outage_schedule"
        region = str(get_config_value(entry, CONF_REGION, "kyiv"))
        group = str(get_config_value(entry, CONF_GROUP, "1.1"))
        label = REGIONS.get(region, {}).get("name", region)
        street = str(get_config_value(entry, CONF_ADDRESS_STREET, "") or "")
        house = str(get_config_value(entry, CONF_ADDRESS_HOUSE, "") or "")
        device_name = f"Power Outage Clock {label} {group}"
        if street:
            device_name = f"Power Outage Clock {label}, {street} {house}".strip()
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=device_name,
            manufacturer="Power Outage Clock",
            model="GPV / Yasno schedule",
        )

    async def async_added_to_hass(self) -> None:
        """Перейменувати сенсор у коротке ім'я, якщо він створений раніше з довгим.

        Сутності, зареєстровані до цього виправлення, лишилися під
        згенерованим ім'ям sensor.ha_power_outage_clock_*_ha_power_outage_schedule:
        реєстр сам entity_id не міняє. Перейменовуємо тільки такі —
        власне перейменування користувача не чіпаємо.
        """
        await super().async_added_to_hass()
        if self.entity_id == "sensor.ha_power_outage_schedule":
            return
        if not (
            self.entity_id.startswith("sensor.ha_power_outage_clock_")
            and self.entity_id.endswith("_ha_power_outage_schedule")
        ):
            return
        registry = er.async_get(self.hass)
        try:
            registry.async_update_entity(
                self.entity_id, new_entity_id="sensor.ha_power_outage_schedule"
            )
        except ValueError:
            # Ім'я зайняте (наприклад, друга область) — лишаємо як є.
            pass

    @property
    def native_value(self) -> str:
        """Стан: '<черга> черга'."""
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
        """Атрибути сенсора."""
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
                # Статус дня від Yasno (у GPV нема — None). Картка
                # показує аварійний режим окремим текстом.
                "dayStatus": data.get("day_status"),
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
