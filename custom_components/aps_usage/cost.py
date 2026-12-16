"""Hourly electricity cost statistic, priced from the imported time-of-use usage.

APS's usage data carries kWh only, so the cost is worked out here: each hour's
on-peak, off-peak and super off-peak kWh (the statistics that statistics.py
imports) times the price for that period and season, plus a share of the fixed
daily charge. The result is one more external statistic, in the Home Assistant
currency:

  aps_usage:<account>_cost

Prices come from the integration's options (Configure on the integration's
card). They default to APS's published Time-of-Use 4pm-7pm Weekdays (RTOUE47)
prices, which leave out adjustors and taxes, so the total comes out a little
under the bill.

The cost is read from the recorder rather than from APS, so changing a price
clears it and prices the whole history again without asking APS for anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import APS_TZ
from .const import (
    CONF_ADJUSTMENT,
    CONF_DAILY_CHARGE,
    CONF_SUMMER_OFF_PEAK,
    CONF_SUMMER_ON_PEAK,
    CONF_WINTER_OFF_PEAK,
    CONF_WINTER_ON_PEAK,
    CONF_WINTER_SUPER_OFF_PEAK,
    DEFAULT_RATES,
    DOMAIN,
    SUMMER_MONTHS,
)

try:  # Home Assistant 2025.4+ replaces has_mean with mean_type.
    from homeassistant.components.recorder.models import StatisticMeanType
except ImportError:  # pragma: no cover - older Home Assistant
    StatisticMeanType = None  # type: ignore[assignment,misc]

try:
    from homeassistant.components.recorder.tasks import SynchronizeTask
except ImportError:  # pragma: no cover - moved in a later Home Assistant
    SynchronizeTask = None  # type: ignore[assignment,misc]

_LOGGER = logging.getLogger(__name__)

COST_KEY = "cost"
COST_NAME = "APS Electricity Cost"
PERIOD_KEYS = ("on_peak", "off_peak", "super_off_peak")

# Where pricing starts when there is no cost yet: well before any import.
_EARLIEST = datetime(2000, 1, 1, tzinfo=APS_TZ)


def rates_from_options(options: Mapping[str, Any]) -> dict[str, float]:
    """The configured prices, with the defaults for any that are not set."""
    rates = dict(DEFAULT_RATES)
    for key in rates:
        value = options.get(key)
        if value is not None:
            try:
                rates[key] = float(value)
            except (TypeError, ValueError):
                pass
    return rates


def price_per_kwh(period: str, start: datetime, rates: Mapping[str, float]) -> float:
    """The price of one kWh used in `period` during the hour starting at `start`."""
    summer = start.astimezone(APS_TZ).month in SUMMER_MONTHS
    if period == "on_peak":
        price = rates[CONF_SUMMER_ON_PEAK if summer else CONF_WINTER_ON_PEAK]
    elif period == "super_off_peak" and not summer:
        price = rates[CONF_WINTER_SUPER_OFF_PEAK]
    else:  # off-peak; APS has no summer super off-peak, so price it as off-peak
        price = rates[CONF_SUMMER_OFF_PEAK if summer else CONF_WINTER_OFF_PEAK]
    return price + rates[CONF_ADJUSTMENT]


def hourly_costs(
    usage: Mapping[str, Mapping[float, float]], rates: Mapping[str, float]
) -> dict[float, float]:
    """Cost of each hour, keyed by its start timestamp.

    `usage` maps each period key to {hour start timestamp: kWh}. Every hour that
    has usage in any period also carries 1/24 of the daily charge.
    """
    hourly_fixed = rates[CONF_DAILY_CHARGE] / 24
    costs: dict[float, float] = {}
    for period, hours in usage.items():
        for start, kwh in hours.items():
            when = datetime.fromtimestamp(start, APS_TZ)
            costs[start] = costs.get(start, hourly_fixed) + kwh * price_per_kwh(
                period, when, rates
            )
    return costs


def _metadata(statistic_id: str, currency: str) -> StatisticMetaData:
    metadata: dict[str, Any] = {
        "has_sum": True,
        "name": COST_NAME,
        "source": DOMAIN,
        "statistic_id": statistic_id,
        "unit_of_measurement": currency,
    }
    if StatisticMeanType is not None:
        metadata["mean_type"] = StatisticMeanType.NONE
    else:  # pragma: no cover - older Home Assistant
        metadata["has_mean"] = False
    if "unit_class" in StatisticMetaData.__annotations__:
        metadata["unit_class"] = None
    return StatisticMetaData(**metadata)


async def async_update_cost(
    hass: HomeAssistant,
    statistic_ids: Mapping[str, str],
    rates: Mapping[str, float],
) -> None:
    """Price every hour of time-of-use usage that has no cost yet.

    `statistic_ids` maps "cost" and each period key to its statistic id.
    """
    recorder = get_instance(hass)
    # Let the usage rows that were just queued reach the database first: an hour
    # priced before all its periods are in would stay underpriced.
    await _async_recorder_sync(hass)

    cost_id = statistic_ids[COST_KEY]
    last = await recorder.async_add_executor_job(
        get_last_statistics, hass, 1, cost_id, True, {"sum"}
    )
    total = 0.0
    start = _EARLIEST
    if last and last.get(cost_id):
        row = last[cost_id][0]
        last_start = row["start"]
        if isinstance(last_start, datetime):  # older Home Assistant
            last_start = dt_util.as_utc(last_start).timestamp()
        total = float(row.get("sum") or 0.0)
        start = datetime.fromtimestamp(last_start, APS_TZ) + timedelta(hours=1)

    period_ids = {statistic_ids[key]: key for key in PERIOD_KEYS}
    found = await recorder.async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        None,
        set(period_ids),
        "hour",
        None,
        {"state"},
    )
    usage: dict[str, dict[float, float]] = {}
    for statistic_id, rows in found.items():
        hours = usage.setdefault(period_ids[statistic_id], {})
        for row in rows:
            row_start = row["start"]
            if isinstance(row_start, datetime):  # older Home Assistant
                row_start = dt_util.as_utc(row_start).timestamp()
            if row.get("state") is not None:
                hours[row_start] = float(row["state"])

    costs = hourly_costs(usage, rates)
    rows_out: list[StatisticData] = []
    for hour_start in sorted(costs):
        total += costs[hour_start]
        rows_out.append(
            StatisticData(
                start=datetime.fromtimestamp(hour_start, APS_TZ),
                state=round(costs[hour_start], 4),
                sum=round(total, 4),
            )
        )
    if rows_out:
        async_add_external_statistics(
            hass, _metadata(cost_id, hass.config.currency), rows_out
        )
        _LOGGER.debug("APS: priced %d hours, cost to date %.2f", len(rows_out), total)


async def async_clear_cost(hass: HomeAssistant, cost_id: str) -> None:
    """Remove the cost statistic, so it is priced again from the start."""
    get_instance(hass).async_clear_statistics([cost_id])
    await _async_recorder_sync(hass)


async def _async_recorder_sync(hass: HomeAssistant) -> None:
    """Wait until the recorder has run every task queued so far.

    The recorder runs its queue in order, so a task queued now finishes after
    them. Recorder.async_block_till_done is not enough: it returns at once when
    the queue is empty, even while the last task is still running.
    """
    recorder = get_instance(hass)
    if SynchronizeTask is None:  # pragma: no cover
        await recorder.async_block_till_done()
        return
    future: asyncio.Future[None] = hass.loop.create_future()
    recorder.queue_task(SynchronizeTask(future))
    await future
