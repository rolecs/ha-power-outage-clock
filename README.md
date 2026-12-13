# Power Outage Clock for Home Assistant

Home Assistant integration and Lovelace card showing power outage schedules as a clock: today and tomorrow, per queue/group or home address (by address — Kyiv and Dnipro only), with notifications and schedule-change tracking.

<p align="center">
  <img src="images/power-outage-schedule-clock-card-image.png" alt="Power Outage Clock" width="320">
</p>

[**English**](./README.md) | [Українською](./readme.uk.md)

Schedule sources are public: GPV mirrors on GitHub and the public Yasno API. No key or authorization needed.

The clock is inspired by [power-outage-schedule-card](https://github.com/strange-v/power-outage-schedule-card).

Design by the author.

## Installation (via the Marketplace)

1. In Home Assistant open **Settings → Marketplace** (`/marketplace/browse`) → **⋮ → Add from GitHub link** and paste the link to this repository.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Power Outage Clock** and follow the wizard:
   - region or city from the list (the integration picks its public source automatically);
   - for Kyiv and Dnipro — a mode: **by group** (pick from the list) or **by home address** (settlement → street → house, the group is found automatically);
   - queue (GPV) or group (Yasno) — a dropdown built from the source's live response, e.g. `1.1`;
   - poll interval (default 15 minutes);
   - optionally — your own source: URL and format (`gpv` or `yasno`) — **not tested yet**.
4. The card registers itself — nothing to add to resources manually. Then on a dashboard press **⋮ → Edit dashboard → Add card → Power Outage Clock** and pick the `sensor.ha_power_outage_schedule` entity — the list shows only this package's sensors.
5. Change region or city, queue, interval or source without reinstalling: **Devices & services → Power Outage Clock → Configure** (reconfigure) or **⋮ → Settings** (options flow). The same place, **Configure → Notifications**, holds the built-in notifications about schedule changes and tomorrow's schedule (Telegram and the Home Assistant app).


## Manual installation (fallback)

1. Copy `custom_components/ha_power_outage_clock/` to `config/custom_components/` in your Home Assistant.
2. Copy `www/ha-power-outage-clock.js` to `config/www/`.
3. Add the Lovelace resource manually: **Settings → Dashboards → ⋮ → Resources → Add resource**, URL `/local/ha-power-outage-clock.js`, type — module.
4. Restart Home Assistant and add the integration as in step 3 above.

## Sensor

`sensor.ha_power_outage_schedule` — one sensor per entry. State — the queue number, e.g. `3.2 черга`. The sensor carries the schedule for today and tomorrow, the source's last update time, and the schedule-change history: the card draws the clock from them, and automations learn about changes.

If the source is unavailable or stale (older than 2 days), the sensor keeps the last good schedule and doesn't go dark.

Important to know:

- Solid "power on" for tomorrow in GPV before the evening publication means "not published yet", not guaranteed power. Tomorrow counts as known only when at least one queue has an outage tomorrow or Kyiv time is ≥ 23:30.
- A Yasno day with `EmergencyShutdowns` status means emergency outages: there is no planned schedule (Yasno returns no slots at all), the ring is gray, and the center shows "АВАРІЙНІ ВІДКЛЮЧЕННЯ" instead of "ВІДКЛЮЧЕНЬ НЕ ЗАПЛАНОВАНО".
- The Dnipro CEK group key in Yasno comes from the API's live response — the group list in the wizard is built from the source itself, so picking a wrong key is impossible.

## Home address (Kyiv and Dnipro)

For Kyiv and Dnipro (Yasno) you don't need to know the group — the home address is enough. In the wizard pick the **"By home address"** mode and go through the steps: for Dnipro (it has settlements) — first search for the settlement and pick from the list, then search for the street → pick the street from the list → search for the house → pick the house from the list. If the search returns exactly one match or an exact name, the pick step is skipped and the wizard moves on. The group is found automatically via the public Yasno API and shown before finishing (e.g. Kyiv, 1 Khreshchatyk St — group 19.1; Dnipro, city of Dnipro, 1 Vinnytska St — group 17.1). The entry title keeps the address, and the group is verified with a live schedule request, just like a manually entered one. If Yasno returns no group for the address (no outage data for it — 404), the wizard says so directly; then pick the group manually in "By group" mode. For GPV regions the address mode is unavailable — only the queue list.

## Sources by region or city

| Region or city | Source | Format |
|---|---|---|
| Vinnytsia | [vn-progr/gpv-voe-vinnytsia](https://github.com/vn-progr/gpv-voe-vinnytsia) | GPV |
| Dnipro | [Yasno DnEM](https://yasno.ua) `regions/3/dsos/301` | Yasno |
| Dnipro (CEK) | [Yasno CEK](https://yasno.ua) `regions/3/dsos/303` | Yasno |
| Dnipropetrovsk oblast | [uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua) (`dnipro.json`) | GPV |
| Zhytomyr oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Zhytomyroblenergo.json`) | GPV |
| Zakarpattia oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Zakarpattiaoblenerho.json`) | GPV |
| Zaporizhzhia oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Zaporizhzhiaoblenergo.json`) | GPV |
| Ivano-Frankivsk oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Prykarpattiaoblenerho.json`) | GPV |
| Kyiv | [Yasno](https://yasno.ua) `regions/25/dsos/902` | Yasno |
| Kyiv oblast | [uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua) (`kyiv-region.json`) | GPV |
| Lviv oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Lvivoblenergo.json`) | GPV |
| Odesa oblast | [uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua) (`odesa.json`) | GPV |
| Poltava oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Poltavaoblenergo.json`) | GPV |
| Rivne oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Rivneoblenergo.json`) | GPV |
| Ternopil oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Ternopiloblenergo.json`) | GPV |
| Kharkiv oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Kharkivoblenerho.json`) | GPV |
| Khmelnytskyi oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Khmelnytskoblenerho.json`) | GPV |
| Cherkasy oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Cherkasyoblenergo.json`) | GPV |
| Chernihiv oblast | [yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA) (`Chernihivoblenergo.json`) | GPV |

## Your own source

If your oblenergo is not in the list or you have your own mirror — in the wizard tick "Use my own source" and enter the URL and format. Data must be in one of the two formats:

**GPV-JSON** (as in the GitHub mirrors). Hour keys are 1-based: `"1"` = 00:00–01:00. Statuses: `yes` (power on), `no` (outage), `first` (no power for the first 30 min of the hour), `second` (no power for the second 30 min), `maybe`, `mfirst`, `msecond` (possible).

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

**Yasno API** — the response of the endpoint `app.yasno.ua/api/blackout-service/public/shutdowns/regions/<id>/dsos/<id>/planned-outages`: an object keyed by group (`"1.1"`), with `today`/`tomorrow` (`date`, `status`, `slots`: `start`/`end` in minutes from the start of the day, `type`: `Definite` / `NotPlanned` / others) and `updatedOn`. An example is in `tests/samples/yasno-dnipro.json`.

## Card

`ha-power-outage-clock.js` — entity mode only (`entity: sensor.ha_power_outage_schedule`). Configure the card via YAML:

```yaml
type: custom:ha-power-outage-clock
entity: sensor.ha_power_outage_schedule
```

Example — in `examples/lovelace-card.yaml`.

## Notifications

- **Built-in** (the main path): **Devices & services → Power Outage Clock → ⋮ → Settings → Notifications** — first the channel: "No notifications", "Home Assistant app" or "Telegram app", then the service for that channel (a dropdown with the `notify.*` services that actually exist in your Home Assistant), for the app — the path of the view with the clock (tapping the notification opens it instead of the home page, e.g. `/lovelace/0`; empty — home page), a "Send a test notification" checkbox, and the language at the bottom. When the schedule changes (`diff`) or tomorrow's schedule appears (`appeared`), the integration sends the message itself, with the same text as the blueprint. The same change is not notified twice. If the Telegram bot is not set up (no allowed chat), choosing the "Telegram app" channel shows an error with a hint about where to get the Telegram bot.
- Blueprint: `blueprints/automation/ha_power_outage_clock/notify.yaml` — the same event, but as a separate automation. Import: **Settings → Automations & scenes → Blueprints → Import blueprint**.

  Note: built-in notifications and the blueprint automation together will double every message — each message will arrive twice. Enable one or the other.
- Ready-made automations without a blueprint: `examples/notify-automations.yaml`.
- "Power supply" binary sensor: `examples/electricity-binary-sensor.yaml`.

Notification language follows the Home Assistant interface language; you can override it in the integration settings (**⋮ → Settings → Notifications**, "Notification language" field: Auto / Українська / English). On the first run and after a restart, no notifications arrive — the package hasn't seen the previous schedule yet.

License — MIT.
