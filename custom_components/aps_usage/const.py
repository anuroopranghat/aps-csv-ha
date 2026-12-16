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
