"""Constants for the APS Usage integration."""

DOMAIN = "aps_usage"

# Update interval: every hour (APS data refreshes daily, not real-time)
UPDATE_INTERVAL_SECONDS = 3600

# Days of daily usage history to fetch (60 gives ~2 billing cycles)
DAYS_OF_HISTORY = 60

# Hourly statistics (Energy dashboard)
# Days of hourly history to import the first time.
STATS_BACKFILL_DAYS = 30
# A day still missing hourly readings is imported anyway once it is this many
# days older than the newest day APS has published.
STATS_INCOMPLETE_GRACE_DAYS = 3
# Pause between per-day hourly requests, to go easy on APS.
STATS_REQUEST_DELAY_SECONDS = 1.0

# Cost statistic (whole-home electricity cost)
# Option keys for the per-kWh prices, in dollars. Defaults are APS's published
# bundled energy charges for Time-of-Use 4pm-7pm Weekdays (rate RTOUE47,
# schedule R-TOU-E, revision 3, effective 2024-03-08). They leave out
# adjustors (PSA, TCA, REAC, LFCR, ...) and taxes, which APS bills on top.
CONF_SUMMER_ON_PEAK = "summer_on_peak_rate"
CONF_SUMMER_OFF_PEAK = "summer_off_peak_rate"
CONF_WINTER_ON_PEAK = "winter_on_peak_rate"
CONF_WINTER_OFF_PEAK = "winter_off_peak_rate"
CONF_WINTER_SUPER_OFF_PEAK = "winter_super_off_peak_rate"
# Added to every kWh, for adjustors APS bills per kWh. Defaults to 0.
CONF_ADJUSTMENT = "per_kwh_adjustment"
# Fixed charge per day (APS's basic service charge), spread over the day's hours.
CONF_DAILY_CHARGE = "daily_charge"

DEFAULT_RATES: dict[str, float] = {
    CONF_SUMMER_ON_PEAK: 0.34396,
    CONF_SUMMER_OFF_PEAK: 0.12345,
    CONF_WINTER_ON_PEAK: 0.32543,
    CONF_WINTER_OFF_PEAK: 0.12351,
    CONF_WINTER_SUPER_OFF_PEAK: 0.03495,
    CONF_ADJUSTMENT: 0.0,
    CONF_DAILY_CHARGE: 0.458,
}

# APS's summer rates apply May through October, winter rates November to April.
SUMMER_MONTHS = range(5, 11)
