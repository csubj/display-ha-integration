"""Notify entity: send text to a displayd panel from automations."""

from __future__ import annotations

from typing import Any

from homeassistant.components.notify import NotifyEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import DisplaydError
from .const import KEY_NOTIFY
from .coordinator import DisplaydCoordinator
from .entity import DisplaydPanelEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one notify entity per panel."""
    coordinator: DisplaydCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        DisplaydNotify(coordinator, panel.name)
        for panel in coordinator.data.panels.values()
    )


class DisplaydNotify(DisplaydPanelEntity, NotifyEntity):
    """Draw a message on a panel via notify.send_message.

    The entity id is the device name, so an automation targets
    ``notify.pixoo_64``. Extra keys in the action's ``data`` (``color``,
    ``align``, ``scroll``, ``speed``, ``duration_seconds``) are passed through
    to displayd when the caller sends them.
    """

    _attr_name = None

    def __init__(self, coordinator: DisplaydCoordinator, panel: str) -> None:
        """Initialize the notify entity."""
        super().__init__(coordinator, panel, entity_key=KEY_NOTIFY)

    async def async_send_message(
        self, message: str, title: str | None = None, **kwargs: Any
    ) -> None:
        """Draw the message on the panel."""
        text = message if message else (title or "")
        try:
            await self.coordinator.client.async_send_text(
                self._panel,
                text=text,
                color=kwargs.get("color"),
                align=kwargs.get("align"),
                scroll=kwargs.get("scroll"),
                speed=kwargs.get("speed"),
                duration_seconds=kwargs.get("duration_seconds"),
            )
        except DisplaydError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
