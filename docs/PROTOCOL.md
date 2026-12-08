# Lev ↔ Home Assistant protocol

Version 1. The Lev always starts the conversation: it is asleep almost all the
time, so Home Assistant never calls it. Everything is plain HTTP on the local
network, JSON in and out, under `/api/lev/`.

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /api/lev/pair` | none | A Lev without a token asks to be paired, and later collects its token |
| `POST /api/lev/wake` | device token | The Lev reports in and gets its plan |
| `GET /api/lev/frame/<id>` | device token | The picture the plan pointed at, ready for the framebuffer |

All three answer `403` to requests from outside the local network (for example
through a tunnel to Home Assistant): a Lev is always on the LAN.

The device token goes in `Authorization: Bearer <token>`. It is not a Home
Assistant user token: it only opens these endpoints, for this one Lev.

## Pairing

The Lev is identified by the MAC address of its Wi-Fi (`wlan0`), and it sets its
DHCP hostname to `lev-<last 4 hex digits of the MAC>` so Home Assistant can
discover it on the network.

1. The Lev has no token (first boot, or `/api/lev/wake` answered `401`). It picks
   a random 6-digit code and shows it on screen.
2. It posts the code every 5 seconds:

   ```http
   POST /api/lev/pair
   {"id": "aa:bb:cc:dd:ee:ff", "code": "482913", "model": "CYBOY4F-SA", "serial": "…", "version": "0.1.0"}
   ```

   `id` and `code` are required. Answers:

   | Status | Body | Meaning |
   |---|---|---|
   | `202` | `{"status": "pending"}` | Waiting for the user to type the code into Home Assistant |
   | `200` | `{"status": "paired", "token": "…"}` | Paired. Store the token and start waking normally |
   | `403` | `{"status": "ignored"}` | The user chose to ignore this Lev. Stop asking until reset |
   | `400` | | Malformed request |
   | `404` | | The integration is not loaded yet. Keep trying |
   | `429` | | Too many Levs pairing at once. Try again later |

3. Meanwhile Home Assistant shows **Discovered: Lev XXXX** in Devices & services.
   The user types the code there (or adds the integration by hand and types it).

A Lev keeps the same code until it reboots. After 15 minutes without polls, Home
Assistant forgets the request. A Lev should then sleep for a while and start over
with a new code.

If a Lev that is already paired asks to pair again (it lost its token), Home
Assistant asks the user to confirm it with the new code. The old token stops
working at that point.

## Waking

```http
POST /api/lev/wake
Authorization: Bearer <token>
{
  "battery": 86,          // %, omit if unknown
  "charging": false,
  "rssi": -61,            // dBm
  "version": "0.1.0",     // firmware version, shown on the device page
  "width": 758,           // portrait size the frame should be drawn at
  "height": 1024,
  "format": "gray4",      // "gray4" or "gray8"
  "rotate": 0,            // degrees clockwise to turn the portrait picture to match the panel
  "error": "…"            // optional: last error, logged as a warning in Home Assistant
}
```

Every field is optional. `width`, `height`, `format` and `rotate` are remembered,
so a Lev only needs to send them when they change.

Answer, `200`:

```json
{
  "frame": "3f0c9a1b2d4e5f60",
  "frame_url": "/api/lev/frame/3f0c9a1b2d4e5f60",
  "frame_size": 388096,
  "format": "gray4",
  "width": 758,
  "height": 1024,
  "rotate": 0,
  "sleep": 900,
  "action": "none",
  "time": 1796751720
}
```

- `frame`: id of the picture to show. **If it equals the id the Lev is already
  showing, the Lev skips the download and leaves the screen alone.** Art keeps the
  same id until the picture changes. The dashboard changes every time, because it
  shows the time.
- `sleep`: seconds until the next wake. It is always at least 60.
- `action`: a one-off request from the user, delivered once:
  `none`, `usb` (become a USB drive until the cable is unplugged), `adb`,
  `stock` (start the original reader), `reboot`.
- `time`: Home Assistant's clock, Unix seconds. The Lev sets its clock from it
  when they disagree by more than a minute.

The `frame*` fields are missing when Home Assistant could not draw anything. The
Lev then keeps its current picture.

`401` means the token is no longer valid (the Lev was deleted in Home Assistant,
or paired again). The Lev drops the token and goes back to pairing.

## Frames

```http
GET /api/lev/frame/<id>
Authorization: Bearer <token>
```

Answers `200` with `application/octet-stream`, exactly `frame_size` bytes, and
`X-Lev-Width`, `X-Lev-Height`, `X-Lev-Format` and `X-Lev-Rotate` headers. Home
Assistant keeps the last three frames. `404` means the frame expired: the Lev
shows nothing new and tries again on its next wake.

Pixel formats, rows top to bottom, each row padded to a whole byte:

- `gray4`: two pixels per byte, the left pixel in the high nibble, `0x0` black
  to `0xF` white. 758 × 1024 is 388,096 bytes.
- `gray8`: one byte per pixel, `0x00` black to `0xFF` white. Only the 16 levels
  `0x00, 0x11, … 0xFF` are used.

The picture is drawn in portrait at `width` × `height`. When `rotate` is not 0 it
is turned that many degrees clockwise before packing, so the bytes match the
panel's native row order (the width and height of the bytes are then swapped).

## Offline

When Home Assistant does not answer (no Wi-Fi, Home Assistant down), the Lev
keeps its picture and sleeps for the last `sleep` it got. If it never got one,
it sleeps 15 minutes before trying again.
