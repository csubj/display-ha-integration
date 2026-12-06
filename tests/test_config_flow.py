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


def test_flow_schemas_serialize():
    """Every schema the frontend receives must convert to JSON.

    A validator voluptuous_serialize cannot handle (cv.url used to be one)
    makes the HTTP flow endpoint return a bare 500 instead of the form.
    """
    import voluptuous_serialize
    from homeassistant.helpers import config_validation as cv

    from custom_components.displayd.config_flow import (
        REAUTH_SCHEMA,
        STEP_USER_SCHEMA,
        _options_schema,
    )

    for schema in (STEP_USER_SCHEMA, REAUTH_SCHEMA, _options_schema()):
        converted = voluptuous_serialize.convert(
            schema, custom_serializer=cv.custom_serializer
        )
        assert converted


async def test_user_flow_rejects_bad_url(hass):
    """A URL without a scheme or host is refused before any request."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "displayd.test"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_url"}


async def test_reauth_flow_updates_token(hass, mock_displayd, config_entry):
    """A rejected token can be replaced without removing the entry."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_REAUTH,
            "entry_id": config_entry.entry_id,
        },
        data=config_entry.data,
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "new-token"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_TOKEN] == "new-token"


async def test_flow_endpoint_returns_form(hass, hass_client):
    """The HTTP endpoint the UI calls answers with a serialized form."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "config", {})
    client = await hass_client()
    response = await client.post(
        "/api/config/config_entries/flow", json={"handler": DOMAIN}
    )
    assert response.status == 200
    body = await response.json()
    assert body["type"] == "form"
    assert body["step_id"] == "user"
    assert [field["name"] for field in body["data_schema"]] == ["url", "token"]
