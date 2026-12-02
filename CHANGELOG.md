# Changelog

## v0.1.1 — 2026-12-02

- Виправлено завантаження інтеграції («Invalid handler specified»):
  `frontend/__init__.py` імпортував `from .const` замість `from ..const`;
  OptionsFlow — `self._config_entry` замість `self.config_entry` (HA 2026.11).
- При невдалій перевірці джерела справжня причина тепер пишеться
  в журнал Home Assistant.
- Тексти майстра налаштування і README переписано простіше:
  без згадок ha-svitlo-yeah і без слів про сенсори у вступі;
  скріншот годинника — після першого речення, по центру.

## v0.1.0 — 2026-12-02

Перша робоча версія — Python custom integration замість YAML-пакета.

- Один сенсор `sensor.power_outage_schedule` (замість `sensor.voe_api`):
  розклад на сьогодні і завтра, черга, джерело, час оновлення, статистика,
  смужки історії змін (`slivers`), `diff` і `appeared`.
- Налаштування через інтерфейс (config flow): область зі списку 19
  (пакет сам підставляє публічне джерело), черга/група, інтервал
  опитування, опційно своє джерело (GPV або Yasno); reconfigure
  і options flow — без перевстановлення. Перевірка налаштування
  одразу ходить в джерело (невідома група або недоступне джерело —
  помилка у формі).
- Два розбірники на чистому Python: GPV (Baskerville42, yaroslav2901,
  vn-progr) і Yasno (Київ, Дніпро) — звичайний GET, без ключа
  і авторизації. Семантика first/second підтверджена: `first` —
  нема світла перші 30 хв години, `second` — другі 30 хв.
- Встановлення через магазин: `hacs.json`, категорія Integration.
  Картка живе всередині інтеграції
  (`custom_components/power_outage_clock/frontend/`) і реєструється
  в Lovelace сама — другий репозиторій не потрібен. Ручне
  встановлення — тільки запасний шлях.
- Картка-годинник `power-outage-schedule-clock-card.js` — тільки режим
  entity, застарілий режим прямого запиту до сервера прибрано,
  додано `window.customCards.push` (видима в діалозі додавання картки).
- Сповіщення про зміну графіка і про графік на завтра — в Telegram
  і пушем у застосунок Home Assistant: блюпринт
  `blueprints/automation/power_outage_clock/notify.yaml` і приклади
  `examples/notify-automations.yaml`; бінарний сенсор
  «Електропостачання» — `examples/electricity-binary-sensor.yaml`.
- e-svitlo в пакеті нема (особистий кабінет, пакет для всіх).
- Календарів нема.
