"""Services that let Home Assistant automations drive displayd panels.

Every service accepts either a ``device_id`` (the Home Assistant device created
for a panel), a ``panel`` name, or neither — in which case it applies to every
panel of every configured displayd instance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .api import DisplaydClient, DisplaydError
from .const import (
    ALIGNMENTS,
    ATTR_ALIGN,
    ATTR_BOARD,
    ATTR_BRIGHTNESS,
    ATTR_COLOR,
    ATTR_CONDITION,
    ATTR_CONFIG_ENTRY,
    ATTR_CONTACT_ADDRESS,
    ATTR_CONTACT_EMAIL,
    ATTR_CONTACT_NAME,
    ATTR_CONTACT_ORG,
    ATTR_CONTACT_TEL,
    ATTR_CONTACT_URL,
    ATTR_DURATION_MINUTES,
    ATTR_DURATION_SECONDS,
    ATTR_ECC,
    ATTR_EMAIL_BODY,
    ATTR_EMAIL_SUBJECT,
    ATTR_EMAIL_TO,
    ATTR_FONT,
    ATTR_FRAME_DELAY_MS,
    ATTR_FRAMES,
    ATTR_GEO_LABEL,
    ATTR_ICON,
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    ATTR_PANEL,
    ATTR_PERCENT,
    ATTR_RADIUS,
    ATTR_REPEAT,
    ATTR_SCROLL,
    ATTR_SMS_MESSAGE,
    ATTR_SMS_NUMBER,
    ATTR_SPEED,
    ATTR_STACK,
    ATTR_TEL,
    ATTR_TEXT,
    ATTR_URL,
    ATTR_WAKEUP,
    ATTR_WIFI_AUTH,
    ATTR_WIFI_HIDDEN,
    ATTR_WIFI_PASSWORD,
    ATTR_WIFI_SSID,
    DOMAIN,
    MAX_SPECIAL_MINUTES,
    QR_AUTHS,
    QR_ECC_LEVELS,
    SERVICE_CANCEL_SPECIAL,
    SERVICE_CLEAR,
    SERVICE_FIND_STOPS,
    SERVICE_PLAY_GIF,
    SERVICE_SEND_FRAMES,
    SERVICE_SEND_QR,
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


def _qr_payload(call: ServiceCall) -> dict[str, Any]:
    """Build the QR payload displayd takes, rejecting no payload or several.

    The service is flat so it reads well in the automation editor; displayd
    takes one nested object, so the fields are grouped here.
    """
    data = call.data
    payloads: dict[str, Any] = {}
    if ATTR_TEXT in data:
        payloads["text"] = data[ATTR_TEXT]

    wifi: dict[str, Any] = {}
    for attr, key in (
        (ATTR_WIFI_PASSWORD, "password"),
        (ATTR_WIFI_AUTH, "auth"),
        (ATTR_WIFI_HIDDEN, "hidden"),
    ):
        if attr in data:
            wifi[key] = data[attr]
    if ATTR_WIFI_SSID in data:
        payloads["wifi"] = {"ssid": data[ATTR_WIFI_SSID], **wifi}
    elif wifi:
        raise ServiceValidationError(f"the Wi-Fi fields need {ATTR_WIFI_SSID}")

    contact = {
        k: data[k]
        for k in (
            ATTR_CONTACT_NAME,
            ATTR_CONTACT_ORG,
            ATTR_CONTACT_TEL,
            ATTR_CONTACT_EMAIL,
            ATTR_CONTACT_URL,
            ATTR_CONTACT_ADDRESS,
        )
        if k in data
    }
    if contact:
        payloads["contact"] = {
            "name": contact.get(ATTR_CONTACT_NAME),
            "org": contact.get(ATTR_CONTACT_ORG),
            "tel": contact.get(ATTR_CONTACT_TEL),
            "email": contact.get(ATTR_CONTACT_EMAIL),
            "url": contact.get(ATTR_CONTACT_URL),
            "address": contact.get(ATTR_CONTACT_ADDRESS),
        }

    if ATTR_TEL in data:
        payloads["tel"] = data[ATTR_TEL]

    if ATTR_SMS_NUMBER in data:
        payloads["sms"] = {
            "number": data[ATTR_SMS_NUMBER],
            "message": data.get(ATTR_SMS_MESSAGE, ""),
        }
    elif ATTR_SMS_MESSAGE in data:
        raise ServiceValidationError(f"{ATTR_SMS_MESSAGE} needs {ATTR_SMS_NUMBER}")

    if ATTR_EMAIL_TO in data:
        payloads["email"] = {
            "to": data[ATTR_EMAIL_TO],
            "subject": data.get(ATTR_EMAIL_SUBJECT, ""),
            "body": data.get(ATTR_EMAIL_BODY, ""),
        }
    elif ATTR_EMAIL_SUBJECT in data or ATTR_EMAIL_BODY in data:
        raise ServiceValidationError(
            f"{ATTR_EMAIL_SUBJECT}/{ATTR_EMAIL_BODY} needs {ATTR_EMAIL_TO}"
        )

    if ATTR_LATITUDE in data or ATTR_LONGITUDE in data:
        if ATTR_LATITUDE not in data or ATTR_LONGITUDE not in data:
            raise ServiceValidationError(
                f"a map pin needs both {ATTR_LATITUDE} and {ATTR_LONGITUDE}"
            )
        payloads["geo"] = {
            "latitude": data[ATTR_LATITUDE],
            "longitude": data[ATTR_LONGITUDE],
            "label": data.get(ATTR_GEO_LABEL, ""),
        }

    if len(payloads) != 1:
        raise ServiceValidationError(
            "pass exactly one QR payload: text, wifi_ssid, contact_*, tel, "
            "sms_number, email_to or latitude/longitude"
        )
    return payloads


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

    async def handle_send_qr(call: ServiceCall) -> None:
        payload = _qr_payload(call)
        kwargs = {
            key: call.data[key]
            for key in (ATTR_ECC, ATTR_DURATION_SECONDS, ATTR_BRIGHTNESS)
            if key in call.data
        }
        await _run(
            hass,
            call,
            lambda t: t.client.async_send_qr(t.panel, payload, **kwargs),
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

    async def handle_find_stops(call: ServiceCall) -> ServiceResponse:
        # Stop discovery belongs to the displayd instance (its transit key),
        # not to a panel: any resolved target's client will do.
        targets = _resolve(hass, call)
        try:
            result = await targets[0].client.async_bus_stops(
                call.data[ATTR_LATITUDE],
                call.data[ATTR_LONGITUDE],
                call.data.get(ATTR_RADIUS),
            )
        except DisplaydError as err:
            raise HomeAssistantError(f"displayd stop discovery failed: {err}") from err
        stops = (result or {}).get("stops")
        return {"stops": stops if isinstance(stops, list) else []}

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
        SERVICE_SEND_QR,
        handle_send_qr,
        schema=_base_schema(
            {
                vol.Optional(ATTR_TEXT): vol.All(cv.string, vol.Length(min=1, max=512)),
                vol.Optional(ATTR_WIFI_SSID): vol.All(
                    cv.string, vol.Length(min=1, max=32)
                ),
                vol.Optional(ATTR_WIFI_PASSWORD): cv.string,
                vol.Optional(ATTR_WIFI_AUTH): vol.In(QR_AUTHS),
                vol.Optional(ATTR_WIFI_HIDDEN): cv.boolean,
                vol.Optional(ATTR_CONTACT_NAME): cv.string,
                vol.Optional(ATTR_CONTACT_ORG): cv.string,
                vol.Optional(ATTR_CONTACT_TEL): cv.string,
                vol.Optional(ATTR_CONTACT_EMAIL): cv.string,
                vol.Optional(ATTR_CONTACT_URL): cv.string,
                vol.Optional(ATTR_CONTACT_ADDRESS): cv.string,
                vol.Optional(ATTR_TEL): cv.string,
                vol.Optional(ATTR_SMS_NUMBER): cv.string,
                vol.Optional(ATTR_SMS_MESSAGE): cv.string,
                vol.Optional(ATTR_EMAIL_TO): cv.string,
                vol.Optional(ATTR_EMAIL_SUBJECT): cv.string,
                vol.Optional(ATTR_EMAIL_BODY): cv.string,
                vol.Optional(ATTR_LATITUDE): vol.All(
                    vol.Coerce(float), vol.Range(min=-90, max=90)
                ),
                vol.Optional(ATTR_LONGITUDE): vol.All(
                    vol.Coerce(float), vol.Range(min=-180, max=180)
                ),
                vol.Optional(ATTR_GEO_LABEL): cv.string,
                vol.Optional(ATTR_ECC): vol.In(QR_ECC_LEVELS),
                vol.Optional(ATTR_DURATION_SECONDS): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=86400)
                ),
                vol.Optional(ATTR_BRIGHTNESS): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=100)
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

    hass.services.async_register(
        DOMAIN,
        SERVICE_FIND_STOPS,
        handle_find_stops,
        schema=_base_schema(
            {
                vol.Required(ATTR_LATITUDE): vol.All(
                    vol.Coerce(float), vol.Range(min=-90, max=90)
                ),
                vol.Required(ATTR_LONGITUDE): vol.All(
                    vol.Coerce(float), vol.Range(min=-180, max=180)
                ),
                vol.Optional(ATTR_RADIUS): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=2000)
                ),
            }
        ),
        supports_response=SupportsResponse.ONLY,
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
        SERVICE_SEND_QR,
        SERVICE_TRIGGER_SPECIAL,
        SERVICE_CANCEL_SPECIAL,
        SERVICE_START_BUS,
        SERVICE_STOP_BUS,
        SERVICE_FIND_STOPS,
    ):
        hass.services.async_remove(DOMAIN, service)
