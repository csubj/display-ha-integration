"""Brightness control for displayd panels."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import DisplaydError
from .const import KEY_BRIGHTNESS
from .coordinator import DisplaydCoordinator
from .entity import DisplaydPanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one brightness number per panel."""
    coordinator: DisplaydCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        DisplaydBrightness(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
    )


class DisplaydBrightness(DisplaydPanelEntity, NumberEntity, RestoreEntity):
    """Backlight level, 0-100.

    displayd does not report the current backlight, so the entity restores the
    last value it set and is optimistic after a write.
    """

    _attr_name = "Brightness"
    _attr_icon = "mdi:brightness-6"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = "%"
    _attr_assumed_state = True

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the number."""
        super().__init__(coordinator, panel, entity_key=KEY_BRIGHTNESS)
        self._attr_native_value: float | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last brightness we set."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            try:
                self._attr_native_value = float(last.state)
            except (TypeError, ValueError):
                self._attr_native_value = None

    async def async_set_native_value(self, value: float) -> None:
        """Set the backlight."""
        percent = round(value)
        await self._async_call(
            self.coordinator.client.async_set_brightness(self._panel, percent)
        )
        self._attr_native_value = percent
        self.async_write_ha_state()

    async def _async_call(self, coro: Any) -> None:
        """Run a client call and translate failures into HA errors."""
        try:
            await coro
        except DisplaydError as err:
            raise HomeAssistantError(str(err)) from err
