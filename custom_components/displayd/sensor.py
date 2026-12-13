"""Idle-state sensor for displayd panels."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import KEY_BUS, KEY_IDLE, SPECIAL_OFF
from .coordinator import DisplaydCoordinator
from .entity import DisplaydPanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the idle-state and bus-session sensors."""
    coordinator: DisplaydCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        DisplaydIdle(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
    )
    async_add_entities(
        DisplaydBus(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
        if panel.has_bus
    )


class DisplaydIdle(DisplaydPanelEntity, SensorEntity):
    """What the panel's weather idle loop is showing."""

    _attr_name = "Showing"
    _attr_icon = "mdi:image-frame"

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, panel, entity_key=KEY_IDLE)

    @property
    def available(self) -> bool:
        """Only meaningful when displayd runs an idle loop for the panel."""
        panel = self.panel_state
        return super().available and panel is not None and panel.has_idle

    @property
    def native_value(self) -> str | None:
        """Return the idle image or special currently painted."""
        panel = self.panel_state
        if panel is None or panel.idle is None:
            return None
        showing = panel.idle.get("showing")
        if isinstance(showing, str) and showing:
            return showing
        return SPECIAL_OFF

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the idle loop detail displayd reports."""
        panel = self.panel_state
        if panel is None or panel.idle is None:
            return {}
        idle = panel.idle
        attrs: dict[str, Any] = {
            "special": idle.get("special"),
            "special_until": idle.get("special_until"),
            "special_random": idle.get("special_random", False),
            "daylight": idle.get("daylight"),
            "next_sun_event": idle.get("next_sun_event"),
            "held_until": idle.get("held_until"),
            "holiday": idle.get("holiday"),
            "holidays": idle.get("holidays", []),
            "specials": panel.specials,
            "session": idle.get("session"),
            "transient_until": idle.get("transient_until"),
            "delivery": idle.get("delivery"),
            "fallback_reason": idle.get("fallback_reason"),
            "hosted_backoff_until": idle.get("hosted_backoff_until"),
        }
        return {k: v for k, v in attrs.items() if v is not None}


class DisplaydBus(DisplaydPanelEntity, SensorEntity):
    """The transit board session displayd is running for the panel."""

    _attr_name = "Bus"
    _attr_icon = "mdi:bus-clock"

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, panel, entity_key=KEY_BUS)

    @property
    def available(self) -> bool:
        """Only meaningful when displayd runs bus boards for the panel."""
        panel = self.panel_state
        return super().available and panel is not None and panel.has_bus

    @property
    def native_value(self) -> str | None:
        """Return the board being shown, or 'off' when no session runs."""
        panel = self.panel_state
        if panel is None or panel.bus is None:
            return None
        if panel.bus.get("active"):
            board = panel.bus.get("board")
            if isinstance(board, str) and board:
                return board
        return SPECIAL_OFF

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the session detail displayd reports."""
        panel = self.panel_state
        if panel is None or panel.bus is None:
            return {}
        bus = panel.bus
        attrs: dict[str, Any] = {
            "boards": bus.get("boards", []),
            "until": bus.get("until"),
            "suspended_until": bus.get("suspended_until"),
            "last_paint": bus.get("last_paint"),
            "last_error": bus.get("last_error"),
            "data_age_seconds": bus.get("data_age_seconds"),
            "clock_offset_ms": bus.get("clock_offset_ms"),
            "delivery": bus.get("delivery"),
            "fallback_reason": bus.get("fallback_reason"),
            "hosted_backoff_until": bus.get("hosted_backoff_until"),
        }
        return {k: v for k, v in attrs.items() if v is not None}
