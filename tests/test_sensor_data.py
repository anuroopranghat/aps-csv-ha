"""Daily sensors report the newest complete day, with blank buckets as 0."""

from __future__ import annotations

from custom_components.aps_usage.api import APSUsageData


def _usage(series: list[dict]) -> APSUsageData:
    return APSUsageData(series, [], "1", "sa", "sp", "premise", "address")


def test_latest_complete_skips_today_and_unposted_days():
    usage = _usage(
        [
            {"date": "2026-12-25", "totalUsage": "20", "onPeakUsage": "4"},
            {"date": "2026-12-26", "totalUsage": "", "onPeakUsage": ""},
            {"date": "2026-12-27", "totalUsage": "", "onPeakUsage": ""},
        ]
    )
    assert usage.latest_complete("totalUsage") == ("2026-12-25", 20.0)
    assert usage.latest_complete("onPeakUsage") == ("2026-12-25", 4.0)


def test_blank_bucket_on_posted_day_is_zero():
    # APS leaves onPeakUsage blank on weekends: Saturday's on-peak is 0 kWh,
    # not Friday's value.
    usage = _usage(
        [
            {"date": "2026-12-25", "totalUsage": "20", "onPeakUsage": "4"},
            {"date": "2026-12-26", "totalUsage": "18", "onPeakUsage": ""},
            {"date": "2026-12-27"},
        ]
    )
    assert usage.latest_complete("onPeakUsage") == ("2026-12-26", 0.0)
    assert usage.latest_complete("totalUsage", "totalDailyUsage") == (
        "2026-12-26",
        18.0,
    )


def test_latest_complete_without_data():
    assert _usage([]).latest_complete("totalUsage") == (None, None)
    assert _usage([{"date": "2026-12-27"}]).latest_complete("totalUsage") == (
        None,
        None,
    )
