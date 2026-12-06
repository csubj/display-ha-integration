"""Diagnostics support for displayd."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN, DOMAIN

TO_REDACT = {CONF_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a displayd config entry."""
    runtime = entry.runtime_data
    panels: dict[str, Any] = {}
    if runtime is not None and runtime.coordinator.data is not None:
        for name, panel in runtime.coordinator.data.panels.items():
            panels[name] = {
                "kind": panel.kind,
                "online": panel.online,
                "error": panel.error,
                "idle": panel.idle,
            }

    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
            "title": entry.title,
        },
        "domain": DOMAIN,
        "panels": panels,
    }
