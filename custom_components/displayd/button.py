"""Clear button for displayd panels."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import DisplaydError
from .const import KEY_CLEAR
from .coordinator import DisplaydCoordinator
from .entity import DisplaydPanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one clear button per panel."""
    coordinator: DisplaydCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        DisplaydClear(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
    )


class DisplaydClear(DisplaydPanelEntity, ButtonEntity):
    """Dismiss the current message or blank the panel."""

    _attr_name = "Clear"
    _attr_icon = "mdi:close-box-outline"

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the button."""
        super().__init__(coordinator, panel, entity_key=KEY_CLEAR)

    async def async_press(self) -> None:
        """Clear the panel."""
        try:
            await self.coordinator.client.async_clear(self._panel)
        except DisplaydError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
