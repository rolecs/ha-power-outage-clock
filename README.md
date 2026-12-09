# Годинник відключень для Home Assistant

Інтеграція Home Assistant і картка Lovelace, що показує розклад відключень як годинник: сьогодні і завтра, за чергою/групою або адресою будинку (за адресою тільки Київ та Дніпро), зі сповіщеннями і відстеженням змін розкладу.

Годинник відключень показує, коли буде світло, а коли ні, — круглим
циферблатом: сьогодні — зовнішнє кільце, завтра — внутрішнє, риска
«зараз» рухається щосекунди.

<p align="center">
  <img src="images/power-outage-schedule-clock-card-image.png" alt="Годинник відключень" width="320">
</p>

Джерела розкладу — публічні: GPV-дзеркала на GitHub і публічний
API Yasno. Ключ і авторизація не потрібні — звичайний GET.

Годинник натхненний пакетом
[power-outage-schedule-card](https://github.com/strange-v/power-outage-schedule-card).

> **Оновлення з 0.2.x — BREAKING (v0.3.0):** пакет перейменовано
> (репозиторій — `ha-power-outage-clock`, domain —
> `ha_power_outage_clock`, картка — `ha-power-outage-clock`,
> сенсор — `sensor.ha_power_outage_schedule`). Після оновлення
> видаліть стару інтеграцію і додайте її заново, а в картках
> поміняйте тип на `custom:ha-power-outage-clock` і сутність на
> `sensor.ha_power_outage_schedule`.

## Встановлення (основний шлях — через магазин)

1. У Home Assistant відкрийте **Налаштування → Магазин**
   (`/marketplace/browse`) → **⋮ → Додати з посилання GitHub**
   і вставте посилання на цей репозиторій.
2. Перезапустіть Home Assistant.
3. **Налаштування → Пристрої та служби → Додати інтеграцію →
   Power Outage Clock** і пройдіть майстер:
   - область або місто зі списку (пакет сам підставить його публічне джерело);
   - для Києва і Дніпра — режим: **за групою** (вибрати зі списку)
     або **за адресою будинку** (населений пункт → вулиця →
     будинок, група визначається сама);
   - черга (GPV) або група (Yasno) — випадаючий список, складений
     з живої відповіді джерела, наприклад `1.1`;
   - інтервал опитування (за замовчуванням 15 хвилин);
   - опційно — своє джерело: URL і формат (`gpv` або `yasno`).
4. Картка додасться сама — нічого вручну в ресурси додавати не
   треба. Далі на панелі натисніть **⋮ → Редагувати панель →
   Додати картку → Power Outage Clock** і виберіть
   сутність `sensor.ha_power_outage_schedule` — у списку тільки
   сенсори цього пакета.
5. Змінити область або місто, чергу, інтервал або джерело можна без
   перевстановлення: **Пристрої та служби → Power Outage Clock →
   Налаштувати** (reconfigure) або **⋮ → Налаштування**
   (options flow). Там же, у **Налаштувати → Сповіщення**, —
   вбудовані сповіщення про зміну розкладу і появу графіка
   на завтра (Telegram і застосунок Home Assistant).


## Ручне встановлення (запасний шлях)

1. Скопіюйте папку `custom_components/ha_power_outage_clock/`
   у `config/custom_components/` вашого Home Assistant.
2. Скопіюйте `www/ha-power-outage-clock.js`
   у `config/www/`.
3. Додайте ресурс Lovelace вручну:
   **Налаштування → Панелі → ⋮ → Ресурси → Додати ресурс**,
   URL `/local/ha-power-outage-clock.js`, тип — модуль.
4. Перезапустіть Home Assistant і додайте інтеграцію, як у п. 3 вище.

## Сенсор

`sensor.ha_power_outage_schedule` — один сенсор на запис. Стан — номер
черги, наприклад `3.2 черга`. У сенсора є розклад на сьогодні
і завтра, час останнього оновлення джерела і історія змін
розкладу: по них картка малює годинник, а автоматизації
дізнаються про зміни.

При недоступному або застарілому (старше 2 днів) джерелі сенсор
тримає останній добрий розклад і не гасне.

Важливо знати:

- Суцільні «світло є» на завтра у GPV до вечірньої публікації
  означають «ще не опубліковано», а не гарантоване світло.
  Завтра вважається відомим, тільки коли хоч одна черга має
  відключення завтра або київська година ≥ 21:00.
- День Yasno зі статусом `EmergencyShutdowns` — аварійні відключення:
  планового графіка нема (Yasno взагалі не повертає слоти), кільце
  сіре, а по центру — «АВАРІЙНІ ВІДКЛЮЧЕННЯ» замість
  «ВІДКЛЮЧЕНЬ НЕ ЗАПЛАНОВАНО».
- Ключ групи Дніпро CEK у Yasno береться з живої відповіді API —
  список груп у майстрі складається з самого джерела, тож
  неправильний ключ вибрати неможливо.

## Адреса будинку (Київ і Дніпро)

Для Києва і Дніпра (Yasno) групу можна не знати —
достатньо адреси будинку. У майстрі виберіть режим
**«За адресою будинку»** і пройдіть кроки: для Дніпра (є населені пункти) — спочатку пошук населеного
пункту і вибір зі списку, далі пошук вулиці →
вибір вулиці зі списку → пошук будинку → вибір будинку
зі списку. Якщо пошук дав рівно один збіг або точну назву — крок вибору
пропускається і майстер іде одразу далі. Група визначається
сама через публічний API Yasno і показується перед
завершенням (наприклад, Київ, вул. Хрещатик 1 —
група 19.1; Дніпро, м. Дніпро, вул. Вінницька 1 —
група 17.1). У заголовку запису лишається адреса, а група
перевіряється живим запитом до розкладу, як і введена вручну.
Якщо Yasno не повернув групу для адреси (немає даних про
відключення для неї — 404), майстер скаже
про це прямо; тоді виберіть групу вручну в режимі «За групою».
Для GPV-областей режим за адресою недоступний — там тільки
список черг.

## Обмеження майстра

Майстер іде тільки вперед: кнопки «Назад» у діалозі нема — це
обмеження самого Home Assistant, а не пакета. У ядрі 2026.11
(`data_entry_flow.py`) потік налаштування не має механізму
повернення на попередній крок (немає ні історії кроків, ні типу
результату «назад»), а фронтенд (`dialog-data-entry-flow.ts`)
кнопку «Назад» не малює. Єдиний спосіб повернутися — закрити
діалог (×) і пройти майстер заново; частково введені дані не
зберігаються.

Так само не можна поставити роздільну лінію у випадаючому списку
областей і міст: опція селектора HA (`SelectOptionDict`) має тільки
`value` і `label` — ні роздільника, ні групування, ні вимкненої
опції. Замість лінії області й міста впорядковано за абеткою.

## Джерела по областях і містах

| Область або місто | Джерело | Формат |
|---|---|---|
| Вінниця | [vn-progr/gpv-voe-vinnytsia](https://github.com/vn-progr/gpv-voe-vinnytsia) | GPV |
| Дніпро | [Yasno DnEM](https://yasno.ua) `regions/3/dsos/301` | Yasno |
| Дніпро (ЦЕК) | [Yasno CEK](https://yasno.ua) `regions/3/dsos/303` | Yasno |
| Дніпропетровська обл. | [uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua) (`dnipro.json`) | GPV |
| Житомирська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Zhytomyroblenergo.json`) | GPV |
| Закарпатська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Zakarpattiaoblenerho.json`) | GPV |
| Запорізька обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Zaporizhzhiaoblenergo.json`) | GPV |
| Івано-Франківська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Prykarpattiaoblenerho.json`) | GPV |
| Київ | [Yasno](https://yasno.ua) `regions/25/dsos/902` | Yasno |
| Київська обл. | [uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua) (`kyiv-region.json`) | GPV |
| Львівська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Lvivoblenerho.json`) | GPV |
| Одеська обл. | [uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua) (`odesa.json`) | GPV |
| Полтавська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Poltavaoblenergo.json`) | GPV |
| Рівненська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Rivneoblenergo.json`) | GPV |
| Тернопільська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Ternopiloblenerho.json`) | GPV |
| Харківська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Kharkivoblenerho.json`) | GPV |
| Хмельницька обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Khmelnytskoblenerho.json`) | GPV |
| Черкаська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Cherkasyoblenergo.json`) | GPV |
| Чернігівська обл. | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Chernihivoblenergo.json`) | GPV |

## Своє джерело

Якщо вашого обленерго нема в списку або у вас своє дзеркало —
в майстрі поставте галочку «Використати своє джерело» і введіть
URL і формат. Дані мають бути в одному з двох форматів:

**GPV-JSON** (як у GitHub-дзеркал). Ключі годин — 1-based:
`"1"` = 00:00–01:00. Статуси: `yes` (світло є), `no`
(відключення), `first` (нема перші 30 хв години), `second`
(нема другі 30 хв), `maybe`, `mfirst`, `msecond` (можливі).

```json
{
  "fact": {
    "update": "02.12.2026 14:42",
    "today": 1796162400,
    "data": {
      "1796162400": {
        "GPV3.2": {"1": "yes", "7": "no", "8": "no", "13": "no", "14": "first"}
      }
    }
  }
}
```

**Yasno API** — відповідь ендпоінта
`app.yasno.ua/api/blackout-service/public/shutdowns/regions/<id>/dsos/<id>/planned-outages`:
об'єкт за ключем групи (`"1.1"`), з `today`/`tomorrow`
(`date`, `status`, `slots`: `start`/`end` у хвилинах від початку
доби, `type`: `Definite` / `NotPlanned` / інші) і `updatedOn`.
Приклад — у `tests/samples/yasno-dnipro.json`.

## Картка

`ha-power-outage-clock.js` — тільки режим entity
(`entity: sensor.ha_power_outage_schedule`). Налаштування картки
у v1 — через YAML:

```yaml
type: custom:ha-power-outage-clock
entity: sensor.ha_power_outage_schedule
```

Приклад — у `examples/lovelace-card.yaml`.

## Сповіщення

- **Вбудовані** (основний шлях): **Пристрої та служби →
  Power Outage Clock → ⋮ → Налаштування → Сповіщення** —
  увімкнути/вимкнути, служба Telegram і служба застосунку
  Home Assistant (випадаючі списки зі служб `notify.*`, які
  реально є у вашому Home Assistant). При зміні розкладу
  (`diff`) або появі графіка на завтра (`appeared`) інтеграція
  сама надсилає повідомлення тим самим текстом, що й блюпринт.
  Повторне сповіщення про ту саму зміну не надсилається.
- Блюпринт: `blueprints/automation/ha_power_outage_clock/notify.yaml` —
  та сама подія, але окремою автоматизацією. Імпорт:
  **Налаштування → Автоматизації та сцени → Блюпринти →
  Імпортувати блюпринт**.

  Увага: вбудовані сповіщення і автоматизація з блюпринта
  одночасно дадуть дубль — кожне повідомлення прийде двічі.
  Увімкніть щось одне.
- Готові автоматизації без блюпринта: `examples/notify-automations.yaml`.
- Бінарний сенсор «Електропостачання»: `examples/electricity-binary-sensor.yaml`.

Тексти сповіщень — українською. На першому запуску і після
рестарту сповіщення не приходять — пакет ще не бачив попереднього
розкладу.

Ліцензія — MIT.
