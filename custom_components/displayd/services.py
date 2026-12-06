"""Services that let Home Assistant automations drive displayd panels.

Every service accepts either a ``device_id`` (the Home Assistant device created
for a panel), a ``panel`` name, or neither — in which case it applies to every
panel of every configured displayd instance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .api import DisplaydClient, DisplaydError
from .const import (
    ALIGNMENTS,
    ATTR_ALIGN,
    ATTR_BOARD,
    ATTR_COLOR,
    ATTR_CONDITION,
    ATTR_CONFIG_ENTRY,
    ATTR_DURATION_MINUTES,
    ATTR_DURATION_SECONDS,
    ATTR_FONT,
    ATTR_FRAME_DELAY_MS,
    ATTR_FRAMES,
    ATTR_ICON,
    ATTR_PANEL,
    ATTR_PERCENT,
    ATTR_REPEAT,
    ATTR_SCROLL,
    ATTR_SPEED,
    ATTR_STACK,
    ATTR_TEXT,
    ATTR_URL,
    ATTR_WAKEUP,
    DOMAIN,
    MAX_SPECIAL_MINUTES,
    SERVICE_CANCEL_SPECIAL,
    SERVICE_CLEAR,
    SERVICE_PLAY_GIF,
    SERVICE_SEND_FRAMES,
    SERVICE_SEND_TEXT,
    SERVICE_SET_BRIGHTNESS,
    SERVICE_START_BUS,
    SERVICE_STOP_BUS,
    SERVICE_TRIGGER_SPECIAL,
)

ATTR_DEVICE_ID = "device_id"


@dataclass
class _Target:
    """A resolved (displayd instance, panel) pair."""

    client: DisplaydClient
    panel: str


def _runtimes(hass: HomeAssistant) -> dict[str, Any]:
    """Return entry_id -> runtime for every loaded displayd instance."""
    runtimes: dict[str, Any] = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        runtime = getattr(entry, "runtime_data", None)
        if runtime is not None:
            runtimes[entry.entry_id] = runtime
    return runtimes


def _panels_for_entry(runtime: Any) -> list[str]:
    """Return the panel names of one instance."""
    return list(runtime.panels)


def _resolve(hass: HomeAssistant, call: ServiceCall) -> list[_Target]:
    """Turn the call's target into concrete panels."""
    runtimes = _runtimes(hass)
    if not runtimes:
        raise ServiceValidationError("no displayd instance is configured")

    device_ids = call.data.get(ATTR_DEVICE_ID)
    panel = call.data.get(ATTR_PANEL)
    entry_id = call.data.get(ATTR_CONFIG_ENTRY)

    if entry_id is not None and entry_id not in runtimes:
        raise ServiceValidationError(f"unknown config_entry_id {entry_id!r}")

    targets: list[_Target] = []

    if device_ids:
        if isinstance(device_ids, str):
            device_ids = [device_ids]
        registry = dr.async_get(hass)
        for device_id in device_ids:
            device = registry.async_get(device_id)
            if device is None:
                raise ServiceValidationError(f"unknown device_id {device_id!r}")
            matched = False
            for domain, identifier in device.identifiers:
                if domain != DOMAIN or ":" not in identifier:
                    continue
                dev_entry_id, dev_panel = identifier.split(":", 1)
                if dev_entry_id in runtimes and dev_panel in _panels_for_entry(
                    runtimes[dev_entry_id]
                ):
                    targets.append(_Target(runtimes[dev_entry_id].client, dev_panel))
                    matched = True
            if not matched:
                raise ServiceValidationError(
                    f"device {device_id!r} is not a displayd panel"
                )
        return targets

    if panel is not None:
        if entry_id is None:
            if len(runtimes) != 1:
                raise ServiceValidationError(
                    "panel given but several displayd instances exist; "
                    "also pass config_entry_id"
                )
            entry_id = next(iter(runtimes))
        runtime = runtimes[entry_id]
        if panel not in _panels_for_entry(runtime):
            raise ServiceValidationError(
                f"displayd instance {entry_id!r} has no panel {panel!r}"
            )
        return [_Target(runtime.client, panel)]

    selected = [entry_id] if entry_id is not None else list(runtimes)
    for runtime_id in selected:
        runtime = runtimes[runtime_id]
        targets.extend(
            _Target(runtime.client, name) for name in _panels_for_entry(runtime)
        )
    return targets


async def _run(hass: HomeAssistant, call: ServiceCall, action: Any) -> None:
    """Run one action against every resolved target, reporting all failures."""
    targets = _resolve(hass, call)
    failures: list[str] = []
    for target in targets:
        try:
            await action(target)
        except DisplaydError as err:
            failures.append(f"{target.panel}: {err}")
    if failures:
        raise HomeAssistantError(
            "displayd rejected the command for " + "; ".join(failures)
        )


def _base_schema(extra: dict[Any, Any]) -> vol.Schema:
    """Build a service schema with the shared targeting fields."""
    return vol.Schema(
        {
            vol.Optional(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional(ATTR_PANEL): cv.string,
            vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
            **extra,
        }
    )


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the displayd services once per Home Assistant instance."""
    if hass.services.has_service(DOMAIN, SERVICE_SEND_TEXT):
        return

    async def handle_send_text(call: ServiceCall) -> None:
        kwargs = {
            key: call.data[key]
            for key in (
                ATTR_COLOR,
                ATTR_FONT,
                ATTR_SPEED,
                ATTR_ALIGN,
                ATTR_SCROLL,
                ATTR_DURATION_SECONDS,
                ATTR_REPEAT,
                ATTR_STACK,
                ATTR_WAKEUP,
                ATTR_ICON,
            )
            if key in call.data
        }
        await _run(
            hass,
            call,
            lambda t: t.client.async_send_text(
                t.panel, text=call.data[ATTR_TEXT], **kwargs
            ),
        )

    async def handle_clear(call: ServiceCall) -> None:
        await _run(hass, call, lambda t: t.client.async_clear(t.panel))

    async def handle_set_brightness(call: ServiceCall) -> None:
        await _run(
            hass,
            call,
            lambda t: t.client.async_set_brightness(t.panel, call.data[ATTR_PERCENT]),
        )

    async def handle_play_gif(call: ServiceCall) -> None:
        await _run(
            hass,
            call,
            lambda t: t.client.async_play_gif(t.panel, call.data[ATTR_URL]),
        )

    async def handle_send_frames(call: ServiceCall) -> None:
        await _run(
            hass,
            call,
            lambda t: t.client.async_send_frames(
                t.panel,
                call.data[ATTR_FRAMES],
                call.data.get(ATTR_FRAME_DELAY_MS),
            ),
        )

    async def handle_trigger_special(call: ServiceCall) -> None:
        await _run(
            hass,
            call,
            lambda t: t.client.async_trigger_special(
                t.panel,
                call.data[ATTR_CONDITION],
                call.data.get(ATTR_DURATION_MINUTES),
            ),
        )

    async def handle_cancel_special(call: ServiceCall) -> None:
        await _run(hass, call, lambda t: t.client.async_cancel_special(t.panel))

    async def handle_start_bus(call: ServiceCall) -> None:
        await _run(
            hass,
            call,
            lambda t: t.client.async_start_bus(
                t.panel, call.data[ATTR_BOARD], call.data.get(ATTR_DURATION_MINUTES)
            ),
        )

    async def handle_stop_bus(call: ServiceCall) -> None:
        await _run(hass, call, lambda t: t.client.async_stop_bus(t.panel))

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_TEXT,
        handle_send_text,
        schema=_base_schema(
            {
                vol.Required(ATTR_TEXT): vol.All(cv.string, vol.Length(min=1, max=512)),
                vol.Optional(ATTR_COLOR): vol.Match(r"^#[0-9A-Fa-f]{6}$"),
                vol.Optional(ATTR_FONT): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=64)
                ),
                vol.Optional(ATTR_SPEED): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=200)
                ),
                vol.Optional(ATTR_ALIGN): vol.In(ALIGNMENTS),
                vol.Optional(ATTR_SCROLL): cv.boolean,
                vol.Optional(ATTR_DURATION_SECONDS): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=86400)
                ),
                vol.Optional(ATTR_REPEAT): vol.All(vol.Coerce(int), vol.Range(min=0)),
                vol.Optional(ATTR_STACK): cv.boolean,
                vol.Optional(ATTR_WAKEUP): cv.boolean,
                vol.Optional(ATTR_ICON): cv.string,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CLEAR, handle_clear, schema=_base_schema({})
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_BRIGHTNESS,
        handle_set_brightness,
        schema=_base_schema(
            {
                vol.Required(ATTR_PERCENT): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=100)
                )
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PLAY_GIF,
        handle_play_gif,
        schema=_base_schema({vol.Required(ATTR_URL): cv.url}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_FRAMES,
        handle_send_frames,
        schema=_base_schema(
            {
                vol.Required(ATTR_FRAMES): vol.All(cv.ensure_list, [cv.string]),
                vol.Optional(ATTR_FRAME_DELAY_MS): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=10000)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_TRIGGER_SPECIAL,
        handle_trigger_special,
        schema=_base_schema(
            {
                vol.Required(ATTR_CONDITION): cv.string,
                vol.Optional(ATTR_DURATION_MINUTES): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=MAX_SPECIAL_MINUTES)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CANCEL_SPECIAL, handle_cancel_special, schema=_base_schema({})
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_START_BUS,
        handle_start_bus,
        schema=_base_schema(
            {
                vol.Required(ATTR_BOARD): cv.string,
                vol.Optional(ATTR_DURATION_MINUTES): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=120)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_STOP_BUS, handle_stop_bus, schema=_base_schema({})
    )


@callback
def async_unregister_services(hass: HomeAssistant) -> None:
    """Remove every displayd service."""
    for service in (
        SERVICE_SEND_TEXT,
        SERVICE_CLEAR,
        SERVICE_SET_BRIGHTNESS,
        SERVICE_PLAY_GIF,
        SERVICE_SEND_FRAMES,
        SERVICE_TRIGGER_SPECIAL,
        SERVICE_CANCEL_SPECIAL,
        SERVICE_START_BUS,
        SERVICE_STOP_BUS,
    ):
        hass.services.async_remove(DOMAIN, service)
