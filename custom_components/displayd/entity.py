"""Base entity for displayd panels."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DisplaydCoordinator, PanelState


def panel_identifier(entry_id: str, panel: str) -> str:
    """Return the device-registry identifier for a panel."""
    return f"{entry_id}:{panel}"


class DisplaydPanelEntity(CoordinatorEntity[DisplaydCoordinator]):
    """An entity bound to one displayd panel."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DisplaydCoordinator,
        panel: str,
        *,
        entity_key: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._panel = panel
        self._attr_unique_id = (
            f"{coordinator.config_entry.entry_id}_{panel}_{entity_key}"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={
                (DOMAIN, panel_identifier(coordinator.config_entry.entry_id, panel))
            },
            name=panel,
            manufacturer="displayd",
            model=self.panel_state.kind if self.panel_state else "panel",
            configuration_url=coordinator.client.base_url,
        )

    @property
    def panel_state(self) -> PanelState | None:
        """Return the current panel state."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.panel(self._panel)

    @property
    def available(self) -> bool:
        """Return True when displayd reports the panel."""
        panel = self.panel_state
        return super().available and panel is not None and panel.online
