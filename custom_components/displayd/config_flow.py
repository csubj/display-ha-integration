"""Config and options flow for displayd."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    DisplaydAuthError,
    DisplaydClient,
    DisplaydConnectionError,
    DisplaydError,
)
from .const import (
    CONF_PROBE,
    CONF_SCAN_INTERVAL,
    CONF_SPECIAL_MINUTES,
    CONF_TOKEN,
    CONF_URL,
    DEFAULT_PROBE,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SPECIAL_MINUTES,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_SPECIAL_MINUTES,
    MIN_SCAN_INTERVAL,
)

# The schemas are converted to JSON for the frontend, so every value has to be
# a selector or a voluptuous_serialize-compatible validator. cv.url is a plain
# function and breaks that conversion, hence the TextSelector plus the explicit
# scheme check in _normalize_url.
STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
        vol.Optional(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)

REAUTH_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


def _normalize_url(value: str) -> str:
    """Return the base URL, or raise ValueError for something unusable."""
    url = value.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"{value!r} is not an absolute http(s) URL")
    return url


def _options_schema() -> vol.Schema:
    """Return the options schema."""
    return vol.Schema(
        {
            vol.Optional(CONF_SCAN_INTERVAL): vol.All(
                NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Coerce(int),
            ),
            vol.Optional(CONF_PROBE): BooleanSelector(),
            vol.Optional(CONF_SPECIAL_MINUTES): vol.All(
                NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=MAX_SPECIAL_MINUTES,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Coerce(int),
            ),
        }
    )


async def _async_validate(
    hass: HomeAssistant, url: str, token: str | None
) -> list[dict[str, Any]]:
    """Prove the URL and token work by listing the panels."""
    client = DisplaydClient(async_get_clientsession(hass), url, token)
    return await client.async_validate()


def _unique_id(url: str) -> str:
    """Derive a stable unique id from the base URL."""
    parsed = urlparse(url)
    host = (parsed.hostname or url).lower()
    port = f":{parsed.port}" if parsed.port else ""
    scheme = parsed.scheme or "http"
    return f"{scheme}://{host}{port}"


def _title(url: str) -> str:
    """Derive a friendly title from the URL."""
    parsed = urlparse(url)
    host = parsed.hostname or url
    return f"displayd ({host})"


class DisplaydConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the displayd config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the displayd URL and API token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input.get(CONF_TOKEN) or None
            try:
                url = _normalize_url(user_input[CONF_URL])
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                try:
                    await _async_validate(self.hass, url, token)
                except DisplaydAuthError:
                    errors["base"] = "invalid_auth"
                except DisplaydConnectionError:
                    errors["base"] = "cannot_connect"
                except DisplaydError:
                    errors["base"] = "unknown"
                else:
                    await self.async_set_unique_id(_unique_id(url))
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=_title(url),
                        data={CONF_URL: url, CONF_TOKEN: token},
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start a reauth when the token stops working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new token."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()
        if user_input is not None:
            token = user_input.get(CONF_TOKEN) or None
            try:
                await _async_validate(self.hass, reauth_entry.data[CONF_URL], token)
            except DisplaydAuthError:
                errors["base"] = "invalid_auth"
            except DisplaydConnectionError:
                errors["base"] = "cannot_connect"
            except DisplaydError:
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data={**reauth_entry.data, CONF_TOKEN: token},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                REAUTH_SCHEMA,
                {CONF_TOKEN: reauth_entry.data.get(CONF_TOKEN)},
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        """Return the options flow."""
        return DisplaydOptionsFlow()


class DisplaydOptionsFlow(OptionsFlow):
    """Tune polling and the special duration."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        defaults = {
            CONF_SCAN_INTERVAL: options.get(
                CONF_SCAN_INTERVAL,
                self.config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ),
            CONF_PROBE: options.get(CONF_PROBE, DEFAULT_PROBE),
            CONF_SPECIAL_MINUTES: options.get(
                CONF_SPECIAL_MINUTES, DEFAULT_SPECIAL_MINUTES
            ),
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _options_schema(), defaults
            ),
        )
