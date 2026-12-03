# Power Outage Clock for Home Assistant

Power Outage Clock shows when the power will be on and off, as a
round dial: today is the outer ring, tomorrow the inner one, and
a "now" marker moves every second.

<p align="center">
  <img src="images/power-outage-schedule-clock-card-image.png" alt="Power Outage Clock" width="320">
</p>

Schedule sources are public: GPV mirrors on GitHub and the public
Yasno API. No key or authorization needed — a plain GET.

The clock is inspired by
[power-outage-schedule-card](https://github.com/strange-v/power-outage-schedule-card).

## Installation (via the Marketplace)

1. In Home Assistant open **Settings → Marketplace**
   (`/marketplace/browse`) → **⋮ → Add from GitHub link** and paste
   the link to this repository.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration →
   Power Outage Clock** and follow the wizard: region (the
   integration picks its public source automatically), queue (GPV)
   or group (Yasno), e.g. `3.2`, poll interval (default 15 minutes),
   optionally your own source (URL + format `gpv` or `yasno`).
4. The card registers itself — nothing to add to resources
   manually. Then on a dashboard press **⋮ → Edit dashboard →
   Add card → Power Outage Schedule Clock** and pick the
   `sensor.power_outage_schedule` entity.
5. Change region, queue, interval or source without reinstalling:
   **Devices & services → Power Outage Clock → Configure**
   (reconfigure) or **⋮ → Settings** (options flow).


## Manual installation (fallback)

1. Copy `custom_components/power_outage_clock/` to
   `config/custom_components/` in your Home Assistant.
2. Copy `www/power-outage-schedule-clock-card.js` to `config/www/`.
3. Add the Lovelace resource manually:
   **Settings → Dashboards → ⋮ → Resources → Add resource**,
   URL `/local/power-outage-schedule-clock-card.js`, type module.
4. Restart Home Assistant and add the integration as above.

## Sensor

`sensor.power_outage_schedule` — one sensor per config entry.
State: the queue number, e.g. `3.2 queue`. The sensor holds the
schedule for today and tomorrow, the time of the last source
update, and the history of schedule changes: the card draws the
clock from them, and automations learn about changes from them.

When the source is unreachable or stale (older than 2 days) the
sensor keeps the last good schedule and does not go unavailable.

Good to know:

- A tomorrow with no outages at all in GPV before the evening publication means
  "not published yet", not guaranteed power. Tomorrow counts as
  known only when some queue has an outage tomorrow or the Kyiv
  time is ≥ 21:00.
- A Yasno day with status `EmergencyShutdowns` means emergency
  outages: there is no planned schedule (Yasno returns no slots
  at all), the ring is grey, and the center reads
  "АВАРІЙНІ ВІДКЛЮЧЕННЯ" (emergency outages) instead of
  "no outages planned".
- The Dnipro CEK group key in Yasno may be `"1001.1"`, not `"1.1"` —
  not confirmed with live JSON; the setup wizard will show an error
  for a wrong key.

## Regions and sources

19 regions: Vinnytsia — [vn-progr](https://github.com/vn-progr/gpv-voe-vinnytsia) only;
Kyiv and Dnipro — [Yasno API](https://yasno.ua); the rest — GPV GitHub mirrors
([Baskerville42/outage-data-ua](https://github.com/Baskerville42/outage-data-ua),
[yaroslav2901/OE_OUTAGE_DATA](https://github.com/yaroslav2901/OE_OUTAGE_DATA)).
See the full table in `README.md` (Ukrainian version).

## Own source

Tick "Use my own schedule source" in the wizard and enter a URL
and a format. Data must be in one of the two formats:

- **GPV-JSON** — as in the GitHub mirrors. Hour keys are 1-based:
  `"1"` = 00:00–01:00. Statuses: `yes`, `no`, `first` (no power
  first 30 min of the hour), `second` (no power second 30 min),
  `maybe`, `mfirst`, `msecond`.
- **Yasno API** — response of the
  `app.yasno.ua/api/blackout-service/public/shutdowns/...` endpoint:
  an object keyed by group (`"1.1"`), with `today`/`tomorrow`
  (`date`, `status`, `slots`: `start`/`end` in minutes from the
  start of the day, `type`: `Definite` / `NotPlanned` / other)
  and `updatedOn`. Example: `tests/samples/yasno-dnipro.json`.

## Card

`power-outage-schedule-clock-card.js` — entity mode only
(`entity: sensor.power_outage_schedule`). Card settings in v1 are
YAML-based:

```yaml
type: custom:power-outage-clock-card
entity: sensor.power_outage_schedule
```

Example: `examples/lovelace-card.yaml`.

## Notifications

- Blueprint: `blueprints/automation/power_outage_clock/notify.yaml` —
  on schedule change (`diff`) or when tomorrow's schedule appears
  (`appeared`), sends to Telegram and as a push to the Home Assistant
  app. Import: **Settings → Automations & scenes → Blueprints →
  Import blueprint**.
- Ready automations without a blueprint:
  `examples/notify-automations.yaml`.
- Binary sensor "Electricity": `examples/electricity-binary-sensor.yaml`.

Notification texts are in Ukrainian. Nothing is sent on the first
run or after a restart — the package has not seen a previous
schedule yet.

License: MIT.
