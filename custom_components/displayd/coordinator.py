"""Coordinator that polls displayd for panel state."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    DisplaydAuthError,
    DisplaydClient,
    DisplaydConnectionError,
    DisplaydError,
    DisplaydNotFoundError,
)
from .const import (
    CONF_PROBE,
    CONF_SCAN_INTERVAL,
    DEFAULT_PROBE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
)


@dataclass
class PanelState:
    """Everything known about one panel."""

    name: str
    kind: str = "unknown"
    online: bool = False
    error: str | None = None
    idle: dict[str, Any] | None = None
    bus: dict[str, Any] | None = None

    @property
    def has_idle(self) -> bool:
        """Return True when displayd runs a weather idle loop for this panel."""
        return self.idle is not None

    @property
    def specials(self) -> list[str]:
        """Return the triggerable conditions for this panel."""
        if not self.idle:
            return []
        specials = self.idle.get("specials")
        return (
            [s for s in specials if isinstance(s, str)]
            if isinstance(specials, list)
            else []
        )

    @property
    def has_bus(self) -> bool:
        """Return True when displayd runs bus boards for this panel."""
        return self.bus is not None


@dataclass
class DisplaydData:
    """Coordinator payload."""

    panels: dict[str, PanelState] = field(default_factory=dict)

    def panel(self, name: str) -> PanelState | None:
        """Return one panel's state."""
        return self.panels.get(name)


class DisplaydCoordinator(DataUpdateCoordinator[DisplaydData]):
    """Poll displayd and its panels."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: DisplaydClient,
    ) -> None:
        """Initialize the coordinator."""
        options = entry.options
        scan_interval = options.get(CONF_SCAN_INTERVAL)
        if not isinstance(scan_interval, int) or scan_interval < 1:
            scan_interval = entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        probe = options.get(CONF_PROBE, DEFAULT_PROBE)
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
            always_update=True,
        )
        self.client = client
        self._probe = bool(probe)

    async def _async_update_data(self) -> DisplaydData:
        """Fetch the panel list and per-panel state."""
        try:
            devices = await self.client.async_devices(probe=self._probe)
        except DisplaydAuthError as err:
            raise ConfigEntryAuthFailed(f"displayd rejected the token: {err}") from err
        except DisplaydConnectionError as err:
            raise UpdateFailed(str(err)) from err
        except DisplaydError as err:
            raise UpdateFailed(f"displayd error: {err}") from err

        data = DisplaydData()
        for device in devices:
            if not isinstance(device, dict):
                continue
            name = device.get("name")
            if not isinstance(name, str) or not name:
                continue
            panel = PanelState(
                name=name,
                kind=str(device.get("kind") or "unknown"),
                online=bool(device.get("online")),
                error=device.get("error")
                if isinstance(device.get("error"), str)
                else None,
            )
            data.panels[name] = panel

        for panel in data.panels.values():
            try:
                panel.idle = await self.client.async_idle_status(panel.name)
            except DisplaydNotFoundError:
                panel.idle = None
            except DisplaydError as err:
                LOGGER.debug("idle status for %s unavailable: %s", panel.name, err)
                panel.idle = None

        for panel in data.panels.values():
            try:
                panel.bus = await self.client.async_bus_status(panel.name)
            except DisplaydNotFoundError:
                panel.bus = None
            except DisplaydError as err:
                LOGGER.debug("bus status for %s unavailable: %s", panel.name, err)
                panel.bus = None

        return data
