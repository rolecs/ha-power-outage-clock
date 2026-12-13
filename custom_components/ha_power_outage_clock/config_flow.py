"""Config flow: налаштування через інтерфейс.

Багатосторінковий майстер:
- крок 1: область або місто (+ прапорець свого джерела);
- якщо своє джерело — крок URL+формат;
- якщо Київ або Дніпро (Yasno) — крок вибору режиму «За групою» / «За адресою»;
- режим «За групою»: живий запит джерела -> крок з випадаючим
  списком груп (список береться з самого джерела, а не вгадується)
  + інтервал опитування;
- режим «За адресою» (тільки Yasno): для областей і міст з населеними
  пунктами — спочатку пошук населеного пункту і вибір зі списку
  (прапорець hasCities з /regions), потім пошук вулиці -> вибір
  вулиці зі списку -> пошук будинку -> вибір будинку зі списку ->
  група визначається сама через API адрес і показується перед
  завершенням (+ інтервал). Якщо пошук повернув рівно один
  збіг або точну назву — крок вибору пропускається і майстер іде
  одразу далі. Точний збіг — після нормалізації (регістр, префікси
  типу «м. » / «вул. »); якщо точних збігів кілька — показується
  крок вибору, як раніше.
  ID населеного пункту (cityId) передається у всі запити адрес —
  без нього для Дніпра пошук дає дублікати з усієї
  області, а визначення групи — 404.
Група перевіряється живим запитом до джерела одразу на кроці
групи/підтвердження: невідома група або недоступне джерело —
помилка у формі, а не мовчазний порожній сенсор.
Reconfigure — той самий ланцюжок без перевстановлення.
Options flow: меню «Розклад» / «Сповіщення»; гілка розкладу —
той самий ланцюжок + крок сповіщень, гілка сповіщень — одразу
крок сповіщень. Сповіщення: спочатку канал (без сповіщень /
застосунок / Telegram), потім служба цього каналу, для
застосунку — шлях вкладки з годинником (натискання на
сповіщення відкриває її), тестове сповіщення і мова внизу.
Прапорець «Увімкнути сповіщення» прибрано — його замінює
вибір каналу.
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
from homeassistant.helpers import entity_registry as er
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
    CONF_ADDRESS_CITY,
    CONF_ADDRESS_HOUSE,
    CONF_ADDRESS_STREET,
    CONF_CITY_ID,
    CONF_CITY_QUERY,
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_HOUSE_ID,
    CONF_HOUSE_QUERY,
    CONF_MODE,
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
    CONF_STREET_ID,
    CONF_STREET_QUERY,
    CONF_USE_CUSTOM_SOURCE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FORMAT_GPV,
    MAX_CLOCKS,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    MODE_ADDRESS,
    MODE_GROUP,
    NOTIFY_CHANNEL_MOBILE_APP,
    NOTIFY_CHANNEL_NONE,
    NOTIFY_CHANNEL_TELEGRAM,
    REGIONS,
    is_yasno_region,
    region_source,
    resolve_source,
    yasno_ids,
)
from .coordinator import (
    async_fetch_groups,
    async_fetch_schedule,
    async_send_test_notification,
    get_config_value,
)
from .yasno_address import (
    YasnoAddressError,
    YasnoAddressNotFoundError,
    async_fetch_cities,
    async_fetch_group_by_address,
    async_fetch_houses,
    async_fetch_regions,
    async_fetch_streets,
)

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


# Префікси типу населеного пункту / вулиці, які Yasno додає до
# назви («м. Дніпро», «вул. Вінницька»). При порівнянні точного
# збігу вони зрізаються з обох боків — запиту і значення.
_ADDRESS_PREFIXES = (
    "м.",
    "с.",
    "смт",
    "с-ще",
    "селище",
    "місто",
    "вул.",
    "пров.",
    "просп.",
    "пл.",
    "б-р",
    "бул.",
    "пер.",
    "шосе",
    "наб.",
    "туп.",
)


def _normalize_address_value(value: str) -> str:
    """Нормалізувати назву для порівняння точного збігу."""
    text = value.strip().casefold()
    for prefix in _ADDRESS_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):].strip(" .")
            break
    return text.strip()


def _find_exact_match(items: list[dict], query: str) -> dict | None:
    """Знайти елемент, чия назва точно дорівнює запиту.

    Порівняння — після нормалізації (регістр, префікси типу
    «м. » / «вул. »). Повертає елемент, якщо точний збіг рівно
    один, інакше None (немає збігу або їх кілька — тоді показуємо
    крок вибору зі списку, як раніше).
    """
    wanted = _normalize_address_value(query)
    if not wanted:
        return None
    matches = [
        item for item in items if _normalize_address_value(str(item["value"])) == wanted
    ]
    return matches[0] if len(matches) == 1 else None


def _region_options() -> list[SelectOptionDict]:
    """Опції області або міста: українська назва -> ключ."""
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


def _mode_options() -> list[SelectOptionDict]:
    """Опції режиму вибору групи для Києва і Дніпра (Yasno)."""
    return [
        SelectOptionDict(label="За групою", value=MODE_GROUP),
        SelectOptionDict(label="За адресою будинку", value=MODE_ADDRESS),
    ]


def _region_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку області або міста."""
    return vol.Schema(
        {
            vol.Required(
                CONF_REGION, default=defaults.get(CONF_REGION, "kyiv")
            ): SelectSelector(
                SelectSelectorConfig(options=_region_options())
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


def _mode_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку вибору режиму (Yasno)."""
    return vol.Schema(
        {
            vol.Required(
                CONF_MODE, default=defaults.get(CONF_MODE, MODE_GROUP)
            ): SelectSelector(
                SelectSelectorConfig(options=_mode_options())
            ),
        }
    )


def _city_query_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку пошуку населеного пункту."""
    return vol.Schema(
        {
            vol.Required(
                CONF_CITY_QUERY,
                default=defaults.get(CONF_CITY_QUERY, ""),
            ): str,
        }
    )


def _city_schema(
    cities: list[dict], defaults: dict[str, Any]
) -> vol.Schema:
    """Схема кроку вибору населеного пункту зі знайдених."""
    options = [
        SelectOptionDict(label=c["value"], value=str(c["id"])) for c in cities
    ]
    default = defaults.get(CONF_CITY_ID)
    default = str(default) if default is not None else options[0]["value"]
    return vol.Schema(
        {
            vol.Required(
                CONF_CITY_ID,
                default=default,
            ): SelectSelector(SelectSelectorConfig(options=options)),
        }
    )


def _street_query_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку пошуку вулиці."""
    return vol.Schema(
        {
            vol.Required(
                CONF_STREET_QUERY,
                default=defaults.get(CONF_STREET_QUERY, ""),
            ): str,
        }
    )


def _street_schema(
    streets: list[dict], defaults: dict[str, Any]
) -> vol.Schema:
    """Схема кроку вибору вулиці зі знайдених."""
    options = [
        SelectOptionDict(label=s["value"], value=str(s["id"])) for s in streets
    ]
    return vol.Schema(
        {
            vol.Required(
                CONF_STREET_ID,
                default=defaults.get(CONF_STREET_ID, options[0]["value"]),
            ): SelectSelector(SelectSelectorConfig(options=options)),
        }
    )


def _house_query_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку пошуку будинку."""
    return vol.Schema(
        {
            vol.Required(
                CONF_HOUSE_QUERY,
                default=defaults.get(CONF_HOUSE_QUERY, ""),
            ): str,
        }
    )


def _house_schema(houses: list[dict], defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку вибору будинку зі знайдених."""
    options = [
        SelectOptionDict(label=h["value"], value=str(h["id"])) for h in houses
    ]
    return vol.Schema(
        {
            vol.Required(
                CONF_HOUSE_ID,
                default=defaults.get(CONF_HOUSE_ID, options[0]["value"]),
            ): SelectSelector(SelectSelectorConfig(options=options)),
        }
    )


def _interval_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку підтвердження адреси: тільки інтервал."""
    return vol.Schema(
        {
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
        }
    )


def _group_schema(
    groups: list[str], defaults: dict[str, Any]
) -> vol.Schema:
    """Схема кроку групи: випадаючий список груп + інтервал."""
    current = defaults.get(CONF_GROUP)
    options = list(groups)
    if current and current not in options:
        # Черга зникла з джерела — лишити її в списку, щоб можна
        # було зберегти налаштування; жива перевірка нижче скаже,
        # чи вона справді є в джерелі.
        options = [current, *options]
    # Дефолт групи — 1.1, якщо вона є в джерелі; інакше перша
    # зі списку. Поточна група (reconfigure/options) — важливіша.
    default = current or ("1.1" if "1.1" in options else options[0])
    return vol.Schema(
        {
            vol.Required(
                CONF_GROUP,
                default=default,
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(label=g, value=g) for g in options
                    ]
                )
            ),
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
        }
    )


def _notify_channel_from(defaults: dict[str, Any]) -> str:
    """Канал за збереженими службами: Telegram, застосунок або без сповіщень.

    Старий інтерфейс дозволяв обидві служби одночасно — тоді
    канал «telegram», а служба застосунку при перезбереженні
    скидається: канал тепер один.
    """
    if str(defaults.get(CONF_NOTIFY_TELEGRAM, "") or "").strip():
        return NOTIFY_CHANNEL_TELEGRAM
    if str(defaults.get(CONF_NOTIFY_MOBILE_APP, "") or "").strip():
        return NOTIFY_CHANNEL_MOBILE_APP
    return NOTIFY_CHANNEL_NONE


def _notify_channel_options() -> list[SelectOptionDict]:
    """Канали сповіщень: без сповіщень / застосунок / Telegram."""
    return [
        SelectOptionDict(label="Без сповіщень", value=NOTIFY_CHANNEL_NONE),
        SelectOptionDict(
            label="Home Assistant app",
            value=NOTIFY_CHANNEL_MOBILE_APP,
        ),
        SelectOptionDict(label="Telegram app", value=NOTIFY_CHANNEL_TELEGRAM),
    ]


def _notify_channel_default(defaults: dict[str, Any]) -> str:
    """Канал за замовчуванням для кроку каналу.

    Збережений канал — якщо він не «none»; інакше — за
    збереженими службами. У старих записів (до v0.3.11)
    ключа каналу нема, там служба — єдине джерело правди.
    """
    stored = str(defaults.get(CONF_NOTIFY_CHANNEL, "") or "")
    if stored in (NOTIFY_CHANNEL_MOBILE_APP, NOTIFY_CHANNEL_TELEGRAM):
        return stored
    return _notify_channel_from(defaults)


def _telegram_notify_options(hass) -> list[SelectOptionDict]:
    """Варіанти каналу Telegram: сутності notify.* чатів бота.

    У HA 2026.11 служби notify.telegram більше нема: інтеграція
    Telegram bot створює сутність notify.* на кожен дозволений
    чат, надсилання — через notify.send_message з entity_id.
    Стара служба notify.telegram (якщо ще існує) — теж варіант.
    """
    options: list[SelectOptionDict] = []
    services = hass.services.async_services_for_domain("notify")
    if "telegram" in services:
        options.append(
            SelectOptionDict(label="notify.telegram", value="notify.telegram")
        )
    registry = er.async_get(hass)
    for entry in registry.entities.values():
        if (
            entry.domain != "notify"
            or entry.platform != "telegram_bot"
            or entry.disabled
        ):
            continue
        state = hass.states.get(entry.entity_id)
        friendly = (
            state.attributes.get("friendly_name") if state else None
        ) or entry.name or entry.original_name
        label = (
            f"{friendly} ({entry.entity_id})"
            if friendly and friendly != entry.entity_id
            else entry.entity_id
        )
        options.append(
            SelectOptionDict(label=label, value=entry.entity_id)
        )
    options.sort(key=lambda option: option["label"].casefold())
    return options


def _notify_channel_service_options(
    hass, channel: str
) -> list[SelectOptionDict]:
    """Служби/сутності notify.* для вибраного каналу — тільки справжні.

    Telegram — сутності чатів бота (і стара notify.telegram,
    якщо існує), застосунок — тільки notify.mobile_app_*.
    «Не надсилати» тут нема: вимкнути сповіщення — це канал
    «Без сповіщень» на попередньому кроці. Якщо список
    порожній — крок каналу показує помилку і до служби
    взагалі не переходить.
    """
    if channel == NOTIFY_CHANNEL_TELEGRAM:
        return _telegram_notify_options(hass)
    services = hass.services.async_services_for_domain("notify")
    names = sorted(n for n in services if n.startswith("mobile_app_"))
    return [
        SelectOptionDict(label=f"notify.{name}", value=f"notify.{name}")
        for name in names
    ]


def _notify_language_options() -> list[SelectOptionDict]:
    """Мова сповіщень: авто (за мовою інтерфейсу HA) або вручну."""
    return [
        SelectOptionDict(label="Авто (за мовою інтерфейсу)", value="auto"),
        SelectOptionDict(label="Українська", value="uk"),
        SelectOptionDict(label="English", value="en"),
    ]


def _notify_channel_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Схема кроку каналу сповіщень (options flow)."""
    return vol.Schema(
        {
            vol.Required(
                CONF_NOTIFY_CHANNEL,
                default=_notify_channel_default(defaults),
            ): SelectSelector(
                SelectSelectorConfig(options=_notify_channel_options())
            ),
        }
    )


def _normalize_click_path(value: Any) -> str:
    """Шлях вкладки: обрізати пробіли, додати «/» на початку.

    Порожньо — головна сторінка. Повний URL лишається як є.
    """
    path = str(value or "").strip()
    if not path or path.startswith(("/", "http://", "https://")):
        return path
    return "/" + path


def _notify_service_schema(
    hass, channel: str, defaults: dict[str, Any]
) -> vol.Schema:
    """Схема кроку служби: служба каналу, тест, мова — мова внизу.

    Служба — Required: порожнього варіанта «Не надсилати»
    тут нема (вимкнути — це канал «Без сповіщень»), усі
    значення непорожні, тому пастка з v0.3.10 не діє.
    Дефолт — збережена служба каналу, а якщо її вже нема
    в списку — перша служба зі списку (список непорожній:
    крок каналу сюди не пускає без служб).
    Для каналу застосунку — поле шляху вкладки з годинником
    (Optional: порожнє значення — головна сторінка, а
    Required з порожнім рядком фронтенд не відправить).
    """
    options = _notify_channel_service_options(hass, channel)
    values = [option["value"] for option in options]
    if channel == NOTIFY_CHANNEL_TELEGRAM:
        service_default = str(defaults.get(CONF_NOTIFY_TELEGRAM, "") or "")
    else:
        service_default = str(defaults.get(CONF_NOTIFY_MOBILE_APP, "") or "")
    default = service_default if service_default in values else values[0]
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_NOTIFY_SERVICE,
            default=default,
        ): SelectSelector(
            SelectSelectorConfig(options=options)
        ),
    }
    if channel == NOTIFY_CHANNEL_MOBILE_APP:
        fields[
            vol.Optional(
                CONF_NOTIFY_CLICK_PATH,
                default=defaults.get(CONF_NOTIFY_CLICK_PATH, ""),
            )
        ] = str
    fields[
        vol.Required(
            CONF_NOTIFY_SEND_TEST,
            default=False,
        )
    ] = bool
    fields[
        vol.Required(
            CONF_NOTIFY_LANGUAGE,
            default=defaults.get(CONF_NOTIFY_LANGUAGE, "auto"),
        )
    ] = SelectSelector(
        SelectSelectorConfig(options=_notify_language_options())
    )
    return vol.Schema(fields)


def _all_defaults(entry: ConfigEntry | None) -> dict[str, Any]:
    """Усі налаштування запису (options перебивають data)."""
    keys = (
        (CONF_REGION, "kyiv"),
        (CONF_GROUP, "1.1"),
        (CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        (CONF_USE_CUSTOM_SOURCE, False),
        (CONF_CUSTOM_URL, ""),
        (CONF_CUSTOM_FORMAT, FORMAT_GPV),
        (CONF_ADDRESS_CITY, ""),
        (CONF_ADDRESS_STREET, ""),
        (CONF_ADDRESS_HOUSE, ""),
        (CONF_NOTIFY_ENABLED, False),
        (CONF_NOTIFY_CHANNEL, NOTIFY_CHANNEL_NONE),
        (CONF_NOTIFY_LANGUAGE, "auto"),
        (CONF_NOTIFY_CLICK_PATH, ""),
        (CONF_NOTIFY_TELEGRAM, ""),
        (CONF_NOTIFY_MOBILE_APP, ""),
    )
    if entry is None:
        return dict(keys)
    return {
        key: get_config_value(entry, key, default) for key, default in keys
    }


class _FlowSteps:
    """Спільний ланцюжок кроків для config flow і options flow."""

    _data: dict[str, Any]
    _groups: list[str]
    _cities: list[dict]
    _streets: list[dict]
    _houses: list[dict]
    _region_step_id: str
    _is_reconfigure: bool

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Ініціалізувати стан ланцюжка."""
        super().__init__(*args, **kwargs)
        self._data = {}
        self._groups = []
        self._cities = []
        self._streets = []
        self._houses = []
        self._region_step_id = "user"
        self._is_reconfigure = False

    def _city_id(self) -> int | None:
        """ID населеного пункту для API адрес (None — у Києва нема списку міст)."""
        city_id = self._data.get(CONF_CITY_ID)
        return int(city_id) if city_id is not None else None

    def _defaults(self) -> dict[str, Any]:
        """Поточні значення для форм."""
        return dict(self._data)

    def _source(self) -> tuple[str, str]:
        """(URL, формат) джерела за поточними _data."""
        return resolve_source(
            self._data[CONF_REGION],
            self._data.get(CONF_USE_CUSTOM_SOURCE, False),
            self._data.get(CONF_CUSTOM_URL, ""),
            self._data.get(CONF_CUSTOM_FORMAT, FORMAT_GPV),
        )

    async def _async_load_groups(self) -> str | None:
        """Живий список груп джерела в self._groups. None — ок,
        інакше ключ помилки."""
        url, fmt = self._source()
        try:
            self._groups = await async_fetch_groups(self.hass, url, fmt)
        except UpdateFailed as err:
            _LOGGER.warning(
                "Не вдалося отримати список груп з %s: %s", url, err
            )
            if "жодної групи" in str(err):
                return "no_groups"
            return "cannot_connect"
        return None

    async def _async_after_region(self) -> ConfigFlowResult:
        """Після кроку області або міста: своє джерело -> custom, Yasno ->
        вибір режиму, інакше — список груп -> крок групи."""
        if self._data.get(CONF_USE_CUSTOM_SOURCE):
            return await self.async_step_custom()
        if is_yasno_region(self._data[CONF_REGION]):
            return await self.async_step_mode()
        error = await self._async_load_groups()
        if error is not None:
            return self.async_show_form(
                step_id=self._region_step_id,
                data_schema=_region_schema(self._defaults()),
                errors={"base": error},
            )
        return await self.async_step_group()

    async def _async_after_mode(self) -> ConfigFlowResult:
        """Після кроку режиму: за групою — список груп, за адресою —
        населений пункт (де він є) або одразу пошук вулиці."""
        if self._data.get(CONF_MODE, MODE_GROUP) == MODE_ADDRESS:
            return await self._async_address_start()
        error = await self._async_load_groups()
        if error is not None:
            return self.async_show_form(
                step_id="mode",
                data_schema=_mode_schema(self._defaults()),
                errors={"base": error},
            )
        return await self.async_step_group()

    async def _async_address_start(self) -> ConfigFlowResult:
        """Початок режиму «за адресою»: чи є в області або місті населені пункти.

        Прапорець hasCities — з живого /regions Yasno. Якщо міст
        нема (Київ) — кроки міста пропускаються взагалі, cityId
        нікуди не передається, поведінка як раніше. Якщо /regions
        недоступний — помилка на кроці режиму.
        """
        region_id, _dso_id = yasno_ids(self._data[CONF_REGION])
        try:
            regions = await async_fetch_regions(self.hass)
        except YasnoAddressError as err:
            _LOGGER.warning("Не вдалося отримати області Yasno: %s", err)
            return self.async_show_form(
                step_id="mode",
                data_schema=_mode_schema(self._defaults()),
                errors={"base": "cannot_connect"},
            )
        region = next(
            (r for r in regions if r.get("id") == region_id), None
        )
        if region is not None and region.get("hasCities"):
            return await self.async_step_city_query()
        return await self.async_step_street_query()

    async def async_step_city_query(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок пошуку населеного пункту (режим «за адресою»).

        Рівно один збіг або точна назва — одразу до пошуку вулиці,
        без кроку вибору.
        """
        if user_input is not None:
            self._data.update(user_input)
            region_id, dso_id = yasno_ids(self._data[CONF_REGION])
            try:
                self._cities = await async_fetch_cities(
                    self.hass,
                    region_id,
                    dso_id,
                    user_input[CONF_CITY_QUERY],
                )
            except YasnoAddressError as err:
                _LOGGER.warning(
                    "Пошук населеного пункту не вдався: %s", err
                )
                return self.async_show_form(
                    step_id="city_query",
                    data_schema=_city_query_schema(self._defaults()),
                    errors={"base": "cannot_connect"},
                )
            if not self._cities:
                return self.async_show_form(
                    step_id="city_query",
                    data_schema=_city_query_schema(self._defaults()),
                    errors={"base": "no_cities"},
                )
            if len(self._cities) == 1:
                self._apply_city(str(self._cities[0]["id"]))
                return await self.async_step_street_query()
            exact = _find_exact_match(
                self._cities, user_input[CONF_CITY_QUERY]
            )
            if exact is not None:
                self._apply_city(str(exact["id"]))
                return await self.async_step_street_query()
            return await self.async_step_city()
        return self.async_show_form(
            step_id="city_query",
            data_schema=_city_query_schema(self._defaults()),
        )

    def _apply_city(self, city_id: str) -> None:
        """Зафіксувати вибраний населений пункт в _data."""
        label = next(
            (c["value"] for c in self._cities if str(c["id"]) == city_id),
            city_id,
        )
        self._data[CONF_CITY_ID] = int(city_id)
        self._data[CONF_ADDRESS_CITY] = label

    async def async_step_city(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок вибору населеного пункту зі знайдених."""
        if user_input is not None:
            self._apply_city(user_input[CONF_CITY_ID])
            return await self.async_step_street_query()
        return self.async_show_form(
            step_id="city",
            data_schema=_city_schema(self._cities, self._defaults()),
        )

    async def _async_check_current(self) -> str | None:
        """Жива перевірка групи в _data проти джерела."""
        return await _async_check_source(
            self.hass,
            self._data[CONF_REGION],
            self._data[CONF_GROUP],
            self._data.get(CONF_USE_CUSTOM_SOURCE, False),
            self._data.get(CONF_CUSTOM_URL, ""),
            self._data.get(CONF_CUSTOM_FORMAT, FORMAT_GPV),
        )

    async def async_step_custom(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок свого джерела: URL і формат, далі — список груп."""
        if user_input is not None:
            self._data.update(user_input)
            error = await self._async_load_groups()
            if error is not None:
                return self.async_show_form(
                    step_id="custom",
                    data_schema=_custom_schema(self._defaults()),
                    errors={"base": error},
                )
            return await self.async_step_group()
        return self.async_show_form(
            step_id="custom",
            data_schema=_custom_schema(self._defaults()),
        )

    async def async_step_mode(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок вибору режиму для Києва і Дніпра (Yasno)."""
        if user_input is not None:
            self._data.update(user_input)
            return await self._async_after_mode()
        return self.async_show_form(
            step_id="mode",
            data_schema=_mode_schema(self._defaults()),
        )

    async def async_step_street_query(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок пошуку вулиці (режим «за адресою»).

        Рівно один збіг або точна назва — одразу до пошуку будинку,
        без кроку вибору.
        """
        if user_input is not None:
            self._data.update(user_input)
            region_id, dso_id = yasno_ids(self._data[CONF_REGION])
            try:
                self._streets = await async_fetch_streets(
                    self.hass,
                    region_id,
                    dso_id,
                    user_input[CONF_STREET_QUERY],
                    city_id=self._city_id(),
                )
            except YasnoAddressError as err:
                _LOGGER.warning("Пошук вулиці не вдався: %s", err)
                return self.async_show_form(
                    step_id="street_query",
                    data_schema=_street_query_schema(self._defaults()),
                    errors={"base": "cannot_connect"},
                )
            if not self._streets:
                return self.async_show_form(
                    step_id="street_query",
                    data_schema=_street_query_schema(self._defaults()),
                    errors={"base": "no_streets"},
                )
            if len(self._streets) == 1:
                self._apply_street(str(self._streets[0]["id"]))
                return await self.async_step_house_query()
            exact = _find_exact_match(
                self._streets, user_input[CONF_STREET_QUERY]
            )
            if exact is not None:
                self._apply_street(str(exact["id"]))
                return await self.async_step_house_query()
            return await self.async_step_street()
        return self.async_show_form(
            step_id="street_query",
            data_schema=_street_query_schema(self._defaults()),
        )

    def _apply_street(self, street_id: str) -> None:
        """Зафіксувати вибрану вулицю в _data."""
        label = next(
            (s["value"] for s in self._streets if str(s["id"]) == street_id),
            street_id,
        )
        self._data[CONF_STREET_ID] = street_id
        self._data[CONF_ADDRESS_STREET] = label

    async def async_step_street(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок вибору вулиці зі знайдених."""
        if user_input is not None:
            self._apply_street(user_input[CONF_STREET_ID])
            return await self.async_step_house_query()
        return self.async_show_form(
            step_id="street",
            data_schema=_street_schema(self._streets, self._defaults()),
        )

    async def async_step_house_query(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок пошуку будинку (режим «за адресою»).

        Рівно один збіг або точний номер — одразу до визначення
        групи, без кроку вибору.
        """
        if user_input is not None:
            self._data.update(user_input)
            region_id, dso_id = yasno_ids(self._data[CONF_REGION])
            try:
                self._houses = await async_fetch_houses(
                    self.hass,
                    region_id,
                    dso_id,
                    int(self._data[CONF_STREET_ID]),
                    user_input[CONF_HOUSE_QUERY],
                    city_id=self._city_id(),
                )
            except YasnoAddressError as err:
                _LOGGER.warning("Пошук будинку не вдався: %s", err)
                return self.async_show_form(
                    step_id="house_query",
                    data_schema=_house_query_schema(self._defaults()),
                    errors={"base": "cannot_connect"},
                )
            if not self._houses:
                return self.async_show_form(
                    step_id="house_query",
                    data_schema=_house_query_schema(self._defaults()),
                    errors={"base": "no_houses"},
                )
            if len(self._houses) == 1:
                self._apply_house(str(self._houses[0]["id"]))
                return await self._async_after_house_choice("house_query")
            exact = _find_exact_match(
                self._houses, user_input[CONF_HOUSE_QUERY]
            )
            if exact is not None:
                self._apply_house(str(exact["id"]))
                return await self._async_after_house_choice("house_query")
            return await self.async_step_house()
        return self.async_show_form(
            step_id="house_query",
            data_schema=_house_query_schema(self._defaults()),
        )

    def _apply_house(self, house_id: str) -> None:
        """Зафіксувати вибраний будинок в _data."""
        label = next(
            (h["value"] for h in self._houses if str(h["id"]) == house_id),
            house_id,
        )
        self._data[CONF_HOUSE_ID] = house_id
        self._data[CONF_ADDRESS_HOUSE] = label

    async def _async_after_house_choice(
        self, failed_step: str
    ) -> ConfigFlowResult:
        """Після вибору будинку: група визначається сама.

        failed_step — крок, на який повернутися, якщо групу
        визначити не вдалося («house» — зі списку, «house_query» —
        з авто-переходу при одному збігу).
        """
        region_id, dso_id = yasno_ids(self._data[CONF_REGION])
        try:
            group = await async_fetch_group_by_address(
                self.hass,
                region_id,
                dso_id,
                int(self._data[CONF_STREET_ID]),
                int(self._data[CONF_HOUSE_ID]),
                city_id=self._city_id(),
            )
        except YasnoAddressNotFoundError as err:
            # 404 — сервер відповів, але групи для цієї адреси
            # в нього нема. Це не проблема з мережею, тому
            # показуємо чесну помилку, а не cannot_connect.
            _LOGGER.warning("Yasno не повернув групу для адреси: %s", err)
            error_key = "no_group_for_address"
        except YasnoAddressError as err:
            _LOGGER.warning("Визначення групи за адресою не вдалося: %s", err)
            error_key = "cannot_connect"
        else:
            self._data[CONF_GROUP] = group
            return await self.async_step_confirm_address()
        if failed_step == "house":
            return self.async_show_form(
                step_id="house",
                data_schema=_house_schema(self._houses, self._defaults()),
                errors={"base": error_key},
            )
        return self.async_show_form(
            step_id="house_query",
            data_schema=_house_query_schema(self._defaults()),
            errors={"base": error_key},
        )

    async def async_step_house(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок вибору будинку; далі група визначається сама."""
        if user_input is not None:
            self._apply_house(user_input[CONF_HOUSE_ID])
            return await self._async_after_house_choice("house")
        return self.async_show_form(
            step_id="house",
            data_schema=_house_schema(self._houses, self._defaults()),
        )

    async def async_step_confirm_address(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Підтвердження: адреса і визначена група + інтервал."""
        if user_input is not None:
            self._data.update(user_input)
            error = await self._async_check_current()
            if error is not None:
                return self.async_show_form(
                    step_id="confirm_address",
                    data_schema=_interval_schema(self._defaults()),
                    description_placeholders=self._address_placeholders(),
                    errors={"base": error},
                )
            return await self._async_after_group_choice()
        return self.async_show_form(
            step_id="confirm_address",
            data_schema=_interval_schema(self._defaults()),
            description_placeholders=self._address_placeholders(),
        )

    def _address_placeholders(self) -> dict[str, str]:
        """Підстановки для кроку підтвердження адреси.

        Місто — з комою на кінці, коли воно є («м. Дніпро, »),
        і порожнім рядком, коли нема (Київ): опис кроку
        «Адреса: {city}{street} {house}...» в обох випадках чистий.
        """
        city = str(self._data.get(CONF_ADDRESS_CITY, ""))
        return {
            "city": f"{city}, " if city else "",
            "street": str(self._data.get(CONF_ADDRESS_STREET, "")),
            "house": str(self._data.get(CONF_ADDRESS_HOUSE, "")),
            "group": str(self._data.get(CONF_GROUP, "")),
        }

    async def async_step_group(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок групи: випадаючий список груп + інтервал."""
        if user_input is not None:
            self._data.update(user_input)
            # Режим «за групою»: адреса з попереднього налаштування
            # більше не діє.
            self._data[CONF_ADDRESS_CITY] = ""
            self._data[CONF_CITY_ID] = None
            self._data[CONF_ADDRESS_STREET] = ""
            self._data[CONF_ADDRESS_HOUSE] = ""
            error = await self._async_check_current()
            if error is not None:
                return self.async_show_form(
                    step_id="group",
                    data_schema=_group_schema(self._groups, self._defaults()),
                    errors={"base": error},
                )
            return await self._async_after_group_choice()
        return self.async_show_form(
            step_id="group",
            data_schema=_group_schema(self._groups, self._defaults()),
        )

    async def _async_after_group_choice(self) -> ConfigFlowResult:
        """Після вибору групи: config flow завершує запис,
        options flow переходить до сповіщень."""
        raise NotImplementedError


class HaPowerOutageClockOptionsFlow(_FlowSteps, OptionsFlow):
    """Налаштування запису (після встановлення)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Меню: розклад або сповіщення."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["schedule", "notify"],
        )

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Гілка розкладу: крок області або міста з поточними значеннями."""
        # У HA 2026.11 у OptionsFlow нема атрибута _config_entry
        # (він був тільки у застарілого OptionsFlowWithConfigEntry) —
        # запис доступний тільки через властивість config_entry.
        # Звернення до self._config_entry давало AttributeError і
        # 500 при відкритті «Налаштувати».
        if not self._data:
            self._data = _all_defaults(self.config_entry)
            # Режим за замовчуванням — за наявною адресою.
            self._data[CONF_MODE] = (
                MODE_ADDRESS if self._data.get(CONF_ADDRESS_STREET) else MODE_GROUP
            )
            self._data[CONF_CITY_QUERY] = self._data.get(
                CONF_ADDRESS_CITY, ""
            )
            self._data[CONF_STREET_QUERY] = self._data.get(
                CONF_ADDRESS_STREET, ""
            )
            self._data[CONF_HOUSE_QUERY] = self._data.get(
                CONF_ADDRESS_HOUSE, ""
            )
        self._region_step_id = "schedule"
        if user_input is not None:
            self._data.update(user_input)
            return await self._async_after_region()
        return self.async_show_form(
            step_id="schedule",
            data_schema=_region_schema(self._defaults()),
        )

    async def async_step_notify(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок сповіщень: вибір каналу.

        «Без сповіщень» — одразу зберегти і завершити.
        Інакше — крок служби цього каналу; якщо для каналу
        нема жодної служби — форма каналу показується знову
        з помилкою (до служби взагалі не переходимо).
        """
        if not self._data:
            self._data = _all_defaults(self.config_entry)
        if user_input is not None:
            self._data.update(user_input)
            channel = str(user_input.get(CONF_NOTIFY_CHANNEL, ""))
            if channel == NOTIFY_CHANNEL_NONE:
                self._data[CONF_NOTIFY_ENABLED] = False
                self._data[CONF_NOTIFY_CHANNEL] = NOTIFY_CHANNEL_NONE
                self._data[CONF_NOTIFY_TELEGRAM] = ""
                self._data[CONF_NOTIFY_MOBILE_APP] = ""
                return self._async_finish_options()
            if not _notify_channel_service_options(self.hass, channel):
                error = (
                    "telegram_not_configured"
                    if channel == NOTIFY_CHANNEL_TELEGRAM
                    else "mobile_app_not_configured"
                )
                return self.async_show_form(
                    step_id="notify",
                    data_schema=_notify_channel_schema(self._defaults()),
                    errors={"base": error},
                )
            return await self.async_step_notify_service()
        return self.async_show_form(
            step_id="notify",
            data_schema=_notify_channel_schema(self._defaults()),
        )

    async def async_step_notify_service(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Крок служби каналу: служба, тестове сповіщення, мова внизу.

        Тест надсилається одразу при натисканні «Надіслати»,
        до збереження: якщо службу не знайдено або надіслати
        не вдалося — форма показується знову з помилкою
        і нічого не зберігається.
        """
        if not self._data:
            self._data = _all_defaults(self.config_entry)
        channel = str(
            self._data.get(
                CONF_NOTIFY_CHANNEL,
                _notify_channel_from(self._defaults()),
            )
        )
        if user_input is not None:
            service = str(user_input.get(CONF_NOTIFY_SERVICE, "") or "")
            language = str(
                user_input.get(CONF_NOTIFY_LANGUAGE, "auto") or "auto"
            )
            # Шлях вкладки є тільки у формі каналу застосунку;
            # для Telegram збережене значення не чіпаємо.
            if CONF_NOTIFY_CLICK_PATH in user_input:
                self._data[CONF_NOTIFY_CLICK_PATH] = _normalize_click_path(
                    user_input.get(CONF_NOTIFY_CLICK_PATH)
                )
            click_path = str(
                self._data.get(CONF_NOTIFY_CLICK_PATH, "") or ""
            )
            # Значення форми — в _data одразу: при помилці тесту
            # форма показується знову з ними, а не зі старими.
            # Зберігається все тільки після успішного тесту
            # (або коли тест не замовлено).
            self._data[CONF_NOTIFY_ENABLED] = bool(service)
            self._data[CONF_NOTIFY_CHANNEL] = channel
            self._data[CONF_NOTIFY_LANGUAGE] = language
            if channel == NOTIFY_CHANNEL_TELEGRAM:
                self._data[CONF_NOTIFY_TELEGRAM] = service
                self._data[CONF_NOTIFY_MOBILE_APP] = ""
            else:
                self._data[CONF_NOTIFY_MOBILE_APP] = service
                self._data[CONF_NOTIFY_TELEGRAM] = ""
            if user_input.get(CONF_NOTIFY_SEND_TEST):
                try:
                    await async_send_test_notification(
                        self.hass, service, language, click_path
                    )
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning(
                        "Тестове сповіщення через %s не надіслалося: %s",
                        service,
                        err,
                    )
                    return self.async_show_form(
                        step_id="notify_service",
                        data_schema=_notify_service_schema(
                            self.hass, channel, self._defaults()
                        ),
                        errors={"base": "test_failed"},
                    )
            return self._async_finish_options()
        return self.async_show_form(
            step_id="notify_service",
            data_schema=_notify_service_schema(
                self.hass, channel, self._defaults()
            ),
        )

    async def _async_after_group_choice(self) -> ConfigFlowResult:
        """Після вибору групи — до кроку сповіщень."""
        return await self.async_step_notify()

    def _async_finish_options(self) -> ConfigFlowResult:
        """Зберегти налаштування: поточні + змінені в цьому flow."""
        merged = {**_all_defaults(self.config_entry), **self._data}
        data = {
            key: merged[key]
            for key in (
                CONF_REGION,
                CONF_GROUP,
                CONF_SCAN_INTERVAL,
                CONF_USE_CUSTOM_SOURCE,
                CONF_CUSTOM_URL,
                CONF_CUSTOM_FORMAT,
                CONF_ADDRESS_CITY,
                CONF_ADDRESS_STREET,
                CONF_ADDRESS_HOUSE,
                CONF_NOTIFY_ENABLED,
                CONF_NOTIFY_CHANNEL,
                CONF_NOTIFY_LANGUAGE,
                CONF_NOTIFY_CLICK_PATH,
                CONF_NOTIFY_TELEGRAM,
                CONF_NOTIFY_MOBILE_APP,
            )
        }
        return self.async_create_entry(title="", data=data)


class HaPowerOutageClockConfigFlow(_FlowSteps, ConfigFlow, domain=DOMAIN):
    """Config flow інтеграції."""

    VERSION = 1

    def __init__(self) -> None:
        """Ініціалізувати flow."""
        super().__init__()

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> HaPowerOutageClockOptionsFlow:
        """Повернути options flow."""
        return HaPowerOutageClockOptionsFlow()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Переналаштувати існуючий запис без перевстановлення."""
        self._is_reconfigure = True
        entry = self._get_reconfigure_entry()
        if not self._data:
            self._data = _all_defaults(entry)
            self._data[CONF_MODE] = (
                MODE_ADDRESS if self._data.get(CONF_ADDRESS_STREET) else MODE_GROUP
            )
            self._data[CONF_CITY_QUERY] = self._data.get(
                CONF_ADDRESS_CITY, ""
            )
            self._data[CONF_STREET_QUERY] = self._data.get(
                CONF_ADDRESS_STREET, ""
            )
            self._data[CONF_HOUSE_QUERY] = self._data.get(
                CONF_ADDRESS_HOUSE, ""
            )
        return await self.async_step_user(user_input)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Перший крок: область або місто і прапорець свого джерела."""
        self._region_step_id = "user"
        if user_input is not None:
            self._data.update(user_input)
            return await self._async_after_region()
        return self.async_show_form(
            step_id="user",
            data_schema=_region_schema(self._defaults()),
        )

    async def _async_after_group_choice(self) -> ConfigFlowResult:
        """Після вибору групи — створити (або оновити) запис.

        Новий запис — тільки поки годинників менше за MAX_CLOCKS:
        кожен опитує публічне джерело, сотня записів — це
        навантаження і на джерело, і на Home Assistant.
        Переналаштування існуючого запису ліміт не рахує.
        """
        if not self._is_reconfigure:
            existing = self.hass.config_entries.async_entries(DOMAIN)
            if len(existing) >= MAX_CLOCKS:
                return self.async_abort(reason="max_entries")
        data = {
            CONF_REGION: self._data[CONF_REGION],
            CONF_GROUP: self._data[CONF_GROUP],
            CONF_SCAN_INTERVAL: self._data[CONF_SCAN_INTERVAL],
            CONF_USE_CUSTOM_SOURCE: self._data[CONF_USE_CUSTOM_SOURCE],
            CONF_CUSTOM_URL: self._data.get(CONF_CUSTOM_URL, ""),
            CONF_CUSTOM_FORMAT: self._data.get(CONF_CUSTOM_FORMAT, FORMAT_GPV),
            CONF_ADDRESS_CITY: self._data.get(CONF_ADDRESS_CITY, ""),
            CONF_ADDRESS_STREET: self._data.get(CONF_ADDRESS_STREET, ""),
            CONF_ADDRESS_HOUSE: self._data.get(CONF_ADDRESS_HOUSE, ""),
        }
        # Група вже перевірена живим запитом на кроці групи або
        # підтвердження адреси; тут — тільки створення запису.
        region_name = REGIONS[data[CONF_REGION]]["name"]
        if data[CONF_ADDRESS_STREET]:
            city = data.get(CONF_ADDRESS_CITY, "")
            city_part = f"{city}, " if city else ""
            title = (
                f"{region_name}, {city_part}{data[CONF_ADDRESS_STREET]} "
                f"{data[CONF_ADDRESS_HOUSE]} — {data[CONF_GROUP]}"
            )
        else:
            title = f"{region_name} {data[CONF_GROUP]}"
        if data[CONF_USE_CUSTOM_SOURCE]:
            title += f" ({data[CONF_CUSTOM_FORMAT]})"
        if self._is_reconfigure:
            entry = self._get_reconfigure_entry()
            return self.async_update_reload_and_abort(entry, data_updates=data)
        await self.async_set_unique_id(
            f"{data[CONF_REGION]}:{data[CONF_GROUP]}"
            f":{data[CONF_CUSTOM_URL] if data[CONF_USE_CUSTOM_SOURCE] else 'builtin'}"
        )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=title, data=data)
