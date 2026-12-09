"""Розбірники розкладів відключень: GPV-JSON і Yasno API.

Чистий Python, без залежностей від Home Assistant, — щоб розбірники
можна було тестувати окремо (див. tests/test_parsers.py).

Семантика GPV, підтверджена двома незалежними місцями:
- vn-progr, scripts/parser.py (intervals_to_slots): початок о :30 і
  пізніше -> "second", кінець о :30 і раніше -> "first";
- живий приклад 02.12.2026, Вінниця 3.2: "13":"no", "14":"first" дають
  відключення 12:00–13:30, "7":"no", "8":"no" — 06:00–08:00.
Отже: "first" — нема світла перші 30 хв години, "second" — другі 30 хв.
Ключ години "N" — це година N-1 (тобто "1" — 00:00–01:00, "14" — 13:00–14:00).

Формат результату parse_* — словник:
  group, source ("gpv-github" або "yasno"), last_update ("ДД.ММ.РРРР ГГ:ХХ"),
  last_update_dt (datetime у Europe/Kyiv або None), tomorrow_known (bool),
  today_ts (мітка опівночі сьогодні за Києвом), days (список днів),
  halves {"today": рядок з 48 символів, "tomorrow": ...}.
  Символи півгодин: "1" — світло є, "0" — відключення, "?" — можливе.
  День: {"date": "ср 02.12", "type": "current"|"other",
         "schedule": [{"hour": "06-07", "status": ..., "period": ...}, ...]}.
  period — "ГГ:ХХ–ГГ:ХХ" з en-dash, або None, коли світло є всю годину.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
WEEKDAYS_UA = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]

STATUS_AVAILABLE = "available"
STATUS_CONFIRMED = "confirmed_disconnection"
STATUS_POSSIBLE = "possible_disconnection"

MAX_SLIVERS_TODAY = 6
MAX_SLIVERS_TOMORROW = 10

# GPV-статус години -> (перша півгодина, друга півгодина).
GPV_HALF_MAP = {
    "yes": ("1", "1"),
    "no": ("0", "0"),
    "first": ("0", "1"),
    "second": ("1", "0"),
    "maybe": ("?", "?"),
    "mfirst": ("?", "1"),
    "msecond": ("1", "?"),
}

_HALF_STATE = {"1": "on", "0": "off", "?": "maybe"}


def kyiv_now(now: datetime | None = None) -> datetime:
    """Поточний час у Europe/Kyiv (now — для тестів)."""
    if now is None:
        return datetime.now(KYIV)
    return now.astimezone(KYIV)


def kyiv_midnight_ts(moment: datetime) -> int:
    """Мітка опівночі дня moment за Києвом."""
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp())


def day_label(ts: int) -> str:
    """Підпис дня: 'ср 02.12'."""
    dt = datetime.fromtimestamp(ts, tz=KYIV)
    return f"{WEEKDAYS_UA[dt.weekday()]} {dt.strftime('%d.%m')}"


def _slot_from_halves(a: str, b: str, hour: int) -> dict:
    """Один годинний слот з двох півгодинних символів."""
    hour_label = f"{hour:02d}-{hour + 1:02d}"
    end = f"{(hour + 1) % 24:02d}:00"
    if a == "1" and b == "1":
        return {"hour": hour_label, "status": STATUS_AVAILABLE, "period": None}
    if a == "0" and b == "0":
        return {
            "hour": hour_label,
            "status": STATUS_CONFIRMED,
            "period": f"{hour:02d}:00–{end}",
        }
    if a == "0" and b == "1":
        return {
            "hour": hour_label,
            "status": STATUS_CONFIRMED,
            "period": f"{hour:02d}:00–{hour:02d}:30",
        }
    if a == "1" and b == "0":
        return {
            "hour": hour_label,
            "status": STATUS_CONFIRMED,
            "period": f"{hour:02d}:30–{end}",
        }
    if a == "?" and b == "?":
        return {
            "hour": hour_label,
            "status": STATUS_POSSIBLE,
            "period": f"{hour:02d}:00–{end}",
        }
    if a == "?":
        return {
            "hour": hour_label,
            "status": STATUS_POSSIBLE,
            "period": f"{hour:02d}:00–{hour:02d}:30",
        }
    return {
        "hour": hour_label,
        "status": STATUS_POSSIBLE,
        "period": f"{hour:02d}:30–{end}",
    }


def _days_from_halves(
    halves_today: str, halves_tomorrow: str, today_ts: int, tomorrow_known: bool
) -> list[dict]:
    """Список днів з півгодинних рядків.

    Завтра включається, тільки коли там є хоч один не-зелений слот
    або воно відоме (tomorrow_known). Суцільні "yes" на завтра до
    вечірньої публікації означають «ще не опубліковано», а не світло.
    """
    days = []
    for offset, halves in enumerate((halves_today, halves_tomorrow)):
        if offset == 1 and not tomorrow_known and set(halves) == {"1"}:
            continue
        ts = today_ts + offset * 86400
        schedule = [
            _slot_from_halves(halves[2 * h], halves[2 * h + 1], h)
            for h in range(24)
        ]
        days.append(
            {
                "date": day_label(ts),
                "type": "current" if offset == 0 else "other",
                "schedule": schedule,
            }
        )
    return days


def stats_for_days(days: list[dict]) -> list[dict]:
    """Статистика по днях: кількість годинних слотів кожного статусу.

    Півгодина рахується як 1 слот.
    """
    out = []
    for day in days:
        out.append(
            {
                "date": day["date"],
                "confirmed": sum(
                    1
                    for s in day["schedule"]
                    if s["status"] == STATUS_CONFIRMED
                ),
                "possible": sum(
                    1
                    for s in day["schedule"]
                    if s["status"] == STATUS_POSSIBLE
                ),
                "available": sum(
                    1
                    for s in day["schedule"]
                    if s["status"] == STATUS_AVAILABLE
                ),
            }
        )
    return out


def off_intervals(day: dict) -> list[tuple[int, int]]:
    """Інтервали підтверджених відключень дня як (початок, кінець) у хв."""
    out: list[tuple[int, int]] = []
    for slot in day["schedule"]:
        if slot["status"] != STATUS_CONFIRMED or not slot["period"]:
            continue
        start, end = slot["period"].split("–")
        sh, sm = (int(x) for x in start.split(":"))
        eh, em = (int(x) for x in end.split(":"))
        s_min, e_min = sh * 60 + sm, eh * 60 + em
        if e_min <= s_min:
            e_min += 1440
        if out and out[-1][1] == s_min:
            out[-1] = (out[-1][0], e_min)
        else:
            out.append((s_min, e_min))
    return out


def _parse_last_update(text: str) -> datetime | None:
    """'ДД.ММ.РРРР ГГ:ХХ' -> datetime у Europe/Kyiv."""
    if not text:
        return None
    try:
        return datetime.strptime(text, "%d.%m.%Y %H:%M").replace(tzinfo=KYIV)
    except ValueError:
        return None


def parse_gpv(doc: dict, group: str, now: datetime | None = None) -> dict:
    """Розібрати GPV-JSON (Baskerville42, yaroslav2901, vn-progr)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("fact"), dict):
        raise ValueError("not a GPV document: no 'fact' object")
    fact = doc["fact"]
    data = fact.get("data")
    if not isinstance(data, dict):
        # "data": [] — графік ще не опубліковано, всі черги «зелені».
        data = {}
    moment = kyiv_now(now)
    today_ts = fact.get("today") or kyiv_midnight_ts(moment)
    today_ts = int(today_ts)
    group_key = f"GPV{group}"

    # Чи є група в джерелі взагалі (fact або preset) — для перевірки
    # налаштування: невідома група — помилка, а не тихе all-green.
    listed = set()
    for day_obj in data.values():
        if isinstance(day_obj, dict):
            listed.update(day_obj)
    preset = doc.get("preset") or {}
    if isinstance(preset, dict):
        sch_names = preset.get("sch_names") or {}
        if isinstance(sch_names, dict):
            listed.update(sch_names)
    if listed and group_key not in listed:
        raise ValueError(f"group {group} not listed in source")

    halves = {}
    for offset in (0, 1):
        day_obj = data.get(str(today_ts + offset * 86400)) or {}
        slots = day_obj.get(group_key) or {}
        chars = []
        for hour in range(1, 25):
            chars.extend(GPV_HALF_MAP.get(slots.get(str(hour), "yes"), ("1", "1")))
        halves[offset] = "".join(chars)

    tomorrow_obj = data.get(str(today_ts + 86400)) or {}
    tomorrow_known = (moment.hour, moment.minute) >= (23, 30) or any(
        value != "yes"
        for day_slots in tomorrow_obj.values()
        if isinstance(day_slots, dict)
        for value in day_slots.values()
    )
    days = _days_from_halves(halves[0], halves[1], today_ts, tomorrow_known)
    last_update = fact.get("update") or ""
    return {
        "group": group,
        "source": "gpv-github",
        "last_update": last_update,
        "last_update_dt": _parse_last_update(last_update),
        "tomorrow_known": tomorrow_known,
        "today_ts": today_ts,
        "days": days,
        "halves": {"today": halves[0], "tomorrow": halves[1]},
    }


def _yasno_halves(day: dict, *, is_today: bool) -> str:
    """Слоти Yasno (хвилини від початку доби) -> 48 півгодин."""
    slots = day.get("slots") or []
    status = day.get("status")
    if status == "EmergencyShutdowns":
        # Аварійні відключення: планового графіка нема, і у відповіді
        # слотів взагалі нема (перевірено живцем 02.12.2026: Київ,
        # статус EmergencyShutdowns, слотів нема, updatedOn 09:44).
        # День невідомий ("?" * 48), а не «світло весь день» — інакше
        # годинник бреше «ВІДКЛЮЧЕНЬ НЕ ЗАПЛАНОВАНО».
        return "?" * 48
    if not slots:
        # Слотів нема, але це не аварія. Завтра зі статусом
        # WaitingForSchedule — графік ще не опубліковано: "1" * 48,
        # щоб _days_from_halves пропустив день, як раніше.
        # Сьогодні без слотів — день невідомий.
        if not is_today and status == "WaitingForSchedule":
            return "1" * 48
        return "?" * 48
    chars = []
    for i in range(48):
        m0, m1 = i * 30, i * 30 + 30
        value = "1"
        for slot in slots:
            if not isinstance(slot, dict):
                continue
            start = slot.get("start")
            end = slot.get("end")
            if start is None or end is None:
                continue
            if start < m1 and end > m0:
                slot_type = slot.get("type")
                if slot_type == "Definite":
                    value = "0"
                elif slot_type == "NotPlanned":
                    value = "1"
                else:
                    # Probable та інші — можливе відключення.
                    value = "?"
        chars.append(value)
    return "".join(chars)


def parse_yasno(doc: dict, group: str, now: datetime | None = None) -> dict:
    """Розібрати відповідь Yasno API (Київ, Дніпро)."""
    if not isinstance(doc, dict) or group not in doc:
        raise ValueError(f"group {group} not listed in Yasno response")
    entry = doc[group]
    if not isinstance(entry, dict):
        raise ValueError("unexpected Yasno response format")
    today = entry.get("today") or {}
    tomorrow = entry.get("tomorrow") or {}
    try:
        today_ts = int(
            datetime.fromisoformat(today["date"]).astimezone(KYIV).timestamp()
        )
    except (KeyError, ValueError):
        today_ts = kyiv_midnight_ts(kyiv_now(now))
    updated = entry.get("updatedOn") or ""
    last_update_dt = None
    last_update = ""
    if updated:
        try:
            last_update_dt = datetime.fromisoformat(updated).astimezone(KYIV)
            last_update = last_update_dt.strftime("%d.%m.%Y %H:%M")
        except ValueError:
            last_update = ""
    tomorrow_status = tomorrow.get("status")
    today_halves = _yasno_halves(today, is_today=True)
    tomorrow_halves = _yasno_halves(tomorrow, is_today=False)
    tomorrow_known = tomorrow_status == "ScheduleApplies" or "0" in tomorrow_halves
    # EmergencyShutdowns / WaitingForSchedule: планового графіка нема,
    # завтра не вважається відомим — інакше був би фейковий all-green.
    days = _days_from_halves(
        today_halves, tomorrow_halves, today_ts, tomorrow_known
    )
    return {
        "group": group,
        "source": "yasno",
        "last_update": last_update,
        "last_update_dt": last_update_dt,
        "tomorrow_known": tomorrow_known,
        "today_ts": today_ts,
        "days": days,
        "halves": {"today": today_halves, "tomorrow": tomorrow_halves},
        # Статус дня від Yasno (ScheduleApplies / WaitingForSchedule /
        # EmergencyShutdowns) — картка показує аварійний режим окремо.
        "day_status": {
            "today": today.get("status"),
            "tomorrow": tomorrow.get("status"),
        },
    }


def _slot_period(slot: dict) -> str:
    """Період слота для diff: 'ГГ:ХХ–ГГ:ХХ'."""
    if slot.get("period"):
        return slot["period"]
    start, end = slot["hour"].split("-")
    return f"{start}:00–{end}:00"


def compute_diff(old_days: list[dict], new_days: list[dict]) -> list[dict]:
    """Зміни нового розкладу проти попереднього.

    Поява відключень на завтра сюди не входить — вона йде в appeared.
    """
    out: list[dict] = []
    if not old_days:
        return out
    old_by_date = {d["date"]: d for d in old_days}
    for day in new_days:
        old = old_by_date.get(day["date"])
        old_has = bool(
            old
            and any(s["status"] != STATUS_AVAILABLE for s in old["schedule"])
        )
        new_has = any(s["status"] != STATUS_AVAILABLE for s in day["schedule"])
        if day["type"] == "other" and not old_has and new_has:
            continue
        changes = []
        old_schedule = old["schedule"] if old else []
        old_by_hour = {s["hour"]: s for s in old_schedule}
        for slot in day["schedule"]:
            old_slot = old_by_hour.get(slot["hour"])
            old_status = old_slot["status"] if old_slot else STATUS_AVAILABLE
            old_period = old_slot["period"] if old_slot else None
            if old_status != slot["status"] or old_period != slot["period"]:
                if slot["status"] != STATUS_AVAILABLE:
                    disp = _slot_period(slot)
                elif old_status != STATUS_AVAILABLE:
                    disp = old_period or _slot_period(slot)
                else:
                    disp = _slot_period(slot)
                changes.append(
                    {"period": disp, "old": old_status, "new": slot["status"]}
                )
        if changes:
            out.append({"label": day["date"], "changes": changes})
    new_dates = {d["date"] for d in new_days}
    for old in old_days:
        if old["date"] in new_dates:
            continue
        changes = [
            {
                "period": _slot_period(slot),
                "old": slot["status"],
                "new": STATUS_AVAILABLE,
            }
            for slot in old["schedule"]
            if slot["status"] != STATUS_AVAILABLE
        ]
        if changes:
            out.append({"label": old["date"], "changes": changes})
    return out


def _merged_intervals(day: dict) -> list[dict]:
    """Інтервали відключень дня, злиті по сусідніх слотах."""
    items: list[dict] = []
    current: dict | None = None
    for slot in day["schedule"]:
        if slot["status"] == STATUS_AVAILABLE or not slot["period"]:
            continue
        start, end = slot["period"].split("–")
        if (
            current is not None
            and current["status"] == slot["status"]
            and current["end"] == start
        ):
            current["end"] = end
        else:
            if current is not None:
                items.append(current)
            current = {"status": slot["status"], "start": start, "end": end}
    if current is not None:
        items.append(current)
    return [
        {"period": f"{item['start']}–{item['end']}", "status": item["status"]}
        for item in items
    ]


def compute_appeared(old_days: list[dict], new_days: list[dict]) -> list[dict]:
    """Поява відключень на завтра, яких учора (в попередніх даних) не було."""
    out: list[dict] = []
    if not old_days:
        return out
    old_by_date = {d["date"]: d for d in old_days}
    for day in new_days:
        if day["type"] != "other":
            continue
        old = old_by_date.get(day["date"])
        old_has = bool(
            old
            and any(s["status"] != STATUS_AVAILABLE for s in old["schedule"])
        )
        new_has = any(s["status"] != STATUS_AVAILABLE for s in day["schedule"])
        if not old_has and new_has:
            out.append(
                {
                    "label": day["date"],
                    "tomorrow": True,
                    "intervals": _merged_intervals(day),
                }
            )
    return out


def update_slivers(
    prev_slivers: dict | None,
    prev_halves_today: str | None,
    prev_halves_tomorrow: str | None,
    halves_today: str,
    halves_tomorrow: str,
) -> dict:
    """Смужки історії змін: по одному списку на кожну півгодину.

    Список — ТІЛЬКИ попередні стани слота (найсвіжіший першим);
    поточний стан у список НЕ входить. Картка малює кожен шар
    зі зсувом +4 одиниці назовні (сьогодні) / всередину (завтра),
    тож шар із поточним станом невидимо роздував би сектор рівно
    на ширину смужки (баг до v0.3.5: кожен сектор здавався більшим,
    хоча смужки нібито не було видно). На першому прогоні історії
    нема — усі списки порожні. Коли слот змінюється, його попередній
    стан стає найсвіжішим шаром. Сьогодні — макс. 6 шарів,
    завтра — макс. 10, як чекає картка.
    """
    prev = prev_slivers if isinstance(prev_slivers, dict) else {}
    result: dict[str, list] = {}
    for key, prev_halves, halves, cap in (
        ("today", prev_halves_today, halves_today, MAX_SLIVERS_TODAY),
        ("tomorrow", prev_halves_tomorrow, halves_tomorrow, MAX_SLIVERS_TOMORROW),
    ):
        prev_day = prev.get(key) or []
        items: list[list[str]] = []
        if len(halves) != 48 or not prev_halves or len(prev_halves) != 48:
            items = [[] for _ in range(48)]
        else:
            for i in range(48):
                current = _HALF_STATE[halves[i]]
                prev_state = _HALF_STATE[prev_halves[i]]
                hist = (
                    prev_day[i]
                    if len(prev_day) > i and isinstance(prev_day[i], list)
                    else []
                )
                if prev_state != current:
                    items.append([prev_state, *hist[: cap - 1]])
                else:
                    items.append(hist)
        result[key] = items
    return result
