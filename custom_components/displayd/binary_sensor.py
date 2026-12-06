"""Connectivity binary sensor for displayd panels."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import KEY_CONNECTIVITY
from .coordinator import DisplaydCoordinator
from .entity import DisplaydPanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one connectivity sensor per panel."""
    coordinator: DisplaydCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        DisplaydConnectivity(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
    )


class DisplaydConnectivity(DisplaydPanelEntity, BinarySensorEntity):
    """Reachability of a panel, as displayd sees it."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_name = "Connectivity"

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, panel, entity_key=KEY_CONNECTIVITY)

    @property
    def is_on(self) -> bool:
        """Return True when the panel answers displayd."""
        panel = self.panel_state
        return bool(panel and panel.online)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the probe failure and the panel driver kind."""
        panel = self.panel_state
        if panel is None:
            return {}
        return {"kind": panel.kind, "error": panel.error}
