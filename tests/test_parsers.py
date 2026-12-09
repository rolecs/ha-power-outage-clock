#!/usr/bin/env python3
"""Тести розбірників ha_power_outage_clock (чистий Python, без Home Assistant).

Прогоняють parsers.py і const.py на реальних зразках JSON
(tests/samples/):
- gpv-vinnytsia.json — обрізаний ЖИВИЙ JSON vn-progr за 02.12.2026
  (fact.update «02.12.2026 14:42», today 1796162400): GPV3.2 сьогодні —
  відключення 06:00–08:00, 12:00–13:30, 16:00–20:00; завтра — всі yes.
- yasno-dnipro.json — ЖИВИЙ JSON Yasno Дніпро DnEM (regions/3/dsos/301)
  за 02.12.2026, групи 1.1 і 3.1. Група 1.1 сьогодні: Definite
  07:00–10:30 і 16:00–19:30; завтра — WaitingForSchedule.
- yasno-kyiv-emergency.json — ЖИВИЙ JSON Yasno Київ (regions/25/dsos/902)
  за 02.12.2026, обрізано до груп 1.1/2.1/3.1: сьогодні і завтра —
  статус EmergencyShutdowns, слотів нема взагалі (updatedOn 09:44).

Запуск: python3 tests/test_parsers.py   (з кореня репозиторія)
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "custom_components" / "ha_power_outage_clock"))

from const import (  # noqa: E402
    INTEGRATION_VERSION,
    REGIONS,
    resolve_source,
    region_source,
)
from parsers import (  # noqa: E402
    KYIV,
    compute_appeared,
    compute_diff,
    off_intervals,
    parse_gpv,
    parse_yasno,
    stats_for_days,
    update_slivers,
)

SAMPLES = ROOT / "tests" / "samples"
FAILURES = []


def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def load(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def test_const():
    check("const: 19 областей", len(REGIONS) == 19, f"len={len(REGIONS)}")
    url, fmt = region_source("vinnytsia")
    check(
        "const: Вінниця — тільки vn-progr",
        url == "https://raw.githubusercontent.com/vn-progr/gpv-voe-vinnytsia/main/data/Vinnytsiaoblenerho.json"
        and fmt == "gpv",
        url,
    )
    url, fmt = region_source("kyiv")
    check("const: Київ — Yasno", fmt == "yasno" and "app.yasno.ua" in url, url)
    check(
        "const: своє джерело перебиває область",
        resolve_source("vinnytsia", True, "https://example.invalid/s.json", "yasno")
        == ("https://example.invalid/s.json", "yasno"),
    )
    check(
        "const: без свого джерела — публічне",
        resolve_source("vinnytsia", False, "", "gpv")[0].endswith(
            "Vinnytsiaoblenerho.json"
        ),
    )
    manifest_version = json.loads(
        (ROOT / "custom_components" / "ha_power_outage_clock" / "manifest.json")
        .read_text(encoding="utf-8")
    )["version"]
    check(
        "const: версія з manifest.json",
        INTEGRATION_VERSION == manifest_version,
        f"const={INTEGRATION_VERSION} manifest={manifest_version}",
    )


def test_gpv():
    doc = load("gpv-vinnytsia.json")
    now = datetime(2026, 12, 2, 15, 0, tzinfo=KYIV)
    parsed = parse_gpv(doc, "3.2", now=now)
    days = parsed["days"]
    check("gpv: група/джерело", parsed["group"] == "3.2" and parsed["source"] == "gpv-github")
    check("gpv: lastUpdate", parsed["last_update"] == "02.12.2026 14:42", parsed["last_update"])
    check("gpv: завтра невідоме (всі yes, до 23:30)", parsed["tomorrow_known"] is False)
    check("gpv: тільки сьогодні в days", len(days) == 1 and days[0]["type"] == "current")
    check(
        "gpv: інтервали сьогодні 06:00–08:00, 12:00–13:30, 16:00–20:00",
        off_intervals(days[0]) == [(360, 480), (720, 810), (960, 1200)],
        str(off_intervals(days[0])),
    )
    check(
        "gpv: stats сьогодні [ср 02.12, 8/16/0]",
        stats_for_days(days) == [
            {"date": "ср 02.12", "confirmed": 8, "possible": 0, "available": 16}
        ],
        repr(stats_for_days(days)),
    )
    # Перший прогін: історії нема — смужок ніде немає, сектори
    # справжнього розміру (шар із поточним станом роздував би
    # кожен сектор на 4 одиниці — баг до v0.3.5).
    slivers = update_slivers(None, None, None, parsed["halves"]["today"], parsed["halves"]["tomorrow"])
    check(
        "gpv: slivers першого прогону — усі порожні",
        all(h == [] for h in slivers["today"])
        and all(h == [] for h in slivers["tomorrow"]),
        repr(slivers["today"][12:28]),
    )
    return parsed, slivers


def test_gpv_second_run(prev=None, prev_slivers=None):
    # Другий прогін будується на першому. Під pytest аргументів нема —
    # беремо результат першого прогону напряму (фікстур у файлі нема,
    # і pytest падав з помилкою); main() передає їх явно.
    if prev is None:
        prev, prev_slivers = test_gpv()
    doc = load("gpv-vinnytsia.json")
    # Зміна 1: година "14" (13:00–14:00) first -> no (відключення до 14:00).
    doc["fact"]["data"]["1796162400"]["GPV3.2"]["14"] = "no"
    # Зміна 2: завтра з'явилось відключення 09:00–10:00 (ключ "10").
    doc["fact"]["data"]["1796248800"]["GPV3.2"]["10"] = "no"
    now = datetime(2026, 12, 2, 15, 30, tzinfo=KYIV)
    parsed = parse_gpv(doc, "3.2", now=now)
    days = parsed["days"]
    diff = compute_diff(prev["days"], days)
    appeared = compute_appeared(prev["days"], days)
    slivers = update_slivers(
        prev_slivers,
        prev["halves"]["today"],
        prev["halves"]["tomorrow"],
        parsed["halves"]["today"],
        parsed["halves"]["tomorrow"],
    )
    check(
        "gpv-2: інтервали сьогодні 06:00–08:00, 12:00–14:00, 16:00–20:00",
        off_intervals(days[0]) == [(360, 480), (720, 840), (960, 1200)],
        str(off_intervals(days[0])),
    )
    check("gpv-2: завтра відоме (з'явилось відключення)", parsed["tomorrow_known"] is True)
    check(
        "gpv-2: завтра в data.days, інтервал 09:00–10:00",
        len(days) == 2 and off_intervals(days[1]) == [(540, 600)],
        f"days={len(days)}",
    )
    check(
        "gpv-2: appeared містить 09:00–10:00 завтра",
        any(
            a.get("tomorrow") is True
            and any(
                iv.get("period") == "09:00–10:00"
                and iv.get("status") == "confirmed_disconnection"
                for iv in a.get("intervals", [])
            )
            for a in appeared
        ),
        repr(appeared),
    )
    check(
        "gpv-2: diff містить зміну 13:00–14:00 сьогодні",
        any(
            g.get("label") == days[0]["date"]
            and any(
                ch.get("period") == "13:00–14:00"
                and ch.get("old") == "confirmed_disconnection"
                and ch.get("new") == "confirmed_disconnection"
                for ch in g.get("changes", [])
            )
            for g in diff
        ),
        repr(diff),
    )
    # Півгодина 27 (13:30–14:00): було on, стало off -> один шар
    # із ПОПЕРЕДНІМ станом; поточний стан у список не входить.
    check(
        "gpv-2: slivers — змінений слот має 1 шар (попередній стан)",
        slivers["today"][27] == ["on"],
        repr(slivers["today"][27]),
    )
    check(
        "gpv-2: slivers — незмінений слот порожній",
        slivers["today"][12] == [],
        repr(slivers["today"][12]),
    )
    check(
        "gpv-2: slivers — сьогодні <= 6 шарів, завтра <= 10",
        all(len(h) <= 6 for h in slivers["today"])
        and all(len(h) <= 10 for h in slivers["tomorrow"]),
    )
    # Перший прогін: diff/appeared порожні.
    check(
        "gpv: diff/appeared порожні на першому прогоні",
        compute_diff([], prev["days"]) == []
        and compute_appeared([], prev["days"]) == [],
    )


def test_gpv_2330_rule():
    doc = load("gpv-vinnytsia.json")
    now = datetime(2026, 12, 2, 23, 30, tzinfo=KYIV)
    parsed = parse_gpv(doc, "3.2", now=now)
    check(
        "gpv-2330: після 23:30 завтра вважається відомим (all-yes)",
        parsed["tomorrow_known"] is True and len(parsed["days"]) == 2,
        f"tomorrow_known={parsed['tomorrow_known']!r} days={len(parsed['days'])}",
    )
    now = datetime(2026, 12, 2, 23, 29, tzinfo=KYIV)
    parsed = parse_gpv(doc, "3.2", now=now)
    check(
        "gpv-2330: о 23:29 завтра ще невідоме (all-yes)",
        parsed["tomorrow_known"] is False and len(parsed["days"]) == 1,
        f"tomorrow_known={parsed['tomorrow_known']!r} days={len(parsed['days'])}",
    )


def test_yasno():
    doc = load("yasno-dnipro.json")
    now = datetime(2026, 12, 2, 15, 0, tzinfo=KYIV)
    parsed = parse_yasno(doc, "1.1", now=now)
    days = parsed["days"]
    check("yasno: група/джерело", parsed["group"] == "1.1" and parsed["source"] == "yasno")
    check("yasno: lastUpdate", parsed["last_update"] == "02.12.2026 14:45", parsed["last_update"])
    check(
        "yasno: інтервали сьогодні 07:00–10:30, 16:00–19:30",
        off_intervals(days[0]) == [(420, 630), (960, 1170)],
        str(off_intervals(days[0])),
    )
    check(
        "yasno: stats сьогодні [ср 02.12, 8/16/0]",
        stats_for_days(days) == [
            {"date": "ср 02.12", "confirmed": 8, "possible": 0, "available": 16}
        ],
        repr(stats_for_days(days)),
    )
    check("yasno: завтра невідоме (WaitingForSchedule)", parsed["tomorrow_known"] is False)
    check("yasno: тільки сьогодні в days", len(days) == 1)
    # Група 3.1 того самого файлу: відключення 00:00–01:30 теж.
    parsed31 = parse_yasno(doc, "3.1", now=now)
    check(
        "yasno: група 3.1 — 00:00–01:30, 07:00–10:30, 16:00–19:30",
        off_intervals(parsed31["days"][0]) == [(0, 90), (420, 630), (960, 1170)],
        str(off_intervals(parsed31["days"][0])),
    )


def test_yasno_emergency():
    """Київ 02.12.2026: EmergencyShutdowns, слотів нема взагалі.

    До виправлення парсер давав усі "1" (available) — годинник
    показував «ВІДКЛЮЧЕНЬ НЕ ЗАПЛАНОВАНО» при аварійних відключеннях.
    Тепер день невідомий ("?"), а day_status несе справжній статус.
    """
    doc = load("yasno-kyiv-emergency.json")
    now = datetime(2026, 12, 2, 19, 45, tzinfo=KYIV)
    for group in ("1.1", "2.1", "3.1"):
        parsed = parse_yasno(doc, group, now=now)
        check(
            f"yasno-emergency: {group} — день невідомий, не available",
            parsed["halves"]["today"] == "?" * 48,
            parsed["halves"]["today"],
        )
        check(
            f"yasno-emergency: {group} — усі 24 години possible, сьогодні і завтра",
            stats_for_days(parsed["days"])
            == [
                {"date": "ср 02.12", "confirmed": 0, "possible": 24, "available": 0},
                {"date": "чт 03.12", "confirmed": 0, "possible": 24, "available": 0},
            ],
            repr(stats_for_days(parsed["days"])),
        )
        check(
            f"yasno-emergency: {group} — day_status EmergencyShutdowns",
            parsed["day_status"]
            == {"today": "EmergencyShutdowns", "tomorrow": "EmergencyShutdowns"},
            repr(parsed["day_status"]),
        )
        check(
            f"yasno-emergency: {group} — lastUpdate 09:44",
            parsed["last_update"] == "02.12.2026 09:44",
            parsed["last_update"],
        )


def test_all_checks_passed():
    """Підсумок для pytest: check() лише накопичує FAILURES."""
    assert not FAILURES, f"не пройшли перевірки: {FAILURES}"


def test_errors():
    gpv = load("gpv-vinnytsia.json")
    yasno = load("yasno-dnipro.json")
    now = datetime(2026, 12, 2, 15, 0, tzinfo=KYIV)
    for name, fn in (
        ("gpv: невідома група", lambda: parse_gpv(gpv, "9.9", now=now)),
        ("gpv: JSON Yasno як GPV", lambda: parse_gpv(yasno, "1.1", now=now)),
        ("yasno: JSON GPV як Yasno", lambda: parse_yasno(gpv, "3.2", now=now)),
        ("yasno: невідома група", lambda: parse_yasno(yasno, "9.9", now=now)),
    ):
        try:
            fn()
            check(name, False, "помилки не було")
        except ValueError as err:
            check(name, True, str(err))
    # Порожній GPV (data: []) — не помилка, а all-green.
    parsed = parse_gpv({"fact": {"data": [], "today": 1796162400, "update": ""}}, "3.2", now=now)
    check(
        "gpv: порожні дані -> світло весь день",
        parsed["days"][0]["schedule"][7]["status"] == "available",
    )


def main():
    test_const()
    prev, prev_slivers = test_gpv()
    test_gpv_second_run(prev, prev_slivers)
    test_gpv_2330_rule()
    test_yasno()
    test_yasno_emergency()
    test_errors()
    print()
    if FAILURES:
        print(f"FAIL: {len(FAILURES)} перевірок не пройшло: {FAILURES}")
        return 1
    print("OK: усі перевірки пройшли")
    return 0


if __name__ == "__main__":
    sys.exit(main())
