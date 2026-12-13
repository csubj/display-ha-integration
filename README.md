# displayd for Home Assistant

A Home Assistant custom integration for [displayd](https://github.com/csubj/displays),
the single-writer control plane for LAN pixel panels (Divoom Pixoo and Ulanzi
TC001/TC002 with Awtrix NG).

The integration turns each panel that displayd manages into a Home Assistant
device, so automations can put a message on it, set the backlight, clear it,
trigger one of the weather idle animations, or start a transit board — and read
back what is currently painted.

## What you get

For every panel displayd reports:

| Entity | Type | Purpose |
| --- | --- | --- |
| `binary_sensor.<panel>_connectivity` | connectivity | Whether displayd can reach the panel |
| `sensor.<panel>_showing` | sensor | The idle image or special currently painted, plus idle-loop detail (daylight, next sunrise/sunset, holiday, hold, active session, delivery/fallback for hosted playback) |
| `sensor.<panel>_bus` | sensor | The transit board session: the board being shown or `off`, plus until, last paint, data age, last error and delivery. Only for panels with bus boards |
| `number.<panel>_brightness` | number | Backlight 0-100 |
| `button.<panel>_clear` | button | Dismiss the message or blank the panel |
| `select.<panel>_special` | select | Trigger a special or holiday condition, or set `off` to cancel |
| `notify.<panel>` | notify | Draw text via `notify.send_message` |

Actions (services):

| Service | Purpose |
| --- | --- |
| `displayd.send_text` | Text with colour, alignment, scroll, speed, duration, repeat, and the Awtrix-only stack/wakeup/icon |
| `displayd.clear` | Dismiss the message or blank the panel |
| `displayd.set_brightness` | Backlight 0-100 |
| `displayd.play_gif` | Pixoo: the panel downloads and loops a GIF by URL |
| `displayd.send_frames` | Pixoo: upload raw RGB24 frames, base64 encoded |
| `displayd.send_qr` | Pixoo: draw a QR symbol — a Wi-Fi join code, a URL or text, a contact card, a phone number, an SMS or email draft, or a map pin |
| `displayd.trigger_special` / `displayd.cancel_special` | Animation-set specials and holidays |
| `displayd.start_bus` / `displayd.stop_bus` | Transit board sessions |
| `displayd.find_stops` | List OneBusAway stops near a coordinate (returns a response), for authoring displayd's `bus_boards` |

Every action accepts a device target (the panel's Home Assistant device), a
`panel` name from displayd's configuration, or neither — in which case it
applies to every panel of every configured instance.

## Installation

### HACS (custom repository)

1. HACS → ⋮ → **Custom repositories**.
2. Add `https://github.com/csubj/display-ha-integration` with category
   **Integration**.
3. Install **displayd**, then restart Home Assistant.

### Manual

Copy `custom_components/displayd/` into your Home Assistant configuration
directory, so the path is
`<config>/custom_components/displayd/manifest.json`, then restart.

### Setup

**Settings → Devices & services → Add integration → displayd**, then enter:

- **URL** — the base URL of displayd, for example `http://displays.hcf:8080` or
  `http://10.0.0.50:8080`.
- **API token** — only if displayd runs with `DISPLAYS_API_TOKEN`. The token is
  stored in the config entry and redacted from diagnostics.

The flow validates the URL and token by listing panels. Panels are addressed by
the names in displayd's own `config.json`; their IP addresses never appear in
Home Assistant.

Options (integration → **Configure**) control the poll interval (minimum 15 s),
whether each poll probes the panels over the network, and how long a special
triggered from the `Special` select stays up.

## Automation examples

Notify the panel when the doorbell rings:

```yaml
automation:
  - alias: Doorbell on the panel
    triggers:
      - trigger: state
        entity_id: binary_sensor.front_doorbell
        to: "on"
    actions:
      - action: notify.send_message
        target:
          entity_id: notify.pixoo_64
        data:
          message: Someone is at the door
          data:
            color: "#FF8000"
            duration_seconds: 60
```

Bin night reminder with a scroll:

```yaml
      - action: displayd.send_text
        target:
          device_id: 6b6f...  # the panel's device
        data:
          text: Bin night - put the green bin out
          color: "#00FF00"
          scroll: true
          speed: 80
          duration_seconds: 300
```

Halloween art for the evening:

```yaml
      - action: displayd.trigger_special
        target:
          device_id: 6b6f...
        data:
          condition: halloween
          duration_minutes: 240
```

Guest Wi-Fi on the panel while people are over:

```yaml
      - action: displayd.send_qr
        target:
          device_id: 6b6f...
        data:
          wifi_ssid: HCF-Guest
          wifi_password: guestwifi2026
          duration_seconds: 14400
```

The code stays on the panel until something else writes to it; `duration_seconds`
only holds the weather idle loop off, so the loop cannot repaint over it while
guests are still arriving.

Commute board when you leave work:

```yaml
      - action: displayd.start_bus
        target:
          device_id: 6b6f...
        data:
          board: home
          duration_minutes: 20
```

Read the current idle image in a template:

```yaml
{{ states('sensor.pixoo_64_showing') }}
{{ state_attr('sensor.pixoo_64_showing', 'daylight') }}
```
Find stop ids for a new bus board (the action returns a response):

```yaml
      - action: displayd.find_stops
        data:
          latitude: 47.6062
          longitude: -122.3321
          radius: 500
        response_variable: nearby
      # nearby.stops -> [{id: "1_22630", name: ..., routes: ["21"], ...}]
```

Read the bus session in a template:

```yaml
{{ states('sensor.pixoo_64_bus') }}            # the board name, or off
{{ state_attr('sensor.pixoo_64_bus', 'until') }}
```

## How it talks to displayd

The integration is a thin client over displayd's documented `/v1` API:

- `GET /v1/devices?probe=1`, `GET /v1/devices/{name}/idle` and
  `GET /v1/devices/{name}/bus` on the poll interval.
- `POST`/`DELETE` on the write routes for the entities and actions above.

displayd stays the single writer to each panel. The integration never talks to
a panel directly, so the write pacing, frame-id handling and idle-loop hold
behaviour that displayd implements still apply to everything Home Assistant
sends.

`GET /healthz` is left unauthenticated by displayd; the integration uses it only
to prove the URL during setup.

### Error mapping

| displayd answer | Integration behaviour |
| --- | --- |
| `401` | Starts a reauth flow for a new token |
| `503`/`502` | Entity unavailable, action raises `HomeAssistantError` |
| `501` | Action raises an error naming the unsupported operation |
| `400` | Action raises an error with displayd's message |
| unreachable | `ConfigEntryNotReady` at setup, retried by Home Assistant |

### QR payloads

`displayd.send_qr` takes exactly one payload. The integration groups the flat
fields into the object displayd expects:

| Fields | What the code does when scanned |
| --- | --- |
| `text` | Shows the string, opens it as a URL, or offers to search — whatever the scanner decides. |
| `wifi_ssid`, `wifi_password`, `wifi_auth`, `wifi_hidden` | Joins the network without typing a password. `wifi_auth` is `WPA` (also WPA2/WPA3), `WEP` or `nopass`. |
| `contact_name`, `contact_org`, `contact_tel`, `contact_email`, `contact_url`, `contact_address` | Offers to save a contact (MECARD). |
| `tel` | Opens the dialler with the number filled in. |
| `sms_number`, `sms_message` | Opens a pre-filled text message. |
| `email_to`, `email_subject`, `email_body` | Opens a pre-filled email. |
| `latitude`, `longitude`, `geo_label` | Drops a map pin. |

`ecc` picks the error-correction level (`L`, `M`, `Q`, `H`; default `M`) and
`brightness` sets the backlight before the symbol is drawn. Payloads are capped
by the panel, not by the integration: a 64x64 Pixoo holds 230 bytes at `L`, 180
at `M`, 130 at `Q` and 98 at `H`, and a longer payload is rejected with that
size in the error. Only Pixoo panels can show a QR code; an Awtrix panel raises
the `501` error below.

## Limitations

- The Pixoo does not report its backlight, so `number.<panel>_brightness`
  restores the last value Home Assistant set and is optimistic.
  displayd's chart can also dim the panel on a night schedule
  (`brightnessSchedule`, chart 0.8.0); those changes happen on the panel and
  the number entity does not track them.
- `play_gif` returning success means displayd accepted the URL; the panel
  downloads it asynchronously. Serve the GIF from a host the panel can reach.
- The `Special` select only appears for panels that displayd runs a weather
  idle loop on (`weather_idle` in its configuration).
- Entities are created at setup from the panels displayd reports. Add a panel to
  displayd, then reload the integration to get its entities.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/ruff check custom_components tests
.venv/bin/ruff format --check custom_components tests
.venv/bin/pytest -q
```

The test suite uses `pytest-homeassistant-custom-component` and stubs displayd
over HTTP with `aioclient_mock`, so it needs no live service.

## Release

CI runs ruff, `hassfest` and the HACS validation action on every push and pull
request. A `vX.Y.Z` tag triggers the release workflow, which checks that
`manifest.json` carries the same version, re-runs the checks, builds
`displayd.zip` and attaches it to the GitHub release.

```bash
# bump custom_components/displayd/manifest.json version, commit, then
git tag v0.1.0 && git push origin v0.1.0
```

## License

MIT. See [LICENSE](LICENSE).
