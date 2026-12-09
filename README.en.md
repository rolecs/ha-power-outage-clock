Home Assistant integration and Lovelace card showing power outage schedules as a clock: today and tomorrow, per queue/group or home address (Yasno, GPV), with notifications and schedule-change tracking.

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

> **Upgrading from 0.2.x — BREAKING (v0.3.0):** the package was
> renamed (repository — `ha-power-outage-clock`, domain —
> `ha_power_outage_clock`, card — `ha-power-outage-clock`,
> sensor — `sensor.ha_power_outage_schedule`). After the update,
> remove the old integration and add it again, and in your cards
> change the type to `custom:ha-power-outage-clock` and the
> entity to `sensor.ha_power_outage_schedule`.

## Installation (via the Marketplace)

1. In Home Assistant open **Settings → Marketplace**
   (`/marketplace/browse`) → **⋮ → Add from GitHub link** and paste
   the link to this repository.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration →
   Power Outage Clock** and follow the wizard: region (the
   integration picks its public source automatically); for Kyiv
   and Dnipro — a mode: **by group** (pick from the list) or
   **by home address** (settlement → street → house, the group
   is found automatically); queue (GPV) or group (Yasno) — a dropdown
   built from the source's live response, e.g. `1.1`; poll
   interval (default 15 minutes); optionally your own source
   (URL + format `gpv` or `yasno`).
4. The card registers itself — nothing to add to resources
   manually. Then on a dashboard press **⋮ → Edit dashboard →
   Add card → Power Outage Clock** and pick the
   `sensor.ha_power_outage_schedule` entity — the list shows only
   this package's sensors.
5. Change region, queue, interval or source without reinstalling:
   **Devices & services → Power Outage Clock → Configure**
   (reconfigure) or **⋮ → Settings** (options flow). The same
   place, **Settings → Notifications**, holds the built-in
   notifications about schedule changes and tomorrow's schedule
   (Telegram and the Home Assistant app).


## Manual installation (fallback)

1. Copy `custom_components/ha_power_outage_clock/` to
   `config/custom_components/` in your Home Assistant.
2. Copy `www/ha-power-outage-clock.js` to `config/www/`.
3. Add the Lovelace resource manually:
   **Settings → Dashboards → ⋮ → Resources → Add resource**,
   URL `/local/ha-power-outage-clock.js`, type module.
4. Restart Home Assistant and add the integration as above.

## Sensor

`sensor.ha_power_outage_schedule` — one sensor per config entry.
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
- The Dnipro CEK group key in Yasno comes from the API's live
  response — the wizard's group list is built from the source
  itself, so a wrong key cannot be picked.

## Home address (Kyiv and Dnipro)

For Yasno regions (Kyiv, Dnipro) you do not need to know the
group — your home address is enough. In the wizard pick
**"By home address"** and go through the steps: for regions
with settlements (Dnipro) — first search the settlement and
pick it from the list, then search the
street → pick the street from the list → search the house →
pick the house from the list. If a search returns exactly one
match, or an exact name, the selection step is skipped. The group is found automatically
via the public Yasno API and shown before finishing (for
example, Kyiv, Khreshchatyk St 1 — group 19.1; Dnipro, Dnipro city,
Vinnitska St 1 — group 17.1). The entry title
keeps the address, and the group is verified with a live
schedule request, just like a manually entered one. If Yasno
does not return a group for an address (no outage data for it —
404), the wizard says so directly; then pick the
group manually in “By group” mode. Address
mode is not available for GPV regions — there, only the queue
list is offered.

## Regions and sources

19 regions: Vinnytsia — [vn-progr](https://github.com/vn-progr/gpv-voe-vinnytsia) only;
Kyiv and Dnipro — [Yasno API](https://yasno.ua); the rest — GPV GitHub mirrors
([uapowerguardkit/outage-data-ua](https://github.com/uapowerguardkit/outage-data-ua),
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

`ha-power-outage-clock.js` — entity mode only
(`entity: sensor.ha_power_outage_schedule`). Card settings in v1 are
YAML-based:

```yaml
type: custom:ha-power-outage-clock
entity: sensor.ha_power_outage_schedule
```

Example: `examples/lovelace-card.yaml`.

## Notifications

- **Built-in** (main path): **Devices & services →
  Power Outage Clock → ⋮ → Settings → Notifications** —
  enable/disable, the Telegram service and the Home Assistant
  app service (dropdowns with the `notify.*` services that
  actually exist in your Home Assistant). On a schedule change
  (`diff`) or when tomorrow's schedule appears (`appeared`) the
  integration itself sends the message, with the same text as
  the blueprint. The same change is never notified twice.
- Blueprint: `blueprints/automation/ha_power_outage_clock/notify.yaml` —
  the same event, but as a separate automation. Import:
  **Settings → Automations & scenes → Blueprints →
  Import blueprint**.

  Note: the built-in notifications and the blueprint automation
  together will send each message twice. Enable one of them.
- Ready automations without a blueprint:
  `examples/notify-automations.yaml`.
- Binary sensor "Electricity": `examples/electricity-binary-sensor.yaml`.

Notification texts are in Ukrainian. Nothing is sent on the first
run or after a restart — the package has not seen a previous
schedule yet.

License: MIT.
