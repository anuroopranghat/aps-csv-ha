"""Setting up the integration imports hourly statistics in the background."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aps_usage.api import APS_TZ, APSUsageData
from custom_components.aps_usage.const import DOMAIN

from .test_statistics import ACCOUNT, TOTAL, _day_response, _rows


async def test_setup_imports_statistics(
    recorder_mock, enable_custom_integrations, hass: HomeAssistant
):
    today = datetime.now(APS_TZ).date()
    days = [today - timedelta(days=n) for n in (2, 1)]
    usage = APSUsageData(
        [{"date": d.isoformat(), "totalUsage": 24} for d in days],
        [],
        ACCOUNT,
        "sa",
        "sp",
        "premise",
        "address",
    )

    async def hourly(day: date) -> dict:
        return _day_response()

    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_USERNAME: "user", CONF_PASSWORD: "pass"}
    )
    entry.add_to_hass(hass)
    api_path = "custom_components.aps_usage.APSUsageAPI"
    with (
        patch(f"{api_path}.get_daily_usage", AsyncMock(return_value=usage)),
        patch(f"{api_path}.get_financial_data", AsyncMock(return_value={})),
        patch(f"{api_path}.get_hourly_usage", side_effect=hourly),
        patch("custom_components.aps_usage.statistics.STATS_REQUEST_DELAY_SECONDS", 0),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.aps_yesterday_kwh") is not None
    rows = await _rows(hass, TOTAL)
    assert len(rows) == 48

    assert await hass.config_entries.async_unload(entry.entry_id)
