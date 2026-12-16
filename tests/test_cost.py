"""Tests for the hourly electricity cost statistic."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant

from custom_components.aps_usage import cost as cost_module
from custom_components.aps_usage.api import APS_TZ
from custom_components.aps_usage.const import (
    CONF_DAILY_CHARGE,
    CONF_WINTER_OFF_PEAK,
    DEFAULT_RATES,
)
from custom_components.aps_usage.cost import (
    hourly_costs,
    price_per_kwh,
    rates_from_options,
)
from custom_components.aps_usage.statistics import APSStatistics

from .test_statistics import ACCOUNT, FakeAPI, _day_response, _rows, _today, _usage

COST = f"aps_usage:{ACCOUNT}_cost"


def test_prices_by_season_and_period():
    rates = DEFAULT_RATES
    july = datetime(2026, 7, 1, 17, tzinfo=APS_TZ)
    january = datetime(2026, 1, 5, 11, tzinfo=APS_TZ)
    assert price_per_kwh("on_peak", july, rates) == pytest.approx(0.34396)
    assert price_per_kwh("off_peak", july, rates) == pytest.approx(0.12345)
    assert price_per_kwh("on_peak", january, rates) == pytest.approx(0.32543)
    assert price_per_kwh("off_peak", january, rates) == pytest.approx(0.12351)
    assert price_per_kwh("super_off_peak", january, rates) == pytest.approx(0.03495)
    # APS has no summer super off-peak: price any such usage as off-peak.
    assert price_per_kwh("super_off_peak", july, rates) == pytest.approx(0.12345)


def test_adjustment_and_daily_charge():
    rates = rates_from_options({"per_kwh_adjustment": "0.01", "daily_charge": 2.4})
    start = datetime(2026, 1, 5, 11, tzinfo=APS_TZ).timestamp()
    costs = hourly_costs({"off_peak": {start: 2.0}, "on_peak": {start: 0.0}}, rates)
    assert costs == {start: pytest.approx(0.1 + 2 * (0.12351 + 0.01))}


def test_bad_option_values_fall_back_to_defaults():
    rates = rates_from_options({CONF_WINTER_OFF_PEAK: "abc", CONF_DAILY_CHARGE: None})
    assert rates == DEFAULT_RATES


def _day_cost(rates) -> float:
    """One day of _day_response(): 3 on-peak and 21 off-peak kWh, in winter."""
    return (
        3 * rates["winter_on_peak_rate"]
        + 21 * rates["winter_off_peak_rate"]
        + (rates["daily_charge"])
    )


@pytest.fixture
def winter(monkeypatch):
    """The test days are relative to today: price them all as winter."""
    monkeypatch.setattr(cost_module, "SUMMER_MONTHS", range(0))


async def test_cost_follows_usage_and_reprices(
    winter, recorder_mock, hass: HomeAssistant
):
    today = _today()
    days = [today - timedelta(days=n) for n in (3, 2, 1)]
    api = FakeAPI({day: _day_response() for day in days})
    options = dict(DEFAULT_RATES)
    stats = APSStatistics(hass, api, lambda: rates_from_options(options))

    await stats.async_update(_usage(days[:2]))
    rows = await _rows(hass, COST)
    assert len(rows) == 48
    assert rows[-1]["sum"] == pytest.approx(2 * _day_cost(DEFAULT_RATES), abs=1e-3)
    first = datetime.fromtimestamp(rows[0]["start"], APS_TZ)
    assert first == datetime(days[0].year, days[0].month, days[0].day, tzinfo=APS_TZ)
    on_peak_hour = next(
        row for row in rows if datetime.fromtimestamp(row["start"], APS_TZ).hour == 17
    )
    assert on_peak_hour["state"] == pytest.approx(0.32543 + 0.458 / 24, abs=1e-4)

    # A new day adds to the running total without repricing the old ones.
    await stats.async_update(_usage(days))
    rows = await _rows(hass, COST)
    assert len(rows) == 72
    assert rows[-1]["sum"] == pytest.approx(3 * _day_cost(DEFAULT_RATES), abs=1e-3)

    # New rates price the whole history again.
    options[CONF_WINTER_OFF_PEAK] = 0.2
    await stats.async_reprice(ACCOUNT)
    rows = await _rows(hass, COST)
    assert len(rows) == 72
    new_rates = rates_from_options(options)
    assert rows[-1]["sum"] == pytest.approx(3 * _day_cost(new_rates), abs=1e-3)


async def test_no_rates_no_cost(recorder_mock, hass: HomeAssistant):
    today = _today()
    days = [today - timedelta(days=n) for n in (2, 1)]
    stats = APSStatistics(hass, FakeAPI({day: _day_response() for day in days}))
    await stats.async_update(_usage(days))
    assert await _rows(hass, COST) == []
