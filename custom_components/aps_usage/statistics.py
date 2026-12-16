"""Hourly long-term statistics for the Energy dashboard.

APS publishes interval (hourly) meter data about a day late, so a live sensor can
only report a whole day's usage at the moment Home Assistant polls it. Instead, this
module imports each finished day's hourly readings into the recorder as external
statistics, stamped with the hour the energy was actually used (the same approach as
Home Assistant's Opower integration).

Four statistics are kept per APS account, all in kWh:

  aps_usage:<account>_consumption     every hour's total usage
  aps_usage:<account>_on_peak         usage APS bills at the on-peak rate
  aps_usage:<account>_off_peak        usage APS bills at the off-peak rate
  aps_usage:<account>_super_off_peak  usage APS bills at the super off-peak rate
                                      (plans such as Time-of-Use 4pm-7pm, 10 AM-3 PM
                                      on winter weekdays)

A fifth statistic, aps_usage:<account>_cost, prices the time-of-use statistics at
the configured rates (see cost.py).

In the Energy dashboard, add either the total, or the time-of-use statistics (each
with its own price): never both, or usage is counted twice. On a plan without a
super off-peak period that statistic stays empty and can be left out.

Only complete days are imported. A day is complete once it has a reading for every
hour; a day that stays incomplete is imported as it is once newer days are complete,
so a meter outage cannot hold up the import for good.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import APS_TZ, APSUsageAPI, APSUsageData
from .const import (
    DOMAIN,
    STATS_BACKFILL_DAYS,
    STATS_INCOMPLETE_GRACE_DAYS,
    STATS_REQUEST_DELAY_SECONDS,
)
from .cost import COST_KEY, PERIOD_KEYS, async_clear_cost, async_update_cost

try:  # Home Assistant 2025.4+ replaces has_mean with mean_type.
    from homeassistant.components.recorder.models import StatisticMeanType
except ImportError:  # pragma: no cover - older Home Assistant
    StatisticMeanType = None  # type: ignore[assignment,misc]

try:  # unit_class is expected from Home Assistant 2025.10 on.
    from homeassistant.util.unit_conversion import EnergyConverter

    _ENERGY_UNIT_CLASS: str | None = getattr(EnergyConverter, "UNIT_CLASS", None)
except ImportError:  # pragma: no cover - older Home Assistant
    _ENERGY_UNIT_CLASS = None

_LOGGER = logging.getLogger(__name__)

_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?")
_MINUTES_PER_DAY = 24 * 60


@dataclass(frozen=True)
class _Stream:
    """One statistic and the APS reading fields that feed it."""

    key: str
    name: str
    fields: tuple[str, ...]


STREAMS: tuple[_Stream, ...] = (
    _Stream("consumption", "APS Energy Consumption", ("totalUsage", "usage")),
    _Stream("on_peak", "APS On-Peak Consumption", ("onPeakUsage",)),
    _Stream("off_peak", "APS Off-Peak Consumption", ("offPeakUsage",)),
    _Stream("super_off_peak", "APS Super Off-Peak Consumption", ("superOffPeakUsage",)),
)


def _get(item: dict, field: str) -> Any:
    """Read a field from an APS item, ignoring the case of its name."""
    if field in item:
        return item[field]
    lowered = field.lower()
    for key, value in item.items():
        if isinstance(key, str) and key.lower() == lowered:
            return value
    return None


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _minute_of_day(label: Any) -> int | None:
    """Minutes after midnight in a time label such as "01:00 AM" or "13:15"."""
    match = _TIME_RE.search(str(label or ""))
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    meridiem = (match.group(3) or "").upper()
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "PM" else 0)
    if hour > 23 or minute > 59:
        return None
    return hour * 60 + minute


def hourly_buckets(response: dict) -> dict[str, dict[int, float]]:
    """Sum one day's readings into hours of the day (0-23), per statistic.

    APS labels each reading with a clock time. Readings may be labelled by the
    start of their interval (12:00 AM, 1:00 AM, ... 11:00 PM) or by its end
    (1:00 AM, ... 11:00 PM, 12:00 AM): the label of the first reading tells the
    two apart, since a day's first interval starts at midnight.
    """
    series = _get(response, "series") or []
    if not isinstance(series, list):
        return {}

    readings: list[tuple[int, dict]] = []
    for item in series:
        if not isinstance(item, dict):
            continue
        minute = _minute_of_day(_get(item, "readTime"))
        if minute is None:
            minute = _minute_of_day(_get(item, "date"))
        if minute is not None:
            readings.append((minute, item))
    if not readings:
        return {}

    period = int(_number(_get(response, "periodicity")) or 0)
    if period <= 0 or _MINUTES_PER_DAY % period:
        period = 60
    labelled_by_end = readings[0][0] != 0

    buckets: dict[str, dict[int, float]] = {stream.key: {} for stream in STREAMS}
    for minute, item in readings:
        if labelled_by_end:
            # The last reading of the day ends at midnight, labelled 12:00 AM.
            start = (minute or _MINUTES_PER_DAY) - period
        else:
            start = minute
        if not 0 <= start < _MINUTES_PER_DAY:
            continue
        hour = start // 60
        for stream in STREAMS:
            for field in stream.fields:
                value = _number(_get(item, field))
                if value is not None:
                    hours = buckets[stream.key]
                    hours[hour] = hours.get(hour, 0.0) + value
                    break
    return buckets


def _published_days(usage: APSUsageData) -> list[date]:
    """Days in the daily series that APS has published usage for."""
    days: set[date] = set()
    for item in usage.series:
        if not isinstance(item, dict):
            continue
        usage_kwh = _number(_get(item, "totalUsage"))
        if usage_kwh is None:
            usage_kwh = _number(_get(item, "totalDailyUsage"))
        if usage_kwh is None:
            continue
        try:
            days.add(date.fromisoformat(str(_get(item, "date"))[:10]))
        except ValueError:
            continue
    return sorted(days)


def _metadata(statistic_id: str, name: str) -> StatisticMetaData:
    metadata: dict[str, Any] = {
        "has_sum": True,
        "name": name,
        "source": DOMAIN,
        "statistic_id": statistic_id,
        "unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR,
    }
    if StatisticMeanType is not None:
        metadata["mean_type"] = StatisticMeanType.NONE
    else:  # pragma: no cover - older Home Assistant
        metadata["has_mean"] = False
    if _ENERGY_UNIT_CLASS and "unit_class" in StatisticMetaData.__annotations__:
        metadata["unit_class"] = _ENERGY_UNIT_CLASS
    return StatisticMetaData(**metadata)


class APSStatistics:
    """Imports APS hourly usage into Home Assistant's long-term statistics."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: APSUsageAPI,
        rates: Callable[[], Mapping[str, float]] | None = None,
    ) -> None:
        self.hass = hass
        self.api = api
        self._rates = rates
        self._lock = asyncio.Lock()
        self._logged_sample = False

    def statistic_id(self, account_id: str, key: str) -> str:
        account = re.sub(r"[^a-z0-9]", "", account_id.lower()) or "account"
        return f"{DOMAIN}:{account}_{key}"

    async def async_update(self, usage: APSUsageData) -> None:
        """Import every complete day that is not in the statistics yet."""
        if self._lock.locked():
            return  # The previous import is still running.
        async with self._lock:
            try:
                await self._update(usage)
            except Exception:  # never let the import break the sensors
                _LOGGER.exception("APS: Hourly statistics import failed")
            if self._rates is not None and usage.account_id:
                try:
                    await async_update_cost(
                        self.hass,
                        self._cost_ids(usage.account_id),
                        self._rates(),
                    )
                except Exception:
                    _LOGGER.exception("APS: Hourly cost statistics failed")
            if not self._logged_sample and _LOGGER.isEnabledFor(logging.DEBUG):
                await self._log_newest_day(usage)

    def _cost_ids(self, account_id: str) -> dict[str, str]:
        return {
            key: self.statistic_id(account_id, key) for key in (COST_KEY, *PERIOD_KEYS)
        }

    async def async_reprice(self, account_id: str) -> None:
        """Clear the cost statistic and price all imported usage again."""
        if self._rates is None or not account_id:
            return
        async with self._lock:
            ids = self._cost_ids(account_id)
            await async_clear_cost(self.hass, ids[COST_KEY])
            await async_update_cost(self.hass, ids, self._rates())

    async def _log_newest_day(self, usage: APSUsageData) -> None:
        """With debug logging on, log the fields APS sends for the newest day.

        This shows whether APS sends dollar amounts alongside the kWh, so it runs
        once per start even when no day is waiting to import.
        """
        today = datetime.now(APS_TZ).date()
        published = [day for day in _published_days(usage) if day < today]
        if not published:
            return
        try:
            response = await self.api.get_hourly_usage(published[-1])
        except Exception as err:  # noqa: BLE001 - only a diagnostic
            _LOGGER.debug("APS: could not fetch a sample hourly response: %s", err)
            return
        self._log_sample(published[-1], response)

    async def _update(self, usage: APSUsageData) -> None:
        account_id = usage.account_id
        if not account_id:
            return
        today = datetime.now(APS_TZ).date()
        published = [day for day in _published_days(usage) if day < today]
        if not published:
            return

        # All three statistics are written together, so the total's last hour
        # says where the import stopped.
        consumption_id = self.statistic_id(account_id, "consumption")
        last = await self._last_rows(account_id)
        if consumption_id in last:
            last_day = datetime.fromtimestamp(last[consumption_id]["start"], APS_TZ)
            first_day = last_day.date() + timedelta(days=1)
        else:
            first_day = published[-1] - timedelta(days=STATS_BACKFILL_DAYS - 1)

        days = [day for day in published if day >= first_day]
        if not days:
            return

        sums = {
            stream.key: float(
                last.get(self.statistic_id(account_id, stream.key), {}).get("sum")
                or 0.0
            )
            for stream in STREAMS
        }
        rows: dict[str, list[StatisticData]] = {stream.key: [] for stream in STREAMS}
        newest = published[-1]

        for day in days:
            response = await self.api.get_hourly_usage(day)
            if not self._logged_sample:
                self._log_sample(day, response)
            buckets = hourly_buckets(response)
            hours = {hour for per_hour in buckets.values() for hour in per_hour}
            if not hours:
                series = _get(response, "series")
                _LOGGER.debug(
                    "APS: no hourly readings for %s: returnCode %s, returnMessage %s, "
                    "%d series items, first item %s",
                    day,
                    _get(response, "returnCode"),
                    _get(response, "returnMessage"),
                    len(series) if isinstance(series, list) else 0,
                    series[0] if isinstance(series, list) and series else None,
                )
            if len(hours) < 24 and (newest - day).days < STATS_INCOMPLETE_GRACE_DAYS:
                _LOGGER.debug(
                    "APS: %s has %d of 24 hours so far; importing it later",
                    day,
                    len(hours),
                )
                break
            if len(hours) < 24:
                _LOGGER.warning(
                    "APS: %s has only %d of 24 hourly readings; importing them",
                    day,
                    len(hours),
                )
            day_start = datetime(day.year, day.month, day.day, tzinfo=APS_TZ)
            for stream in STREAMS:
                for hour, kwh in sorted(buckets.get(stream.key, {}).items()):
                    sums[stream.key] += kwh
                    rows[stream.key].append(
                        StatisticData(
                            start=day_start + timedelta(hours=hour),
                            state=round(kwh, 3),
                            sum=round(sums[stream.key], 3),
                        )
                    )
            # Keep each run short, and write as we go so a failure loses little.
            self._write(account_id, rows)
            rows = {stream.key: [] for stream in STREAMS}
            await asyncio.sleep(STATS_REQUEST_DELAY_SECONDS)

        self._write(account_id, rows)

    def _write(self, account_id: str, rows: dict[str, list[StatisticData]]) -> None:
        for stream in STREAMS:
            if rows[stream.key]:
                statistic_id = self.statistic_id(account_id, stream.key)
                async_add_external_statistics(
                    self.hass, _metadata(statistic_id, stream.name), rows[stream.key]
                )

    async def _last_rows(self, account_id: str) -> dict[str, dict]:
        """The newest row of each statistic, with its start as a timestamp."""
        result: dict[str, dict] = {}
        for stream in STREAMS:
            statistic_id = self.statistic_id(account_id, stream.key)
            found = await get_instance(self.hass).async_add_executor_job(
                get_last_statistics, self.hass, 1, statistic_id, True, {"sum"}
            )
            if found and found.get(statistic_id):
                row = dict(found[statistic_id][0])
                start = row["start"]
                if isinstance(start, datetime):  # older Home Assistant
                    row["start"] = dt_util.as_utc(start).timestamp()
                result[statistic_id] = row
        return result

    def _log_sample(self, day: date, response: dict) -> None:
        """Log the shape of one hourly response, to see every field APS sends."""
        self._logged_sample = True
        series = _get(response, "series") or []
        if not isinstance(series, list):
            series = []
        # A reading with usage shows the most filled-in fields.
        sample = next(
            (
                item
                for item in series
                if isinstance(item, dict) and _number(_get(item, "totalUsage"))
            ),
            series[0] if series else {},
        )
        _LOGGER.debug(
            "APS: hourly response for %s: top-level fields %s, %d readings, "
            "sample reading %s",
            day,
            {k: v for k, v in response.items() if k != "series"},
            len(series),
            sample,
        )
