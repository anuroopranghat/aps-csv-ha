"""Tests for importing APS hourly usage into long-term statistics."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.aps_usage import statistics as stats_module
from custom_components.aps_usage.api import APS_TZ, APSUsageData
from custom_components.aps_usage.statistics import APSStatistics, hourly_buckets

ACCOUNT = "0123456789"
TOTAL = f"aps_usage:{ACCOUNT}_consumption"
ON_PEAK = f"aps_usage:{ACCOUNT}_on_peak"
OFF_PEAK = f"aps_usage:{ACCOUNT}_off_peak"


def _label(minute: int) -> str:
    hour, minute = divmod(minute % (24 * 60), 60)
    return f"{(hour % 12) or 12:02d}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def _day_response(kwh_per_hour: float = 1.0, hours: int = 24, end_labels=True):
    """An hourly response like APS's: on-peak 4-7 PM, labelled by interval end."""
    series = []
    for hour in range(hours):
        label_minute = (hour + 1) * 60 if end_labels else hour * 60
        on_peak = 16 <= hour < 19
        series.append(
            {
                "readTime": _label(label_minute),
                "totalUsage": kwh_per_hour,
                "onPeakUsage": kwh_per_hour if on_peak else 0,
                "offPeakUsage": 0 if on_peak else kwh_per_hour,
            }
        )
    return {"periodicity": 60, "series": series}


def _usage(days: list[date]) -> APSUsageData:
    series = [{"date": day.isoformat(), "totalUsage": 24} for day in days]
    return APSUsageData(series, [], ACCOUNT, "sa", "sp", "premise", "address")


class FakeAPI:
    """Serves canned hourly responses and records which days were asked for."""

    def __init__(self, responses: dict[date, dict]) -> None:
        self.responses = responses
        self.requested: list[date] = []

    async def get_hourly_usage(self, day: date) -> dict:
        self.requested.append(day)
        return self.responses.get(day, {"series": []})


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(stats_module, "STATS_REQUEST_DELAY_SECONDS", 0)


def _today() -> date:
    return datetime.now(APS_TZ).date()


async def _rows(hass: HomeAssistant, statistic_id: str) -> list[dict]:
    await async_wait_recording_done(hass)
    result = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        datetime.now(APS_TZ) - timedelta(days=60),
        None,
        {statistic_id},
        "hour",
        None,
        {"state", "sum"},
    )
    return result.get(statistic_id, [])


def test_buckets_labelled_by_interval_end():
    buckets = hourly_buckets(_day_response(end_labels=True))
    assert sorted(buckets["consumption"]) == list(range(24))
    assert sorted(h for h, v in buckets["on_peak"].items() if v) == [16, 17, 18]


def test_buckets_labelled_by_interval_start():
    buckets = hourly_buckets(_day_response(end_labels=False))
    assert sorted(buckets["consumption"]) == list(range(24))
    assert sorted(h for h, v in buckets["on_peak"].items() if v) == [16, 17, 18]


def test_quarter_hour_readings_sum_into_hours():
    series = [{"readTime": _label((i + 1) * 15), "totalUsage": 0.25} for i in range(96)]
    buckets = hourly_buckets({"periodicity": 15, "series": series})
    assert buckets["consumption"] == {hour: 1.0 for hour in range(24)}


def test_24_hour_labels_and_field_case():
    series = [{"ReadTime": f"{h:02d}:00", "TOTALUSAGE": "2"} for h in range(24)]
    buckets = hourly_buckets({"series": series})
    assert buckets["consumption"] == {hour: 2.0 for hour in range(24)}


def test_real_aps_response_with_super_off_peak():
    """A response shaped like APS's for a Time-of-Use 4pm-7pm (RTOUE47) weekday.

    Labels mark the start of each hour, values are strings, a period's field is
    blank outside it, and 10 AM-3 PM is billed as super off-peak.
    """
    series = []
    for hour in range(24):
        period = (
            "onPeakUsage"
            if 16 <= hour < 19
            else "superOffPeakUsage"
            if 10 <= hour < 15
            else "offPeakUsage"
        )
        item = {
            "readTime": _label(hour * 60),
            "hasMissingData": "false",
            "effRateSchedule": "RTOUE47",
            "totalUsage": "1.25",
            "onPeakUsage": "",
            "offPeakUsage": "",
            "superOffPeakUsage": "",
        }
        item[period] = "1.25"
        series.append(item)
    buckets = hourly_buckets({"periodicity": "60", "series": series})

    assert sorted(buckets["consumption"]) == list(range(24))
    assert sorted(buckets["on_peak"]) == [16, 17, 18]
    assert sorted(buckets["super_off_peak"]) == [10, 11, 12, 13, 14]
    assert sorted(buckets["off_peak"]) == [*range(10), 15, 19, 20, 21, 22, 23]
    periods = ("on_peak", "off_peak", "super_off_peak")
    assert sum(sum(buckets[key].values()) for key in periods) == pytest.approx(
        sum(buckets["consumption"].values())
    )


async def test_backfill_then_continue(recorder_mock, hass: HomeAssistant):
    today = _today()
    days = [today - timedelta(days=n) for n in (3, 2, 1)]
    api = FakeAPI({day: _day_response() for day in days})
    stats = APSStatistics(hass, api)

    await stats.async_update(_usage(days))
    rows = await _rows(hass, TOTAL)
    assert len(rows) == 72
    first = datetime.fromtimestamp(rows[0]["start"], APS_TZ)
    assert first == datetime(days[0].year, days[0].month, days[0].day, tzinfo=APS_TZ)
    assert rows[-1]["sum"] == pytest.approx(72)

    on_peak = await _rows(hass, ON_PEAK)
    off_peak = await _rows(hass, OFF_PEAK)
    assert on_peak[-1]["sum"] == pytest.approx(9)  # 3 hours a day, 3 days
    assert off_peak[-1]["sum"] == pytest.approx(63)
    peak_hours = [
        datetime.fromtimestamp(row["start"], APS_TZ).hour
        for row in on_peak
        if row["state"]
    ]
    assert set(peak_hours) == {16, 17, 18}

    # Nothing new published: no requests, nothing rewritten.
    api.requested.clear()
    await stats.async_update(_usage(days))
    assert api.requested == []

    # Today's data is partial, so it is never imported.
    await stats.async_update(_usage([*days, today]))
    assert api.requested == []


async def test_new_day_continues_running_total(recorder_mock, hass: HomeAssistant):
    today = _today()
    days = [today - timedelta(days=n) for n in (3, 2, 1)]
    api = FakeAPI({day: _day_response() for day in days})

    await APSStatistics(hass, api).async_update(_usage(days[:2]))
    assert (await _rows(hass, TOTAL))[-1]["sum"] == pytest.approx(48)

    # A fresh instance, as after a restart, picks up where the statistics end.
    api.requested.clear()
    await APSStatistics(hass, api).async_update(_usage(days))
    assert api.requested == [days[2]]
    rows = await _rows(hass, TOTAL)
    assert len(rows) == 72
    assert rows[-1]["sum"] == pytest.approx(72)
    assert (await _rows(hass, ON_PEAK))[-1]["sum"] == pytest.approx(9)


async def test_incomplete_day_waits_then_imports(recorder_mock, hass: HomeAssistant):
    today = _today()
    partial_day = today - timedelta(days=5)
    later = [today - timedelta(days=n) for n in (4, 3, 2, 1)]
    api = FakeAPI({partial_day: _day_response(hours=20)})
    stats = APSStatistics(hass, api)

    # Only the partial day published so far: wait for the rest of it.
    await stats.async_update(_usage([partial_day]))
    assert await _rows(hass, TOTAL) == []

    # Once newer days are complete, the partial day goes in as it is.
    api.responses.update({day: _day_response() for day in later})
    await stats.async_update(_usage([partial_day, *later]))
    rows = await _rows(hass, TOTAL)
    assert len(rows) == 20 + 4 * 24
    assert rows[-1]["sum"] == pytest.approx(20 + 96)
