"""Опитування джерела розкладу відключень.

Координатор тягне JSON звичайним GET (без ключа і авторизації),
розбирає його розбірником з parsers.py і рахує похідні дані:
статистику, diff/appeared проти попереднього розкладу і смужки
історії змін (slivers). При недоступному або застарілому джерелі
координатор не оновлює дані — сенсор тримає останній добрий
розклад.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_NOTIFY_CLICK_PATH,
    CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_LANGUAGE,
    CONF_NOTIFY_MOBILE_APP,
    CONF_NOTIFY_TELEGRAM,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_USE_CUSTOM_SOURCE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FORMAT_GPV,
    FORMAT_YASNO,
    NOTIFY_LANG_AUTO,
    NOTIFY_LANG_EN,
    NOTIFY_LANG_UK,
    resolve_source,
)
from .parsers import (
    KYIV,
    compute_appeared,
    compute_diff,
    parse_gpv,
    parse_yasno,
    stats_for_days,
    update_slivers,
)

_LOGGER = logging.getLogger(__name__)

# Дані старші за це — застарілі: тримаємо останній розклад
# (поріг свіжості — 2 дні за fact.update).
STALE_AFTER = timedelta(days=2)


def get_config_value(
    entry: ConfigEntry, key: str, default: Any = None
) -> Any:
    """Значення налаштування: options перебивають data."""
    return entry.options.get(key, entry.data.get(key, default))


async def _async_fetch_doc(hass: HomeAssistant, url: str) -> Any:
    """Завантажити JSON з URL і розібрати його."""
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(60):
            async with session.get(url) as response:
                response.raise_for_status()
                text = await response.text()
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise UpdateFailed(f"Не вдалося отримати розклад з {url}: {err}") from err
    # GitHub віддає raw-JSON з Content-Type: text/plain, а aiohttp
    # response.json() такий тип відхиляє — тому розбираємо текст самі.
    try:
        return json.loads(text)
    except ValueError as err:
        raise UpdateFailed(f"Джерело повернуло не JSON: {err}") from err


async def async_fetch_schedule(
    hass: HomeAssistant, url: str, fmt: str, group: str
) -> dict:
    """Завантажити JSON з джерела і розібрати його. UpdateFailed — при
    будь-якій проблемі (мережа, формат, невідома група)."""
    doc = await _async_fetch_doc(hass, url)
    try:
        if fmt == FORMAT_GPV:
            return parse_gpv(doc, group)
        if fmt == FORMAT_YASNO:
            return parse_yasno(doc, group)
        raise UpdateFailed(f"Невідомий формат джерела: {fmt}")
    except ValueError as err:
        raise UpdateFailed(str(err)) from err


def _group_sort_key(group: str) -> tuple:
    """Ключ сортування груп: "1.1" < "2.1" < "10.1"."""
    out = []
    for chunk in group.split("."):
        out.append(int(chunk) if chunk.isdigit() else chunk)
    return tuple(out)


def groups_from_doc(doc: Any, fmt: str) -> list[str]:
    """Список груп з документа джерела (без звернення до мережі).

    GPV — ключі "GPV<черга>" з усіх днів fact.data (плюс sch_names
    з preset, якщо є); Yasno — ключі верхнього рівня відповіді.
    """
    groups: set[str] = set()
    if fmt == FORMAT_GPV:
        if not isinstance(doc, dict) or not isinstance(doc.get("fact"), dict):
            raise ValueError("not a GPV document: no 'fact' object")
        data = doc["fact"].get("data")
        if isinstance(data, dict):
            for day_obj in data.values():
                if isinstance(day_obj, dict):
                    for key in day_obj:
                        if key.startswith("GPV"):
                            groups.add(key[3:])
        preset = doc.get("preset") or {}
        if isinstance(preset, dict):
            sch_names = preset.get("sch_names") or {}
            if isinstance(sch_names, dict):
                for key in sch_names:
                    if key.startswith("GPV"):
                        groups.add(key[3:])
    elif fmt == FORMAT_YASNO:
        if not isinstance(doc, dict):
            raise ValueError("unexpected Yasno response format")
        for key in doc:
            if re.fullmatch(r"\d+\.\d+", key):
                groups.add(key)
    else:
        raise ValueError(f"Невідомий формат джерела: {fmt}")
    return sorted(groups, key=_group_sort_key)


async def async_fetch_groups(hass: HomeAssistant, url: str, fmt: str) -> list[str]:
    """Завантажити документ джерела і повернути список його груп.

    Для випадаючого меню в майстрі: групи беруться з живої
    відповіді джерела, а не вгадуються. Порожній список — теж
    UpdateFailed, щоб майстер показав помилку, а не порожнє меню.
    """
    doc = await _async_fetch_doc(hass, url)
    try:
        groups = groups_from_doc(doc, fmt)
    except ValueError as err:
        raise UpdateFailed(str(err)) from err
    if not groups:
        raise UpdateFailed(f"Джерело {url} не повернуло жодної групи")
    return groups


def effective_notify_language(hass: HomeAssistant, setting: str) -> str:
    """Мова тексту сповіщень за налаштуванням мови.

    Ручна (uk/en) — як є; «auto» — за мовою інтерфейсу HA.
    Невідома мова інтерфейсу (не uk/en) — англійська.
    """
    setting = str(setting or "").lower()
    if setting in (NOTIFY_LANG_UK, NOTIFY_LANG_EN):
        return setting
    ui = str(getattr(hass.config, "language", "") or "").lower()
    if ui in (NOTIFY_LANG_UK, NOTIFY_LANG_EN):
        return ui
    return NOTIFY_LANG_EN


def notify_language(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """Мова тексту сповіщень: ручна (uk/en) або за мовою інтерфейсу HA."""
    manual = str(get_config_value(entry, CONF_NOTIFY_LANGUAGE, NOTIFY_LANG_AUTO) or "")
    return effective_notify_language(hass, manual)


def test_notify_message(language: str) -> str:
    """Текст тестового сповіщення з кроку сповіщень."""
    if language == NOTIFY_LANG_EN:
        return "Test notification: the outage clock is working."
    return "Тестове сповіщення: годинник відключень працює."


def notify_call_data(service: str, message: str, click_path: str) -> dict:
    """Дані виклику служби notify.* для сповіщення.

    Для застосунку і непорожнього шляху вкладки — data з url
    (iOS) і clickAction (Android): натискання на сповіщення
    відкриває цю вкладку замість головної сторінки.
    Telegram такого не вміє — йому тільки текст.
    """
    data: dict[str, Any] = {"message": message}
    path = str(click_path or "").strip()
    if path and service.startswith("notify.mobile_app_"):
        data["data"] = {"url": path, "clickAction": path}
    return data


async def async_send_notification(
    hass: HomeAssistant,
    service: str,
    message: str,
    click_path: str = "",
    *,
    blocking: bool = False,
) -> None:
    """Надіслати сповіщення через службу або сутність notify.*.

    Застосунок — служба notify.mobile_app_*; Telegram у
    HA 2026.11 — сутність notify.* на кожен дозволений чат,
    надсилання через notify.send_message з entity_id (служби
    notify.telegram більше нема). Якщо збережене значення —
    справжня служба, викликаємо її напряму; інакше вважаємо
    його entity_id сутності notify.
    """
    domain, name = service.split(".", 1)
    if hass.services.has_service(domain, name):
        await hass.services.async_call(
            domain,
            name,
            notify_call_data(service, message, click_path),
            blocking=blocking,
        )
        return
    await hass.services.async_call(
        "notify",
        "send_message",
        {"entity_id": service, "message": message},
        blocking=blocking,
    )


async def async_send_test_notification(
    hass: HomeAssistant,
    service: str,
    language_setting: str,
    click_path: str = "",
) -> None:
    """Надіслати тестове сповіщення через службу notify.*.

    service — повне ім'я («notify.telegram»); language_setting —
    значення поля мови з форми («auto»/«uk»/«en»); click_path —
    шлях вкладки з годинником (тільки застосунок), щоб тест
    теж відкривав її при натисканні.
    Помилка служби (немає служби, не надіслалося) — винятком
    назовні, щоб форма показала помилку і не збереглася.
    """
    message = test_notify_message(
        effective_notify_language(hass, language_setting)
    )
    # blocking=True: помилка служби має дійти сюди винятком,
    # інакше тест мовчки «пройде», а помилка лише запишеться в лог.
    await async_send_notification(
        hass, service, message, click_path, blocking=True
    )


# Слова статусів у тексті сповіщень. У даних (diff/appeared)
# статуси лишаються кодами — це дані для автоматизацій;
# переклад робиться тільки при формуванні тексту.
_NOTIFY_STATUS_WORDS = {
    NOTIFY_LANG_UK: {
        "available": "є світло",
        "confirmed_disconnection": "відключення",
        "possible_disconnection": "можливе відключення",
    },
    NOTIFY_LANG_EN: {
        "available": "power on",
        "confirmed_disconnection": "outage",
        "possible_disconnection": "possible outage",
    },
}


def format_notify_message(
    diff: list[dict], appeared: list[dict], language: str = NOTIFY_LANG_UK
) -> str:
    """Текст сповіщення — той самий, що в блюпринті notify.yaml.

    «Зміни розкладу (label): період: старе → нове, ...» і
    «Зʼявився графік на завтра (label): відключення ...».
    Статуси — словами («є світло», «відключення»,
    «можливе відключення»), а не кодами: заголовок був
    українською, а статуси лишалися англійськими кодами.
    Апостроф у «Зʼявився» — U+02BC, як у блюпринті.
    """
    lang = language if language in (NOTIFY_LANG_UK, NOTIFY_LANG_EN) else NOTIFY_LANG_UK
    words = _NOTIFY_STATUS_WORDS[lang]
    if lang == NOTIFY_LANG_EN:
        changed_head = "Schedule changes"
        appeared_head = "Tomorrow's schedule is out"
        outages_word = "outages"
    else:
        changed_head = "Зміни розкладу"
        appeared_head = "З\u02bcявився графік на завтра"
        outages_word = "відключення"
    lines: list[str] = []
    for group in diff or []:
        parts = [
            f"{ch['period']}: {words.get(ch['old'], ch['old'])} → "
            f"{words.get(ch['new'], ch['new'])}"
            for ch in group.get("changes", [])
        ]
        if parts:
            lines.append(f"{changed_head} ({group.get('label')}): " + ", ".join(parts))
    for day in appeared or []:
        parts = [iv["period"] for iv in day.get("intervals", [])]
        if parts:
            lines.append(
                f"{appeared_head} "
                f"({day.get('label')}): {outages_word} " + ", ".join(parts)
            )
    return "\n".join(lines)


class HaPowerOutageClockCoordinator(DataUpdateCoordinator[dict]):
    """Координатор розкладу відключень для однієї черги/групи."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Ініціалізувати координатор."""
        self.entry = entry
        scan_interval = int(
            get_config_value(entry, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            or DEFAULT_SCAN_INTERVAL
        )
        super().__init__(
            hass,
            _LOGGER,
            name="Power Outage Clock",
            update_interval=timedelta(minutes=scan_interval),
        )
        self._prev_days: list[dict] = []
        self._slivers: dict = {"today": [], "tomorrow": []}
        self._slivers_date: str | None = None
        # Півгодини попереднього опитування — для смужок: список має
        # містити тільки ПОПЕРЕДНІ стани, тож зміну ловимо порівнянням
        # з попередніми halves, а не зі списком смужок.
        self._prev_halves: dict | None = None
        # Останні відправлені сповіщення — щоб не слати той самий
        # diff/appeared на кожному опитуванні. Після рестарту HA
        # порожні: перше оновлення diff/appeared не дає, тож нічого
        # не піде.
        self._last_notified_diff: list[dict] | None = None
        self._last_notified_appeared: list[dict] | None = None

    def _settings(self) -> tuple[str, str, str, str]:
        """(область, група, URL, формат) з налаштувань запису."""
        region = str(get_config_value(self.entry, CONF_REGION, "kyiv"))
        group = str(get_config_value(self.entry, CONF_GROUP, "1.1"))
        use_custom = bool(
            get_config_value(self.entry, CONF_USE_CUSTOM_SOURCE, False)
        )
        custom_url = str(get_config_value(self.entry, CONF_CUSTOM_URL, "") or "")
        custom_format = str(
            get_config_value(self.entry, CONF_CUSTOM_FORMAT, FORMAT_GPV)
        )
        url, fmt = resolve_source(region, use_custom, custom_url, custom_format)
        return region, group, url, fmt

    async def _async_update_data(self) -> dict:
        """Опитати джерело і зібрати дані для сенсора."""
        region, group, url, fmt = self._settings()
        parsed = await async_fetch_schedule(self.hass, url, fmt, group)
        last_update_dt = parsed.get("last_update_dt")
        if isinstance(last_update_dt, datetime):
            if dt_util.now(KYIV) - last_update_dt > STALE_AFTER:
                raise UpdateFailed(
                    f"Дані джерела застарілі: {parsed.get('last_update')}"
                )
        days = parsed["days"]
        today_label = days[0]["date"] if days else None
        if self._slivers_date is not None and today_label != self._slivers_date:
            # Настав новий день — історія смужок починається заново.
            self._slivers = {"today": [], "tomorrow": []}
            self._prev_halves = None
        self._slivers = update_slivers(
            self._slivers,
            self._prev_halves["today"] if self._prev_halves else None,
            self._prev_halves["tomorrow"] if self._prev_halves else None,
            parsed["halves"]["today"],
            parsed["halves"]["tomorrow"],
        )
        self._prev_halves = parsed["halves"]
        self._slivers_date = today_label
        data = {
            **parsed,
            "region": region,
            "stats": stats_for_days(days),
            "diff": compute_diff(self._prev_days, days),
            "appeared": compute_appeared(self._prev_days, days),
            "slivers": self._slivers,
        }
        self._prev_days = days
        await self._async_maybe_notify(data["diff"], data["appeared"])
        return data

    async def _async_maybe_notify(
        self, diff: list[dict], appeared: list[dict]
    ) -> None:
        """Надіслати сповіщення про зміну розкладу, якщо є що сказати.

        Тільки коли сповіщення увімкнено в налаштуваннях запису
        і diff/appeared змінилися відносно останніх відправлених.
        Помилка служби не валить оновлення і не позначає
        сповіщення відправленим — наступне опитування спробує знову.
        """
        if not diff and not appeared:
            return
        if not bool(
            get_config_value(self.entry, CONF_NOTIFY_ENABLED, False)
        ):
            return
        if (
            diff == self._last_notified_diff
            and appeared == self._last_notified_appeared
        ):
            return
        message = format_notify_message(
            diff, appeared, notify_language(self.hass, self.entry)
        )
        if not message:
            return
        attempted = False
        failed = False
        click_path = str(
            get_config_value(self.entry, CONF_NOTIFY_CLICK_PATH, "") or ""
        )
        for key in (CONF_NOTIFY_TELEGRAM, CONF_NOTIFY_MOBILE_APP):
            service = str(
                get_config_value(self.entry, key, "") or ""
            ).strip()
            if not service or "." not in service:
                continue
            attempted = True
            try:
                await async_send_notification(
                    self.hass, service, message, click_path
                )
            except Exception as err:  # noqa: BLE001
                failed = True
                _LOGGER.warning(
                    "Не вдалося надіслати сповіщення через %s: %s",
                    service,
                    err,
                )
        if attempted and failed:
            return
        self._last_notified_diff = copy.deepcopy(diff)
        self._last_notified_appeared = copy.deepcopy(appeared)
