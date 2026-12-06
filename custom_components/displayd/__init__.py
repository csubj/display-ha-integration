"""Set up displayd panels in Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DisplaydClient, DisplaydError
from .const import CONF_TOKEN, CONF_URL, DOMAIN, PLATFORMS
from .coordinator import DisplaydCoordinator
from .services import async_register_services, async_unregister_services

type DisplaydConfigEntry = ConfigEntry[DisplaydRuntime]


@dataclass
class DisplaydRuntime:
    """Everything a loaded displayd entry owns."""

    client: DisplaydClient
    coordinator: DisplaydCoordinator
    panels: list[str] = field(default_factory=list)


async def async_setup_entry(hass: HomeAssistant, entry: DisplaydConfigEntry) -> bool:
    """Set up displayd from a config entry."""
    client = DisplaydClient(
        async_get_clientsession(hass),
        entry.data[CONF_URL],
        entry.data.get(CONF_TOKEN),
    )
    coordinator = DisplaydCoordinator(hass, entry, client)
    try:
        await coordinator.async_config_entry_first_refresh()
    except DisplaydError as err:
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = DisplaydRuntime(
        client=client,
        coordinator=coordinator,
        panels=list(coordinator.data.panels),
    )
    if not entry.runtime_data.panels:
        raise ConfigEntryNotReady(f"displayd at {client.base_url} reports no panels")

    await hass.config_entries.async_forward_entry_setups(
        entry, [Platform(platform) for platform in PLATFORMS]
    )
    async_register_services(hass)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DisplaydConfigEntry) -> bool:
    """Unload a displayd entry."""
    unloaded = await hass.config_entries.async_unload_platforms(
        entry, [Platform(platform) for platform in PLATFORMS]
    )
    remaining = [
        other
        for other in hass.config_entries.async_entries(DOMAIN)
        if other.entry_id != entry.entry_id and other.state is ConfigEntryState.LOADED
    ]
    if unloaded and not remaining:
        async_unregister_services(hass)
    return unloaded


async def _async_reload_entry(hass: HomeAssistant, entry: DisplaydConfigEntry) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register services early so YAML automations validate before setup."""
    async_register_services(hass)
    return True


__all__ = ["DOMAIN", "DisplaydConfigEntry", "DisplaydRuntime"]
