"""Config flow: налаштування через інтерфейс.

Кроки: область (зі списку 19 — пакет сам підставляє публічний URL
джерела), черга/група, інтервал опитування, опційно — своє джерело
(URL + формат gpv/yasno). Перевірка налаштування одразу ходить
в джерело: невідома група або недоступне джерело — помилка у формі,
а не мовчазний порожній сенсор. Reconfigure міняє область/групу/
джерело без перевстановлення, Options — ті самі поля.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)
from homeassistant.helpers.update_coordinator import UpdateFailed

from .const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_USE_CUSTOM_SOURCE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FORMAT_GPV,
    FORMATS,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    REGIONS,
    region_source,
)
from .coordinator import async_fetch_schedule, get_config_value

_LOGGER = logging.getLogger(__name__)


async def _async_check_source(
    hass,
    region: str,
    group: str,
    use_custom: bool,
    custom_url: str,
    custom_format: str,
) -> str | None:
    """Перевірити джерело живим запитом. None — все гаразд, інакше ключ помилки."""
    if use_custom:
        if not custom_url.startswith(("http://", "https://")):
            return "invalid_url"
        url, fmt = custom_url, custom_format
    else:
        try:
            url, fmt = region_source(region)
        except KeyError:
            return "unknown_group"
    try:
        await async_fetch_schedule(hass, url, fmt, group)
    except UpdateFailed as err:
        _LOGGER.warning("Перевірка джерела %s не вдалася: %s", url, err)
        message = str(err)
        if "not listed" in message:
            return "unknown_group"
        if "not a GPV document" in message or "unexpected Yasno" in message:
            return "invalid_format"
        return "cannot_connect"
    return None


def _region_options() -> list[SelectOptionDict]:
    """Опції області: українська назва -> ключ."""
    return [
        SelectOptionDict(label=info["name"], value=slug)
        for slug, info in REGIONS.items()
    ]


def _format_options() -> list[SelectOptionDict]:
    """Опції формату свого джерела."""
    return [
        SelectOptionDict(label="GPV-JSON (GitHub-дзеркала)", value="gpv"),
        SelectOptionDict(label="Yasno API", value="yasno"),
    ]


def _user_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку налаштування."""
    return vol.Schema(
        {
            vol.Required(
                CONF_REGION, default=defaults.get(CONF_REGION, "vinnytsia")
            ): SelectSelector(
                SelectSelectorConfig(options=_region_options())
            ),
            vol.Required(
                CONF_GROUP, default=defaults.get(CONF_GROUP, "3.2")
            ): str,
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="min",
                )
            ),
            vol.Required(
                CONF_USE_CUSTOM_SOURCE,
                default=defaults.get(CONF_USE_CUSTOM_SOURCE, False),
            ): bool,
        }
    )


def _custom_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку свого джерела."""
    return vol.Schema(
        {
            vol.Required(
                CONF_CUSTOM_URL, default=defaults.get(CONF_CUSTOM_URL, "")
            ): str,
            vol.Required(
                CONF_CUSTOM_FORMAT,
                default=defaults.get(CONF_CUSTOM_FORMAT, FORMAT_GPV),
            ): SelectSelector(SelectSelectorConfig(options=_format_options())),
        }
    )


class PowerOutageClockOptionsFlow(OptionsFlow):
    """Налаштування запису (після встановлення)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Показати форму налаштувань або зберегти її."""
        # У HA 2026.11 у OptionsFlow нема атрибута _config_entry
        # (він був тільки у застарілого OptionsFlowWithConfigEntry) —
        # запис доступний тільки через властивість config_entry.
        # Звернення до self._config_entry давало AttributeError і
        # 500 при відкритті «Налаштувати».
        entry = self.config_entry
        defaults = {
            key: get_config_value(entry, key, default)
            for key, default in (
                (CONF_REGION, "vinnytsia"),
                (CONF_GROUP, "3.2"),
                (CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                (CONF_USE_CUSTOM_SOURCE, False),
                (CONF_CUSTOM_URL, ""),
                (CONF_CUSTOM_FORMAT, FORMAT_GPV),
            )
        }
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await _async_check_source(
                self.hass,
                user_input[CONF_REGION],
                user_input[CONF_GROUP],
                user_input[CONF_USE_CUSTOM_SOURCE],
                user_input.get(CONF_CUSTOM_URL, ""),
                user_input.get(CONF_CUSTOM_FORMAT, FORMAT_GPV),
            )
            if error is None:
                return self.async_create_entry(title="", data=user_input)
            errors["base"] = error
            defaults = {**defaults, **user_input}
        return self.async_show_form(
            step_id="init",
            data_schema=_user_schema(defaults),
            errors=errors,
        )


class PowerOutageClockConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config flow інтеграції."""

    VERSION = 1

    def __init__(self) -> None:
        """Ініціалізувати flow."""
        self._data: dict[str, Any] = {}
        self._is_reconfigure = False

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> PowerOutageClockOptionsFlow:
        """Повернути options flow."""
        return PowerOutageClockOptionsFlow()

    def _defaults(self) -> dict[str, Any]:
        """Поточні значення для форм (порожньо — для нового запису)."""
        return dict(self._data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Переналаштувати існуючий запис без перевстановлення."""
        self._is_reconfigure = True
        entry = self._get_reconfigure_entry()
        if not self._data:
            self._data = {
                key: get_config_value(entry, key, default)
                for key, default in (
                    (CONF_REGION, "vinnytsia"),
                    (CONF_GROUP, "3.2"),
                    (CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    (CONF_USE_CUSTOM_SOURCE, False),
                    (CONF_CUSTOM_URL, ""),
                    (CONF_CUSTOM_FORMAT, FORMAT_GPV),
                )
            }
        return await self.async_step_user(user_input)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Перший крок: область, група, інтервал, своє джерело чи ні."""
        if user_input is not None:
            self._data.update(user_input)
            if user_input.get(CONF_USE_CUSTOM_SOURCE):
                return await self.async_step_custom()
            return await self._async_finish("user")
        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(self._defaults()),
        )

    async def async_step_custom(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок свого джерела: URL і формат."""
        if user_input is not None:
            self._data.update(user_input)
            return await self._async_finish("custom")
        return self.async_show_form(
            step_id="custom",
            data_schema=_custom_schema(self._defaults()),
        )

    async def _async_finish(self, failed_step: str) -> ConfigFlowResult:
        """Перевірити джерело і створити (або оновити) запис."""
        data = {
            CONF_REGION: self._data[CONF_REGION],
            CONF_GROUP: self._data[CONF_GROUP],
            CONF_SCAN_INTERVAL: self._data[CONF_SCAN_INTERVAL],
            CONF_USE_CUSTOM_SOURCE: self._data[CONF_USE_CUSTOM_SOURCE],
            CONF_CUSTOM_URL: self._data.get(CONF_CUSTOM_URL, ""),
            CONF_CUSTOM_FORMAT: self._data.get(CONF_CUSTOM_FORMAT, FORMAT_GPV),
        }
        error = await _async_check_source(
            self.hass,
            data[CONF_REGION],
            data[CONF_GROUP],
            data[CONF_USE_CUSTOM_SOURCE],
            data[CONF_CUSTOM_URL],
            data[CONF_CUSTOM_FORMAT],
        )
        if error is not None:
            return self.async_show_form(
                step_id=failed_step,
                data_schema=(
                    _custom_schema(self._defaults())
                    if failed_step == "custom"
                    else _user_schema(self._defaults())
                ),
                errors={"base": error},
            )
        title = f"{REGIONS[data[CONF_REGION]]['name']} {data[CONF_GROUP]}"
        if data[CONF_USE_CUSTOM_SOURCE]:
            title += f" ({FORMATS[data[CONF_CUSTOM_FORMAT]]})"
        if self._is_reconfigure:
            entry = self._get_reconfigure_entry()
            return self.async_update_reload_and_abort(entry, data_updates=data)
        await self.async_set_unique_id(
            f"{data[CONF_REGION]}:{data[CONF_GROUP]}"
            f":{data[CONF_CUSTOM_URL] if data[CONF_USE_CUSTOM_SOURCE] else 'builtin'}"
        )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=title, data=data)
