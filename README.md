# Simple Energy Management

<img src="logo.png" alt="Simple Energy Management logo" width="128">

[![Validate](https://github.com/bekovan/simple_e_management/actions/workflows/validate.yaml/badge.svg)](https://github.com/bekovan/simple_e_management/actions/workflows/validate.yaml)
[![Lint](https://github.com/bekovan/simple_e_management/actions/workflows/lint.yml/badge.svg)](https://github.com/bekovan/simple_e_management/actions/workflows/lint.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/v/release/bekovan/simple_e_management?sort=semver)](https://github.com/bekovan/simple_e_management/releases)
[![License: MIT](https://img.shields.io/github/license/bekovan/simple_e_management.svg)](LICENSE.txt)

A Home Assistant custom integration that brings the ABB Terra charger, the
Huawei SUN2000 inverter and the HomeWizard P1 meter together into one energy
overview, and controls the charger current from three selectable strategies.

> Unofficial integration. Not affiliated with ABB, Huawei or HomeWizard.

## Features

- One overview with surplus power, PV power, charger power, energy added this
  session, charge progress, recommended current and a human-readable status.
- Monthly EV energy totals (**Energy charged this month** and **Energy charged
  last month**) accumulated from the charger energy sensor and kept across
  restarts.
- Three charge modes: **surplus**, **minimal current** and **user-defined
  current**, plus **off**.
- Configurable charger phases (1 or 3); surplus power is converted to charging
  current using `phases × 230 V`.
- Optional **surplus start delay** and **surplus stop delay** to avoid reacting to
  brief dips or spikes in grid export.
- Enter the amount of energy to add (kWh), or optionally select an EV battery
  SOC sensor and set a target SOC (%). Charging stops automatically by setting
  the charger current limit to 0 A when the active target is reached.
- Optional **grid import limit**: select a grid power sensor and set the maximum
  allowed import (W). If grid import stays above the limit for 3 minutes, the
  charging current is gradually reduced until import is at or below the limit.
- Optional **air-conditioning shedding**: when stopping the EV charger is not
  enough to bring import back under the limit, up to three user-defined air-conditioning
  switches are switched off one by one in a user-defined order, and restored in
  reverse order once import recovers.
- Validated config flow with unique source entities; one config entry per
  installation. If a required source disappears later, setup retries instead of
  failing permanently.
- Reconfigure source entities, charger phases and air-conditioning shedding after
  installation via **Settings → Devices & services → Simple Energy Management →
  ⋮ → Reconfigure**, without deleting the entry.
- A Lovelace dashboard with gauges, live values, history graphs, charging
  controls, the grid import limit and air-conditioning shedding controls, shipped
  as a YAML dashboard that loads on startup when registered in `configuration.yaml`.
- The management logic is **vendorized** in `vendor/sem.py`: pure Python, no
  Home Assistant imports and no pip requirements. It can be lifted into a
  standalone library later and is unit-tested directly.

## Requirements

- Home Assistant 2026.11.0 or newer.
- These integrations set up and working:
  - [ABB Terra Charger](https://github.com/bekovan/abb_terra_charger) (current
    limit number, cumulative energy sensor; optional power sensor and charging
    binary sensor)
  - [Huawei SUN2000](https://github.com/bekovan/ha-huawei-sun) (optional PV power
    sensor for the overview)
  - HomeWizard P1 meter (net power sensor)

## Installation

### HACS (custom repository)

1. HACS → **Integrations** → ⋮ → **Custom repositories**
2. Add `https://github.com/bekovan/simple_e_management` with category **Integration**
3. Install **Simple Energy Management** and restart Home Assistant

### Manual

Copy `custom_components/simple_e_management` into your `custom_components`
directory and restart Home Assistant.

> Updating the integration's Python code requires a **full Home Assistant
> restart**, not a reload of the integration.

## Configuration

**Settings → Devices & services → Add integration → Simple Energy Management.**

| Field | Required | Description |
|---|---|---|
| P1 meter net power sensor | yes | HomeWizard power sensor. Negative watts mean export/surplus. |
| Charger cumulative energy sensor | yes | ABB Terra `Energy Delivered` (Wh, kWh or MWh, `total_increasing`; converted to kWh). |
| Charger charging current limit number | yes | ABB Terra `Charging Current Limit` (0–32 A); this is what the integration writes. |
| Charger phases | yes (default 3) | `1` for a single-phase charger, `3` for three-phase; used to convert surplus watts into charging current. Existing configurations remain three-phase. |
| Huawei inverter PV power sensor | no | Adds `PV power` to the overview and dashboard. |
| Charger power sensor | no | Adds `Charger power` and improves charge-state detection. |
| Charger charging binary sensor | no | Adds `Charging active` and precise session detection. |
| EV battery SOC sensor | no | Battery state-of-charge sensor (%) of the car. When set, charging is limited by SOC instead of energy added. |
| Grid power sensor | no | Grid meter power sensor in W (positive = import), used to enforce the `Grid power limit`. Falls back to the P1 power sensor when unset. |

Because entity IDs differ between installations, all sources are selected in
the config flow rather than hard-coded. The flow checks that each selected
entity exists, has the expected entity domain and is not used for another source
role. Only one config entry is supported; the three required source entities
identify the instance.

After installation you can change any source entity or the charger phases via
**Settings → Devices & services → Simple Energy Management → ⋮ → Reconfigure**.
The form is prefilled with the current values; clear an optional field to remove
that source. Saving reloads the integration automatically and keeps entity IDs,
monthly energy totals and all control options (charge mode, targets, delays and
limits); *Energy added this session* starts over from the current charger
reading. The entry's unique ID is updated if one of the three required source
entities changes. The EV battery SOC and grid power sensors can also be changed
or cleared via the integration's **Configure** (options) flow; both flows stay
in sync for those two fields. The **Configure** and **Reconfigure** flows also
hold the optional air-conditioning switches and shedding delays (see below),
as do the device page controls.

## How charging control works

Every 10 seconds the coordinator reads the selected entities and the vendorized
controller computes the desired current limit:

| Mode | Desired current |
|---|---|
| Off | 0 A |
| Charge based on energy surplus | `surplus_W / (phases × 230 V)` (rounded to 0.1 A), 0 A when the result is below `Minimum current`, otherwise capped at 32 A. `phases` is selected at setup: 3 by default, 1 for a single-phase charger. |
| Charge with the minimal current | `Minimum current` (default 6 A) |
| Charge with a user-defined current | `User-defined current` (default 6 A) |

**Charge to add** is the energy to add in the current session, in kWh. The
integration subtracts the cumulative energy reading at the start of the target
from the live reading. When the difference reaches the target, it writes 0 A and
latches the stop. Changing the target or the mode starts a new goal. A newly
detected charging session and a cumulative counter that drops backwards also
start a fresh tracking window, so a counter reset cannot look like added energy.

The cumulative energy source may report in Wh, kWh or MWh; readings are
converted to kWh before comparing with targets or accumulating monthly totals.
**Energy charged this month** and **Energy charged last month** accumulate the
charger energy per local calendar month. At local midnight on the first day of
each month, the finished month moves to *Energy charged last month* and *Energy
charged this month* restarts at 0 kWh (if HA was off for more than one month,
last month becomes 0 kWh). Both sensors start at 0 kWh when first installed —
they do not backfill history — ignore counter resets and unavailable source
readings, and restore their totals after restarts.

**Charge to SOC** is the EV battery state of charge to stop at (0–100 %, 0 = no
SOC limit), set by the user with the `Charge to SOC` number. When an EV battery
SOC sensor is configured, the SOC limit **replaces** the kWh `Charge to add`
target: the controller writes 0 A and latches the stop once the car's SOC
reaches the target (status `soc_target_reached`). Changing the target or the
mode releases the latch. If the SOC sensor is unavailable, no new charging
current is written while a SOC limit is set.

In **surplus** mode, two optional delays (0–1800 s, 5 s steps) smooth out short
fluctuations:

- **Surplus start delay**: surplus must stay above `Minimum current` for this
  long before charging starts (status `surplus_start_delay`).
- **Surplus stop delay**: when surplus disappears, the last charging current is
  held for this long before dropping to 0 A (status `surplus_stop_delay`). If
  surplus returns within the window, charging continues without restarting the
  start delay.

**Grid power limit** (0–20000 W in 100 W steps, 0 = disabled) caps the power
imported from the grid, using the selected grid power sensor (or the P1 power
sensor if none is selected; positive watts = import). When grid import exceeds
the limit for 3 minutes continuously, the controller starts reducing the EV
charger current by the excess power divided by `phases × 230 V` (in 0.5 A steps,
down to 0 A if needed) and keeps reducing until import is at or below the limit
(status `grid_limit_delay` while waiting, `grid_limit_active` while capped). If
import drops below the limit before 3 minutes, the timer resets. Once capped,
import must stay at or below the limit for 2 minutes before the current is
gradually relaxed (0.5 A steps, only while the measured headroom allows it,
status `grid_limit_recovery`). If the grid power sensor becomes unavailable
while the limit is active, no new charging current is written.

### Air-conditioning shedding

When the **Grid power limit** is enabled (`> 0 W`) and import is still above it
after the EV charger has been commanded to 0 A and its current limit has
reached 0 A, the integration can shed air-conditioning load. Set up to three
`switch` entities in the order they should be switched off (**Air conditioning 1**
first, **2** second, **3** third), using the **Air conditioning 1/2/3** selects on
the device page, the **Air conditioning shedding** dashboard card, or the
**Configure** / **Reconfigure** forms. Choose **None** (or leave a form field
empty) to disable a slot. Each select lists all available `switch` entities; the
same switch cannot be used in two slots.

- **Shed delay** (default 60 s): import must stay above the limit for this long
  after the charger reaches 0 A before the first switch is turned off.
- **Step delay** (default 30 s): wait between successive switch-off (or
  switch-on) actions so grid import can settle; shedding stops as soon as
  import is at or below the limit, so later units are not switched off.
- **Restore delay** (default 300 s): import must stay at or below the limit for
  this long before units switched off by the integration are turned back on in
  **reverse order**, again spaced by the step delay. Only units this integration
  switched off are restored; switches that were already off are left alone.
- If the grid power sensor becomes unavailable, shedding holds its current state
  without new switch writes. Changing a slot resets the runtime shedding state
  without switching any air-conditioning unit; saving the Configure or
  Reconfigure form reloads the integration.

Possible **Status** values: `off`, `surplus`,
`surplus_start_delay`, `surplus_stop_delay`, `below_minimum`,
`surplus_unavailable`, `minimal`, `user_defined`, `target_reached`,
`soc_target_reached`, `grid_limit_delay`, `grid_limit_active`,
`grid_limit_recovery`, `airco_shed_delay`, `airco_shedding`,
`airco_shed_active`, `airco_restore_delay`, `airco_restoring`,
`unknown_mode`.

Safety behaviour:

- No write happens on the first poll; the current charger setting is adopted.
- Writes only happen when the needed source entities are available, and only when
  the desired current differs from the current limit by at least 0.5 A (to avoid
  write chatter around the setpoint).
- Only the charging **current limit** is written. The wallbox **fallback
  current is never changed** — it should stay at 0 A so the charger pauses
  when its smart-meter link is lost.

## Entities

| Platform | Entity | Purpose |
|---|---|---|
| Select | Charge mode | Off / surplus / minimal / user-defined |
| Select | Air conditioning 1 (first off) | Optional switch shed first (None = disabled) |
| Select | Air conditioning 2 (second off) | Optional switch shed second (None = disabled) |
| Select | Air conditioning 3 (third off) | Optional switch shed third (None = disabled) |
| Number | Charge to add | Charge target in kWh (0–200, 0 = no target; ignored when a car SOC sensor is set) |
| Number | Charge to SOC | EV battery SOC limit in % (0–100, 0 = no SOC limit) |
| Number | Grid power limit | Maximum grid import in W (0–20000, 0 = disabled) |
| Number | User-defined current | Current for the user-defined mode (0–32 A) |
| Number | Minimum current | Floor for surplus charging (0–32 A) |
| Number | Surplus start delay | Seconds surplus must persist before starting (0–1800 s) |
| Number | Surplus stop delay | Seconds charging is held after surplus disappears (0–1800 s) |
| Number | Air-conditioning shed delay | Seconds import must stay over the limit after the charger reaches 0 A (0–3600 s, default 60) |
| Number | Air-conditioning step delay | Seconds between successive switch-off or switch-on actions (0–3600 s, default 30) |
| Number | Air-conditioning restore delay | Seconds import must stay at or below the limit before restoring (0–3600 s, default 300) |
| Sensor | Surplus power | Export power, positive when exporting |
| Sensor | PV power | Huawei inverter output (optional source) |
| Sensor | Charger power | Charger power (optional source) |
| Sensor | Car battery SOC | Car battery state of charge (optional source) |
| Sensor | Energy added this session | Charge progress in kWh |
| Sensor | Energy charged this month | EV energy charged in the current calendar month (kWh) |
| Sensor | Energy charged last month | EV energy charged in the previous calendar month (kWh) |
| Sensor | Charge target | Configured target, for graphs |
| Sensor | Charge progress | Percentage of target reached |
| Sensor | Recommended current | Current the controller wants |
| Sensor | Status | Decision reason, e.g. `surplus`, `target_reached` |
| Binary sensor | Target reached | On while the stop is latched |
| Binary sensor | Charging active | On while the charger reports charging (optional source) |

All control values are saved in the config entry options and survive restarts.

## Dashboard

The integration ships `dashboards/simple_e_management.yaml` as a complete
Lovelace dashboard (title **Energy management**) with gauges, a **Live power**
card, a **Power flows** history graph, a **Source devices** overview of the
wallbox/P1/inverter sources, **Charging control**, **Grid import limit**, **Air conditioning shedding** and a
short usage note. The **Live power** card lists
`sensor.simple_energy_management_energy_charged_this_month` and
`sensor.simple_energy_management_energy_charged_last_month` directly below
*Energy added this session*. Its entity references use stable
`simple_energy_management_*` IDs, independent of the device's area.

To have the dashboard load automatically when Home Assistant starts, add this to
`configuration.yaml` as part of the installation and restart Home Assistant:

```yaml
lovelace:
  dashboards:
    simple-energy-management:
      mode: yaml
      filename: "custom_components/simple_e_management/dashboards/simple_e_management.yaml"
      title: "Energy management"
      icon: mdi:ev-station
      show_in_sidebar: true
```

**Energy management** then appears in the sidebar. A full Home Assistant restart
is required for the dashboard registration to take effect.

If you did not configure the optional inverter or charger power sources, remove
those rows from the **Live power** and **Power flows** cards. The sensors can
also be added to the built-in Energy dashboard's History panel.

## Removing the integration

1. **Settings → Devices & services → Simple Energy Management → ⋮ → Delete**
   to remove the config entry. This removes its entities; the source entities
   from ABB Terra Charger, Huawei SUN2000 and HomeWizard are untouched, and the
   charger's current limit is left at its last value.
2. Remove the integration through HACS (or delete `custom_components/simple_e_management`
   for a manual install), then restart Home Assistant.
3. Remove the `lovelace:` dashboard entry for `simple-energy-management` from
   `configuration.yaml` and delete
   `custom_components/simple_e_management/dashboards/simple_e_management.yaml`
   if you installed the shipped dashboard.

## Development

### Unit tests

The vendorized logic is tested without Home Assistant:

```bash
pip install pytest
pytest tests/test_sem.py -q
```

`tests/test_config_flow.py` covers the config flow and entry setup/unload, and
`tests/test_sensor.py` covers Wh→kWh conversion, monthly rollover and restart
restore of the monthly EV energy sensors. They require
`pytest-homeassistant-custom-component` and a Home Assistant Python environment:

```bash
pip install pytest-homeassistant-custom-component
pytest tests/ -q
```

### Lint and formatting

Linting and formatting use [Ruff](https://docs.astral.sh/ruff/) with the
repository's `.ruff.toml` (Home Assistant Core rules, Python 3.14 target). The
same checks run in GitHub Actions on pushes and pull requests:

```bash
pip install -r requirements_lint.txt
ruff check .
ruff format . --check
```

`quality_scale.yaml` tracks the [Home Assistant quality scale](https://contributors.home-assistant.io/core/quality-scale/)
rules. Rules that apply to core integrations only (brand assets and
home-assistant.io documentation) are not applicable to a custom repository.

## License

MIT — see [LICENSE](LICENSE.txt).
