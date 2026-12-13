"""Сталі інтеграції Power Outage Clock."""

from __future__ import annotations

DOMAIN = "ha_power_outage_clock"

# Максимальна кількість годинників (записів) одночасно.
# Обмежувач від випадкових 100 записів: кожен опитує публічне
# джерело і тримає координатор. Змінити можна тільки правкою
# цього файла в папці інтеграції — свідомо, на совісті власника.
MAX_CLOCKS = 10

CONF_REGION = "region"
CONF_GROUP = "group"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_USE_CUSTOM_SOURCE = "use_custom_source"
CONF_CUSTOM_URL = "custom_url"
CONF_CUSTOM_FORMAT = "custom_format"

# Адреса будинку (режим Yasno «за адресою»): населений пункт,
# вулиця і будинок окремо, щоб показати їх у заголовку запису.
CONF_ADDRESS_CITY = "address_city"
CONF_ADDRESS_STREET = "address_street"
CONF_ADDRESS_HOUSE = "address_house"

# Сповіщення (options flow): канал (без сповіщень / застосунок /
# Telegram) і служби notify.*. Порожній рядок — «не надсилати».
# Прапорець CONF_NOTIFY_ENABLED похідний: увімкнено, коли канал
# вибрано і службу вибрано. Внутрішня модель (служби, мова)
# не змінилася — координатор читає ті самі ключі.
CONF_NOTIFY_ENABLED = "notify_enabled"
CONF_NOTIFY_TELEGRAM = "notify_telegram"
CONF_NOTIFY_MOBILE_APP = "notify_mobile_app"
CONF_NOTIFY_CHANNEL = "notify_channel"
NOTIFY_CHANNEL_NONE = "none"
NOTIFY_CHANNEL_MOBILE_APP = "mobile_app"
NOTIFY_CHANNEL_TELEGRAM = "telegram"
# Тимчасові ключі кроку служби: не зберігаються в записі,
# на збереженні розкладаються в CONF_NOTIFY_TELEGRAM /
# CONF_NOTIFY_MOBILE_APP і CONF_NOTIFY_ENABLED.
CONF_NOTIFY_SERVICE = "notify_service"
CONF_NOTIFY_SEND_TEST = "notify_send_test"

# Мова сповіщень (options flow): "auto" — за мовою інтерфейсу
# Home Assistant (hass.config.language), "uk"/"en" — вручну.
CONF_NOTIFY_LANGUAGE = "notify_language"
NOTIFY_LANG_AUTO = "auto"
NOTIFY_LANG_UK = "uk"
NOTIFY_LANG_EN = "en"

# Шлях вкладки з годинником (options flow, канал застосунку):
# натискання на сповіщення відкриває її замість головної
# сторінки, наприклад «/lovelace/0». Порожньо — головна.
CONF_NOTIFY_CLICK_PATH = "notify_click_path"

# Режим вибору групи для Yasno-областей: вручну або за адресою.
CONF_MODE = "mode"
MODE_GROUP = "group"
MODE_ADDRESS = "address"

# Текстові поля пошуку в режимі «за адресою» і вибір зі списків.
CONF_CITY_QUERY = "city_query"
CONF_CITY_ID = "city_id"
CONF_STREET_QUERY = "street_query"
CONF_STREET_ID = "street_id"
CONF_HOUSE_QUERY = "house_query"
CONF_HOUSE_ID = "house_id"

DEFAULT_SCAN_INTERVAL = 15
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 60

FORMAT_GPV = "gpv"
FORMAT_YASNO = "yasno"
FORMATS = (FORMAT_GPV, FORMAT_YASNO)

YASNO_BASE_URL = "https://app.yasno.ua/api/blackout-service/public/shutdowns"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com"

# Публічні джерела за назвою області або міста. Користувач вказує тільки область або місто —
# пакет сам підставляє URL. Вінниця — тільки vn-progr, olnet93 давно
# не оновлюється і в списку його нема.
# Для Yasno: region_id / dso_id з публічного API app.yasno.ua.
# Для GPV: raw-файл JSON на GitHub.
REGIONS: dict[str, dict] = {
    "vinnytsia": {
        "name": "Вінницька область",
        "provider": "Вінницяобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/vn-progr/gpv-voe-vinnytsia/main/data/Vinnytsiaoblenerho.json",
    },
    "dnipro": {
        "name": "Дніпро",
        "provider": "ДнЕМ (Yasno)",
        "format": FORMAT_YASNO,
        "yasno_region_id": 3,
        "yasno_dso_id": 301,
    },
    "dnipro-cek": {
        "name": "Дніпро (ЦЕК)",
        "provider": "ЦЕК (Yasno)",
        "format": FORMAT_YASNO,
        "yasno_region_id": 3,
        "yasno_dso_id": 303,
    },
    "dnipro-oblast": {
        "name": "Дніпропетровська область",
        "provider": "ДТЕК",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/uapowerguardkit/outage-data-ua/main/data/dnipro.json",
    },
    "zhytomyr": {
        "name": "Житомирська область",
        "provider": "Житомиробленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Zhytomyroblenergo.json",
    },
    "zakarpattia": {
        "name": "Закарпатська область",
        "provider": "Закарпаттяобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Zakarpattiaoblenerho.json",
    },
    "zaporizhzhia": {
        "name": "Запорізька область",
        "provider": "Запоріжжяобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Zaporizhzhiaoblenergo.json",
    },
    "ivano-frankivsk": {
        "name": "Івано-Франківська область",
        "provider": "Прикарпаттяобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Prykarpattiaoblenerho.json",
    },
    "kyiv": {
        "name": "Київ",
        "provider": "ДТЕК (Yasno)",
        "format": FORMAT_YASNO,
        "yasno_region_id": 25,
        "yasno_dso_id": 902,
    },
    "kyiv-oblast": {
        "name": "Київська область",
        "provider": "ДТЕК",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/uapowerguardkit/outage-data-ua/main/data/kyiv-region.json",
    },
    "lviv": {
        "name": "Львівська область",
        "provider": "Львівобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Lvivoblenerho.json",
    },
    "odesa": {
        "name": "Одеська область",
        "provider": "ДТЕК",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/uapowerguardkit/outage-data-ua/main/data/odesa.json",
    },
    "poltava": {
        "name": "Полтавська область",
        "provider": "Полтаваобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Poltavaoblenergo.json",
    },
    "rivne": {
        "name": "Рівненська область",
        "provider": "Рівнеобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Rivneoblenergo.json",
    },
    "ternopil": {
        "name": "Тернопільська область",
        "provider": "Тернопільобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Ternopiloblenerho.json",
    },
    "kharkiv": {
        "name": "Харківська область",
        "provider": "Харківобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Kharkivoblenerho.json",
    },
    "khmelnytskyi": {
        "name": "Хмельницька область",
        "provider": "Хмельницькобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Khmelnytskoblenerho.json",
    },
    "cherkasy": {
        "name": "Черкаська область",
        "provider": "Черкасиобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Cherkasyoblenergo.json",
    },
    "chernihiv": {
        "name": "Чернігівська область",
        "provider": "Чернігівобленерго",
        "format": FORMAT_GPV,
        "url": f"{GITHUB_RAW_BASE}/yaroslav2901/OE_OUTAGE_DATA/main/data/Chernihivoblenergo.json",
    },
}


def region_source(region: str) -> tuple[str, str]:
    """Повернути (URL, формат) публічного джерела області."""
    info = REGIONS[region]
    if info["format"] == FORMAT_YASNO:
        url = (
            f"{YASNO_BASE_URL}/regions/{info['yasno_region_id']}"
            f"/dsos/{info['yasno_dso_id']}/planned-outages"
        )
        return url, FORMAT_YASNO
    return info["url"], FORMAT_GPV


def is_yasno_region(region: str) -> bool:
    """Чи область на Yasno: для неї доступний режим «за адресою»."""
    info = REGIONS.get(region)
    return bool(info) and info["format"] == FORMAT_YASNO


def yasno_ids(region: str) -> tuple[int, int]:
    """(region_id, dso_id) Yasno-області для API адрес."""
    info = REGIONS[region]
    return int(info["yasno_region_id"]), int(info["yasno_dso_id"])


def resolve_source(
    region: str, use_custom: bool, custom_url: str, custom_format: str
) -> tuple[str, str]:
    """Повернути (URL, формат) джерела: своє або публічне для області."""
    if use_custom and custom_url:
        return custom_url, custom_format
    return region_source(region)


# --- Вбудована картка Lovelace ---
# Версія береться з manifest.json, щоб URL ресурсу картки (?v=...)
# завжди збігався з версією інтеграції (див. frontend/__init__.py).
from pathlib import Path  # noqa: E402
import json  # noqa: E402

_MANIFEST_PATH = Path(__file__).parent / "manifest.json"
try:
    INTEGRATION_VERSION: str = (
        json.loads(_MANIFEST_PATH.read_text(encoding="utf-8")).get(
            "version", "0.0.0"
        )
    )
except (OSError, ValueError):
    INTEGRATION_VERSION = "0.0.0"

# Базовий URL, за яким інтеграція віддає картку (StaticPathConfig).
URL_BASE = "/ha_power_outage_clock_static"
CARD_FILENAME = "ha-power-outage-clock.js"
JSMODULES: list[dict[str, str]] = [
    {
        "name": "Power Outage Clock",
        "filename": CARD_FILENAME,
        "version": INTEGRATION_VERSION,
    }
]
