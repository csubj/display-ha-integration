"""Async client for the displayd HTTP control plane.

The API surface is documented at https://github.com/csubj/displays. Every
route is namespaced under /v1 and addresses a panel by the name in displayd's
own configuration, never by IP address.
"""

from __future__ import annotations

from json import JSONDecodeError
from json import loads as json_loads
from typing import Any

import aiohttp

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)


class DisplaydError(Exception):
    """Base class for displayd errors."""


class DisplaydConnectionError(DisplaydError):
    """displayd could not be reached."""


class DisplaydAuthError(DisplaydError):
    """displayd rejected the API token."""


class DisplaydNotFoundError(DisplaydError):
    """The panel or endpoint does not exist."""


class DisplaydUnsupportedError(DisplaydError):
    """The panel does not support this operation."""


class DisplaydPanelError(DisplaydError):
    """The panel rejected the command or is unreachable."""


class DisplaydRequestError(DisplaydError):
    """displayd rejected the request itself."""


class DisplaydClient:
    """Thin, typed wrapper around the displayd API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        token: str | None = None,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._url = url.rstrip("/")
        self._token = token or None

    @property
    def base_url(self) -> str:
        """Return the configured base URL."""
        return self._url

    async def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """Run one request and map error codes onto the exception types."""
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        url = f"{self._url}{path}"
        try:
            async with self._session.request(
                method,
                url,
                json=payload,
                params=params,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                status = resp.status
                body = await resp.text()
        except TimeoutError as err:
            raise DisplaydConnectionError(
                f"timed out talking to displayd at {self._url}"
            ) from err
        except aiohttp.ClientError as err:
            raise DisplaydConnectionError(
                f"cannot reach displayd at {self._url}: {err}"
            ) from err

        detail = body
        try:
            decoded = json_loads(body) if body else None
        except JSONDecodeError:
            decoded = None
        if isinstance(decoded, dict):
            error = decoded.get("error")
            if isinstance(error, str) and error:
                detail = error

        if status == 200:
            return decoded

        if status == 401:
            raise DisplaydAuthError(detail)
        if status == 404:
            raise DisplaydNotFoundError(detail)
        if status == 501:
            raise DisplaydUnsupportedError(detail)
        if status in (502, 503):
            raise DisplaydPanelError(detail)
        if status == 400:
            raise DisplaydRequestError(detail)
        raise DisplaydError(f"displayd answered HTTP {status}: {detail}")

    async def async_healthz(self) -> dict[str, Any]:
        """Return displayd's liveness payload."""
        return await self._request("GET", "/healthz")

    async def async_devices(self, *, probe: bool = False) -> list[dict[str, Any]]:
        """List panels, optionally probing each one."""
        params = {"probe": "1"} if probe else None
        result = await self._request("GET", "/v1/devices", params=params)
        devices = (result or {}).get("devices") if isinstance(result, dict) else None
        return devices if isinstance(devices, list) else []

    async def async_probe(self, panel: str) -> dict[str, Any]:
        """Probe a single panel."""
        return await self._request("GET", f"/v1/devices/{panel}")

    async def async_idle_status(self, panel: str) -> dict[str, Any]:
        """Return the weather idle loop status for a panel."""
        return await self._request("GET", f"/v1/devices/{panel}/idle")

    async def async_bus_status(self, panel: str) -> dict[str, Any]:
        """Return the transit board session status for a panel."""
        return await self._request("GET", f"/v1/devices/{panel}/bus")

    async def async_bus_stops(
        self, latitude: float, longitude: float, radius: int | None = None
    ) -> dict[str, Any]:
        """List transit stops near a coordinate, for authoring bus boards."""
        params: dict[str, Any] = {"lat": latitude, "lon": longitude}
        if radius is not None:
            params["radius"] = radius
        return await self._request("GET", "/v1/bus/stops", params=params)

    async def async_send_text(
        self,
        panel: str,
        *,
        text: str,
        color: str | None = None,
        font: int | None = None,
        speed: int | None = None,
        align: str | None = None,
        scroll: bool | None = None,
        duration_seconds: int | None = None,
        repeat: int | None = None,
        stack: bool | None = None,
        wakeup: bool | None = None,
        icon: str | None = None,
    ) -> dict[str, Any]:
        """Draw or scroll text on a panel."""
        payload: dict[str, Any] = {"text": text}
        optional = {
            "color": color,
            "font": font,
            "speed": speed,
            "align": align,
            "scroll": scroll,
            "duration_seconds": duration_seconds,
            "repeat": repeat,
            "stack": stack,
            "wakeup": wakeup,
            "icon": icon,
        }
        payload.update({k: v for k, v in optional.items() if v is not None})
        return await self._request("POST", f"/v1/devices/{panel}/text", payload=payload)

    async def async_send_qr(
        self,
        panel: str,
        payload: dict[str, Any],
        *,
        ecc: str | None = None,
        duration_seconds: int | None = None,
        brightness: int | None = None,
    ) -> dict[str, Any]:
        """Draw a QR symbol: one payload object (text, wifi, contact, ...)."""
        body: dict[str, Any] = dict(payload)
        optional = {
            "ecc": ecc,
            "duration_seconds": duration_seconds,
            "brightness": brightness,
        }
        body.update({k: v for k, v in optional.items() if v is not None})
        return await self._request("POST", f"/v1/devices/{panel}/qr", payload=body)

    async def async_clear(self, panel: str) -> dict[str, Any]:
        """Dismiss the current message or blank the panel."""
        return await self._request("POST", f"/v1/devices/{panel}/clear")

    async def async_set_brightness(self, panel: str, percent: int) -> dict[str, Any]:
        """Set the backlight, 0-100."""
        return await self._request(
            "POST", f"/v1/devices/{panel}/brightness", payload={"percent": percent}
        )

    async def async_send_frames(
        self, panel: str, frames: list[str], frame_delay_ms: int | None = None
    ) -> dict[str, Any]:
        """Upload raw RGB24 frames, base64 encoded, one per entry."""
        payload: dict[str, Any] = {"frames": frames}
        if frame_delay_ms is not None:
            payload["frame_delay_ms"] = frame_delay_ms
        return await self._request(
            "POST", f"/v1/devices/{panel}/frames", payload=payload
        )

    async def async_play_gif(self, panel: str, url: str) -> dict[str, Any]:
        """Ask the panel to download and loop a GIF by URL."""
        return await self._request(
            "POST", f"/v1/devices/{panel}/gif", payload={"url": url}
        )

    async def async_trigger_special(
        self, panel: str, condition: str, duration_minutes: int | None = None
    ) -> dict[str, Any]:
        """Show an animation-set special (holiday or manual condition)."""
        payload: dict[str, Any] = {"condition": condition}
        if duration_minutes is not None:
            payload["duration_minutes"] = duration_minutes
        return await self._request(
            "POST", f"/v1/devices/{panel}/idle/special", payload=payload
        )

    async def async_cancel_special(self, panel: str) -> dict[str, Any]:
        """Drop a triggered special and return to the weather image."""
        return await self._request("DELETE", f"/v1/devices/{panel}/idle/special")

    async def async_start_bus(
        self, panel: str, board: str, duration_minutes: int | None = None
    ) -> dict[str, Any]:
        """Show a transit board preset for a while."""
        payload: dict[str, Any] = {"board": board}
        if duration_minutes is not None:
            payload["duration_minutes"] = duration_minutes
        return await self._request("POST", f"/v1/devices/{panel}/bus", payload=payload)

    async def async_stop_bus(self, panel: str) -> dict[str, Any]:
        """End a transit board session."""
        return await self._request("DELETE", f"/v1/devices/{panel}/bus")

    async def async_validate(self) -> list[dict[str, Any]]:
        """Prove the URL and token work, returning the panel list."""
        await self.async_healthz()
        return await self.async_devices()


__all__ = [
    "DisplaydAuthError",
    "DisplaydClient",
    "DisplaydConnectionError",
    "DisplaydError",
    "DisplaydNotFoundError",
    "DisplaydPanelError",
    "DisplaydRequestError",
    "DisplaydUnsupportedError",
]
