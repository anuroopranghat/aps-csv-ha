# APS Usage — Home Assistant Integration

[![GitHub Release](https://img.shields.io/github/release/anuroopranghat/aps-csv-ha.svg)](https://github.com/anuroopranghat/aps-csv-ha/releases)
[![Home Assistant Marketplace](https://img.shields.io/badge/HA%20Marketplace-custom%20repository-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=anuroopranghat&repository=aps-csv-ha&category=integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **Fork:** this is a fork of [Conexo-Casa/aps-csv-ha](https://github.com/Conexo-Casa/aps-csv-ha). Install and report issues here; changes worth sharing can be offered upstream as pull requests.

A custom Home Assistant integration for **Arizona Public Service (APS)** customers that provides real-time energy usage and billing sensors — no APS mobile app or CSV download required.

---

## Sensors

| Sensor | Entity ID | Unit | Description |
|--------|-----------|------|-------------|
| Yesterday kWh | `sensor.aps_yesterday_kwh` | kWh | Prior day's total electricity usage |
| Yesterday On-Peak kWh | `sensor.aps_yesterday_on_peak_kwh` | kWh | Prior day's on-peak (4–7 PM weekdays) usage |
| Yesterday Off-Peak kWh | `sensor.aps_yesterday_off_peak_kwh` | kWh | Prior day's off-peak usage |
| Current Billing Cycle kWh | `sensor.aps_current_billing_cycle_kwh` | kWh | Total kWh since current billing cycle started |
| 30-Day kWh | `sensor.aps_30_day_kwh` | kWh | Rolling 30-day energy total |
| Current Balance | `sensor.aps_current_balance` | USD | Outstanding bill amount |
| Bill Due Date | `sensor.aps_bill_due_date` | date | Next payment due date |
| Last Payment | `sensor.aps_last_payment` | USD | Most recent payment amount |

All sensors update **every hour**.

### Hourly statistics (Energy Dashboard)

The integration also imports APS's **hourly** meter readings straight into Home Assistant's long-term statistics, stamped with the hour the energy was used. These are the sources to use in the [Energy Dashboard](#energy-dashboard):

| Statistic | ID | What it holds |
|-----------|----|---------------|
| APS Energy Consumption | `aps_usage:<account>_consumption` | All usage |
| APS On-Peak Consumption | `aps_usage:<account>_on_peak` | Usage billed at the on-peak rate |
| APS Off-Peak Consumption | `aps_usage:<account>_off_peak` | Usage billed at the off-peak rate |
| APS Super Off-Peak Consumption | `aps_usage:<account>_super_off_peak` | Usage billed at the super off-peak rate (plans with one, such as Time-of-Use 4pm-7pm Weekdays, RTOUE47: 10 AM–3 PM on winter weekdays) |
| APS Electricity Cost | `aps_usage:<account>_cost` | Each hour's cost in dollars, worked out from the time-of-use statistics and your rates (see [Electricity cost](#electricity-cost)) |

Statistics are not entities: they don't appear in **Developer Tools → States**, only in the Energy Dashboard pickers and **Developer Tools → Statistics**.

---

## Requirements

- Home Assistant **2024.1** or newer
- An active **APS.com account** (aps.com login credentials)
- Nothing extra to install: the `cryptography` package it uses ships with Home Assistant

---

## Installation

### Marketplace (Home Assistant 2026.11 and newer)

[![Open your Home Assistant instance and show this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=anuroopranghat&repository=aps-csv-ha&category=integration)

Or by hand:

1. Go to **Settings → Marketplace**.
2. Select **Add from link** (top right) and enter `anuroopranghat/aps-csv-ha`.
   The first time, Home Assistant asks you to connect GitHub. That is a one-time,
   read-only sign-in on github.com.
3. Open **APS Usage** and select **Install**. The setup screen opens right away; a first
   install doesn't need a restart.

Updates show up under **Settings → Updates**. After an update, Home Assistant shows a
repair that offers to restart.

### HACS (Home Assistant 2026.10 and older)

1. HACS → **Integrations** → **⋮** → **Custom repositories**.
2. Add `https://github.com/anuroopranghat/aps-csv-ha`, category **Integration**.
3. Download **APS Usage**, then restart Home Assistant.

An existing HACS install moves to the Marketplace by itself when you upgrade to 2026.11.


### Manual installation

1. Download the latest release from the [Releases page](https://github.com/anuroopranghat/aps-csv-ha/releases) or clone this repository.
2. Copy the `custom_components/aps_usage/` folder into your Home Assistant config directory:
   ```
   config/
   └── custom_components/
       └── aps_usage/
           ├── __init__.py
           ├── api.py
           ├── config_flow.py
           ├── const.py
           ├── manifest.json
           ├── sensor.py
           └── statistics.py
   ```
3. **Restart Home Assistant.**
4. Follow [Configuration](#configuration) below.

> **Tip:** If you have SSH or terminal access to your HA host, you can install with two commands:
> ```bash
> mkdir -p /config/custom_components/aps_usage
> for f in __init__.py api.py config_flow.py const.py manifest.json sensor.py statistics.py; do
>   curl -sL "https://raw.githubusercontent.com/anuroopranghat/aps-csv-ha/main/custom_components/aps_usage/$f" \
>     -o "/config/custom_components/aps_usage/$f"
> done
> ```
> Then restart HA.

---

## Configuration

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **APS Usage** and click it.
3. Enter your **APS.com username** and **password** (the same credentials you use at [aps.com](https://www.aps.com) or the APS mobile app).
4. Click **Submit**.

The integration will authenticate, auto-detect your active service agreement, and create all sensors. No account ID or meter number is needed — these are discovered automatically from your account.

> **Multiple service addresses:** If you have more than one APS service address under a single account, the integration automatically selects the **currently active** service (the one with no end date). All sensors reflect that address. The `premise_address` attribute on each sensor shows which address is being used.

---

## Energy Dashboard

Use the [hourly statistics](#hourly-statistics-energy-dashboard), not the sensors. APS publishes usage about a day late, so a sensor would put a whole day's usage into the hour Home Assistant happened to poll it. The statistics put each hour's usage in the hour it was used, about a day after the fact.

1. Go to **Settings → Dashboards → Energy**.
2. Under **Electricity grid → Grid consumption**, click **Add consumption**.
3. Pick one of these setups, **not both** (that would count your usage twice):
   - **Time-of-use costs:** add **APS On-Peak Consumption** with your plan's on-peak price per kWh, then add **APS Off-Peak Consumption** with its off-peak price, and, if your plan has a super off-peak period, **APS Super Off-Peak Consumption** with that price. Choose **Use a static price** for each. Leaving out the super off-peak statistic on such a plan drops that usage from the dashboard.
   - **Usage only:** add **APS Energy Consumption**.

The costs this gives cover the per-kWh energy charges only. Fixed monthly charges, taxes, fees and any demand charge on your plan are not included, so the dashboard total will be lower than your bill.

**History and timing:** the first time, the integration imports the last 30 days, one request per day, in the background. After that it imports each day once APS has published readings for all 24 hours, normally the next day. A day that stays incomplete for 3 days (for example after a meter outage) is imported with the readings there are. Times are Arizona time.

If you had added an APS sensor to the Energy Dashboard before, remove it there, or its usage is counted as well.

### Electricity cost

APS's usage data has kWh only, no dollar amounts, so the **APS Electricity Cost** statistic is calculated: each hour's on-peak, off-peak and super off-peak kWh times that period's price for the season (summer May–October, winter November–April), plus 1/24 of the fixed daily charge. The total is a running sum, like the usage statistics.

The rates are set under **Settings → Devices & Services → APS Usage → Configure**. They start at APS's published prices for **Time-of-Use 4pm-7pm Weekdays (RTOUE47)**:

| Setting | Default |
|---------|---------|
| Summer on-peak / off-peak | $0.34396 / $0.12345 per kWh |
| Winter on-peak / off-peak / super off-peak | $0.32543 / $0.12351 / $0.03495 per kWh |
| Adjustors added to every kWh | $0 |
| Fixed charge per day (basic service charge) | $0.458 |

If you are on a different plan, enter its prices. Saving new rates prices all of the imported usage again; nothing is fetched from APS for that.

The result leaves out APS's adjustors (PSA, TCA, REAC, LFCR and others) unless you enter them as a per-kWh adjustment, and it leaves out taxes and fees, so it comes out a little under the bill. Holidays that APS bills as off-peak are already counted as off-peak, because the split into periods comes from APS.

To chart it, add a **Statistics graph** card with the **APS Electricity Cost** statistic and the **Change** stat type, with a period of hour, day or month.

---

## Sensor Attributes

### Energy Sensors (kWh)
All energy sensors carry these extra attributes:

| Attribute | Example | Description |
|-----------|---------|-------------|
| `account_id` | `0539389128` | APS account number |
| `premise_address` | `1049 N VILLA NUEVA DR...` | Service address |
| `latest_data_date` | `2026-05-13` | Date of most recent data |
| `bill_cycle_start` | `2026-04-09` | Start of current billing cycle |

`sensor.aps_current_billing_cycle_kwh` also includes:

| Attribute | Example | Description |
|-----------|---------|-------------|
| `rate_plan` | `R3-47` | APS rate plan code |

### Balance Sensor (`sensor.aps_current_balance`)

| Attribute | Example | Description |
|-----------|---------|-------------|
| `due_date` | `06-01-2026` | Payment due date |
| `new_charges` | `0` | New charges this period |
| `auto_pay` | `true` | AutoPay enrolled |
| `budget_billing` | `true` | Budget Billing enrolled |
| `last_payment_amount` | `303.52` | Most recent payment |
| `last_payment_date` | `04-30-2026` | Date of last payment |

### Last Payment Sensor (`sensor.aps_last_payment`)

| Attribute | Example | Description |
|-----------|---------|-------------|
| `last_payment_date` | `04-30-2026` | Date of last payment |
| `account_id` | `0539389128` | APS account number |

---

## Lovelace Cards

Here is a minimal Lovelace configuration to display your APS data:

```yaml
type: entities
title: APS Energy
entities:
  - entity: sensor.aps_yesterday_kwh
    name: Yesterday
  - entity: sensor.aps_current_billing_cycle_kwh
    name: This Billing Cycle
  - entity: sensor.aps_30_day_kwh
    name: Last 30 Days
  - entity: sensor.aps_yesterday_on_peak_kwh
    name: On-Peak (Yesterday)
  - entity: sensor.aps_yesterday_off_peak_kwh
    name: Off-Peak (Yesterday)
  - entity: sensor.aps_current_balance
    name: Current Balance
  - entity: sensor.aps_bill_due_date
    name: Due Date
  - entity: sensor.aps_last_payment
    name: Last Payment
```

---

## Update Frequency

The integration polls APS **once per hour**. APS updates usage data daily (not real-time), so energy readings reflect usage through the **previous day**. Hourly statistics are filled in for each day once APS has published all of its hours. Balance and billing data reflects your current APS.com account balance at the time of the last poll.

---

## Troubleshooting

### "Invalid Auth" error during setup
- Verify your credentials work at [aps.com](https://www.aps.com/en/Authorization/Login).
- APS rate-limits login attempts. Wait 5–10 minutes and try again.
- Ensure you're using your **APS.com username** (not your email address or account number).

### Integration in "Setup Retry" / sensors unavailable
Check **Settings → System → Logs** and filter for `aps_usage`. Common causes:

| Error | Cause | Fix |
|-------|-------|-----|
| `Authentication failed` | Wrong password / rate limited | Re-check credentials; wait 10 min |
| `Connection error` | HA can't reach aps.com | Check HA network / DNS |
| `No active service agreement` | All SAs have end dates | Open a GitHub issue with your account type |
| `Login request blocked` | Imperva WAF challenge | Retry in 15 minutes (auto-recovers) |

### Enable debug logging
Add to `configuration.yaml` and restart:
```yaml
logger:
  default: warning
  logs:
    custom_components.aps_usage: debug
```
Then check **Settings → System → Logs** and filter for `aps_usage`.

### Hourly statistics missing
Hourly statistics appear a day or so after setup, once APS has published a complete day. If they don't, enable debug logging as above. The log then shows one line starting `APS: hourly response for`, with the shape of what APS returned, plus any `Hourly statistics import failed` error. Please include both in an issue, with account numbers and addresses removed.

---

## How It Works

This integration was reverse-engineered from the APS website (`aps.com`) and the Android mobile app (`com.aps.apsconsumerapp` v4.0.10, decompiled with jadx + hermes-dec).

### Authentication Flow
1. **Password encryption:** The password is encrypted with an RSA-2048 public key using PKCS#1 v1.5 (replicating the `JSEncrypt` library used by the APS website login form, key extracted from `aps-apscom.js`).
2. **Login:** `POST https://www.aps.com/api/sitecore/SitecoreReactApi/UserAuthentication` — returns `{isLoginSuccess: true, redirectUrl: "..."}`.
3. **Session establishment:** `GET {redirectUrl}` — establishes ASP.NET session cookies.
4. **Token retrieval:** `GET https://www.aps.com/api/sitecore/sitecorereactapi/GetAllUserDetails` — returns the Azure AD B2C access token (`B2C_AccessToken`), account details, and `getSASPListByAccountID` containing all service agreements with meter numbers.

### Usage Data
- Endpoint discovered in `Accounts/Dashboard.js` (loaded by the APS account dashboard page):
  ```
  GET https://mobi.aps.com/ccb-billing/v1/getdailyusagecharges
  ```
  Query parameters: `action=read`, `accountNumber`, `userName`, `emailAddress`, `sAID` (Service Agreement ID), `spId` (Service Point ID), `startDate`, `endDate`, `cSSUser=APSCOM`

- The **active service agreement** is identified from `getSASPListByAccountID` as the entry with an empty `sAEndDate` field.

- The response contains a `series` array (one entry per day) with `totalUsage`, `onPeakUsage`, `offPeakUsage`, temperature, and charge amounts, plus `billCycleDates` marking billing cycle boundaries.

### Hourly Usage
- The dashboard's hourly view uses a sibling endpoint, with the same parameters except a single `date` in place of `startDate`/`endDate`:
  ```
  GET https://mobi.aps.com/ccb-billing/v1/gethourlyusagecharges
  ```
- Its `series` has one entry per reading, labelled with `readTime` (e.g. `01:00 AM`), with `totalUsage`, `onPeakUsage` and `offPeakUsage`; `periodicity` gives the minutes per reading. Readings are summed into clock hours and written with `async_add_external_statistics`, the same way Home Assistant's Opower integration imports utility usage.

### Financial Data
- Extracted directly from the `GetAllUserDetails` response — `getAccountFinancialDetails` contains `currentBalance`, `dueDt`, `lastPayAmt`, `lastPayDt`, and `newCharges`. No additional API call is needed.

---

## Privacy & Security

- Credentials are stored in **Home Assistant's encrypted config entry storage**. They are never logged or transmitted to any third party.
- All network requests go directly to `www.aps.com` and `mobi.aps.com`.
- The integration is **read-only** — it makes no changes to your APS account.
- The integration uses `cryptography` (included with Home Assistant) for RSA password encryption.

---

## Contributing

Pull requests are welcome! When reporting a bug, please include:
1. Your Home Assistant version (`Settings → About`)
2. The integration version
3. Relevant log entries (with **all credentials and account numbers redacted**)

---

## License

[MIT License](LICENSE)

---

## Disclaimer

This integration is not affiliated with, endorsed by, or supported by Arizona Public Service Company (APS). It uses undocumented private APIs that APS may change at any time. Use at your own risk.
