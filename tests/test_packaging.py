#!/usr/bin/env python3
"""Тести пакування: hacs.json, manifest.json і картка.

Перевіряють, що репозиторій прийме магазин (HACS/Marketplace):
- hacs.json і manifest.json — валідний JSON з обов'язковими полями;
- версія в manifest.json збігається з INTEGRATION_VERSION (const.py
  читає її з manifest — URL ресурсу картки ?v=<версія>);
- копія картки в custom_components/.../frontend/ ідентична дзеркалу
  в www/ (HACS для категорії Integration копіює тільки
  custom_components/, www/ — лише для ручного встановлення);
- картка не має api_url/fetch (тільки режим entity) і має
  window.customCards.push (видима в діалозі додавання картки);
- інтеграція має всі файли, потрібні для встановлення.

Запуск: python3 tests/test_packaging.py   (з кореня репозиторія)
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "custom_components" / "ha_power_outage_clock"))

from const import INTEGRATION_VERSION  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    hacs = load_json(ROOT / "hacs.json")
    check("hacs.json: є name", bool(hacs.get("name")), repr(hacs))
    check("hacs.json: content_in_root=false", hacs.get("content_in_root") is False)
    check("hacs.json: homeassistant — мін. версія", bool(hacs.get("homeassistant")))

    manifest = load_json(
        ROOT / "custom_components" / "ha_power_outage_clock" / "manifest.json"
    )
    check("manifest: domain", manifest.get("domain") == "ha_power_outage_clock")
    check("manifest: config_flow=true", manifest.get("config_flow") is True)
    check(
        "manifest: dependencies frontend+http",
        set(manifest.get("dependencies", [])) >= {"frontend", "http"},
        repr(manifest.get("dependencies")),
    )
    check(
        "manifest: version == INTEGRATION_VERSION",
        manifest.get("version") == INTEGRATION_VERSION,
        f"{manifest.get('version')} vs {INTEGRATION_VERSION}",
    )
    check("manifest: iot_class", manifest.get("iot_class") == "cloud_polling")

    comp = ROOT / "custom_components" / "ha_power_outage_clock"
    required = [
        "__init__.py",
        "config_flow.py",
        "coordinator.py",
        "sensor.py",
        "const.py",
        "parsers.py",
        "yasno_address.py",
        "manifest.json",
        "strings.json",
        "frontend/__init__.py",
        "frontend/ha-power-outage-clock.js",
        "translations/en.json",
        "translations/uk.json",
        "brand/icon.png",
        "brand/icon@2x.png",
    ]
    for rel in required:
        check(f"файл: {rel}", (comp / rel).is_file())

    def _png_size(path):
        data = path.read_bytes()
        if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return width, height

    check(
        "brand/icon.png: 256x256",
        _png_size(comp / "brand" / "icon.png") == (256, 256),
    )
    check(
        "brand/icon@2x.png: 512x512",
        _png_size(comp / "brand" / "icon@2x.png") == (512, 512),
    )

    card_frontend = comp / "frontend" / "ha-power-outage-clock.js"
    card_www = ROOT / "www" / "ha-power-outage-clock.js"
    h1 = hashlib.sha256(card_frontend.read_bytes()).hexdigest()
    h2 = hashlib.sha256(card_www.read_bytes()).hexdigest()
    check("картка: копії frontend/ і www/ ідентичні", h1 == h2, f"{h1[:12]} vs {h2[:12]}")
    text = card_frontend.read_text(encoding="utf-8")
    check("картка: без api_url", "api_url" not in text)
    check("картка: без fetch(", "fetch(" not in text)
    check("картка: window.customCards.push", "window.customCards.push" in text)
    check(
        "картка: тип ha-power-outage-clock",
        "type: 'ha-power-outage-clock'" in text,
    )
    check(
        "картка: без старого імені елемента",
        "power-outage-clock-card" not in text,
    )
    check(
        "картка: без старого імені сенсора",
        re.search(r"(?<!ha_)power_outage_schedule", text) is None,
    )
    check(
        "картка: редактор ha-power-outage-clock-editor",
        "ha-power-outage-clock-editor" in text,
    )

    # brand/: тільки дві білі іконки, темного варіанта нема.
    brand_files = sorted(p.name for p in (comp / "brand").iterdir())
    check(
        "brand/: тільки icon.png і icon@2x.png",
        brand_files == ["icon.png", "icon@2x.png"],
        str(brand_files),
    )

    # const.py: ліміт годинників.
    const_text = (comp / "const.py").read_text(encoding="utf-8")
    check("const: MAX_CLOCKS = 10", "MAX_CLOCKS = 10" in const_text)
    check(
        "manifest: версія 0.3.10",
        manifest.get("version") == "0.3.10",
        str(manifest.get("version")),
    )

    # strings.json і переклади — однаковий набір ключів верхнього рівня.
    strings = load_json(comp / "strings.json")
    for lang in ("en", "uk"):
        trans = load_json(comp / "translations" / f"{lang}.json")
        check(
            f"translations/{lang}.json: ключі як у strings.json",
            set(trans) == set(strings),
            f"{set(trans)} vs {set(strings)}",
        )
        check(
            f"translations/{lang}.json: кроки config як у strings.json",
            set(trans.get("config", {}).get("step", {}))
            == set(strings.get("config", {}).get("step", {})),
        )

    print()
    if FAILURES:
        print(f"FAIL: {len(FAILURES)} перевірок не пройшло: {FAILURES}")
        return 1
    print("OK: усі перевірки пройшли")
    return 0


if __name__ == "__main__":
    sys.exit(main())
