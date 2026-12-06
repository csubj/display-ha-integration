"""Special-condition select for displayd panels."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import DisplaydError, DisplaydRequestError
from .const import (
    CONF_SPECIAL_MINUTES,
    DEFAULT_SPECIAL_MINUTES,
    KEY_SPECIAL,
    SPECIAL_OFF,
)
from .coordinator import DisplaydCoordinator
from .entity import DisplaydPanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a special-condition select for every panel with an idle loop."""
    coordinator: DisplaydCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        DisplaydSpecialSelect(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
        if panel.has_idle
    )


class DisplaydSpecialSelect(DisplaydPanelEntity, SelectEntity):
    """Trigger an animation-set special (or a holiday) and cancel it again."""

    _attr_name = "Special"
    _attr_icon = "mdi:star-four-points"

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the select."""
        super().__init__(coordinator, panel, entity_key=KEY_SPECIAL)

    @property
    def available(self) -> bool:
        """Only meaningful when displayd runs an idle loop for the panel."""
        panel = self.panel_state
        return super().available and panel is not None and panel.has_idle

    @property
    def options(self) -> list[str]:
        """Return the triggerable conditions plus 'off'."""
        panel = self.panel_state
        conditions: list[str] = []
        if panel is not None and panel.idle is not None:
            holidays = panel.idle.get("holidays")
            if isinstance(holidays, list):
                conditions.extend(h for h in holidays if isinstance(h, str))
            conditions.extend(panel.specials)
        seen: list[str] = []
        for condition in conditions:
            if condition not in seen:
                seen.append(condition)
        return [*seen, SPECIAL_OFF]

    @property
    def current_option(self) -> str | None:
        """Return the special that is up, or 'off'."""
        panel = self.panel_state
        if panel is None or panel.idle is None:
            return None
        special = panel.idle.get("special")
        if isinstance(special, str) and special:
            return special
        return SPECIAL_OFF

    async def async_select_option(self, option: str) -> None:
        """Trigger a special, or cancel the current one."""
        client = self.coordinator.client
        try:
            if option == SPECIAL_OFF:
                await client.async_cancel_special(self._panel)
            else:
                minutes = self.coordinator.config_entry.options.get(
                    CONF_SPECIAL_MINUTES, DEFAULT_SPECIAL_MINUTES
                )
                await client.async_trigger_special(self._panel, option, int(minutes))
        except DisplaydRequestError as err:
            raise HomeAssistantError(
                f"displayd rejected condition {option!r}: {err}"
            ) from err
        except DisplaydError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
