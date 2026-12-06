"""Tests for the displayd config flow."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from custom_components.displayd.const import CONF_TOKEN, CONF_URL, DOMAIN

from .conftest import BASE_URL, DEVICES


async def test_user_flow_creates_entry(hass, aioclient_mock):
    """A reachable displayd with no token creates an entry."""
    aioclient_mock.get(f"{BASE_URL}/healthz", json={"status": "ok"})
    aioclient_mock.get(f"{BASE_URL}/v1/devices", json=DEVICES)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_URL: BASE_URL, CONF_TOKEN: None}
    assert result["title"] == "displayd (displayd.test)"


async def test_user_flow_rejects_bad_token(hass, aioclient_mock):
    """A rejected token shows the invalid_auth error."""
    aioclient_mock.get(f"{BASE_URL}/healthz", json={"status": "ok"})
    aioclient_mock.get(
        f"{BASE_URL}/v1/devices", status=401, json={"error": "bad token"}
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL, CONF_TOKEN: "nope"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass, aioclient_mock):
    """An unreachable host shows the cannot_connect error."""
    aioclient_mock.get(f"{BASE_URL}/healthz", exc=aiohttp.ClientError("boom"))

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_aborts_on_duplicate(hass, aioclient_mock):
    """The same URL cannot be added twice."""
    aioclient_mock.get(f"{BASE_URL}/healthz", json={"status": "ok"})
    aioclient_mock.get(f"{BASE_URL}/v1/devices", json=DEVICES)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL}
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: f"{BASE_URL}/"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(hass, mock_displayd, config_entry):
    """The options flow stores polling settings."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 120, "probe": False, "special_minutes": 45},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options["scan_interval"] == 120
    assert config_entry.options["probe"] is False
    assert config_entry.options["special_minutes"] == 45


@pytest.mark.parametrize("interval", [1, 4000])
async def test_options_flow_rejects_out_of_range(
    hass, mock_displayd, config_entry, interval
):
    """The poll interval stays inside displayd-friendly bounds."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {"scan_interval": interval}
        )
