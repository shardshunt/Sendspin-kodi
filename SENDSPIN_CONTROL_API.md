# Sendspin Control API

This document records the control contract used between Kodi and the Sendspin backend.

Communication between the Kodi Python service and the native C++ backend (`sendspin-kodi-backend`) occurs directly over a private UNIX domain socket (`control.sock`) located in the add-on's profile directory. For external control, integration testing, and container smoke harnesses, the service also provides an HTTP proxy interface on port `59999`.

The same JSON command format is accepted by both the UNIX domain socket (as a single JSON request per connection) and the HTTP proxy (`POST /control`).

## Defaults

- Local HTTP proxy: `http://127.0.0.1:59999`
- Bind host: `127.0.0.1`
- Port: `59999`
- UNIX socket: `<addon_profile>/sendspin/control.sock`
- Transport: UNIX Domain Socket / HTTP
- Encoding: JSON

## Error Format

Error responses should use JSON where possible:

```json
{
  "error": "Unknown command"
}
```

Recommended status codes:

- `200` or `204`: command accepted and applied
- `400`: invalid JSON, invalid payload, or unknown command
- `404`: unknown endpoint
- `500`: valid command failed inside the daemon

## `POST /control`

Send a playback or volume command to the running daemon.

Request headers:

```http
Content-Type: application/json
```

### Play

```json
{
  "command": "play"
}
```

### Pause

```json
{
  "command": "pause"
}
```

### Toggle Play/Pause

```json
{
  "command": "toggle_play_pause"
}
```

### Next Track

```json
{
  "command": "next"
}
```

### Previous Track

```json
{
  "command": "previous"
}
```

### Stop

```json
{
  "command": "stop"
}
```

### Set Volume

```json
{
  "command": "set_volume",
  "volume": 42,
  "muted": false
}
```

Fields:

- `volume`: integer from `0` to `100`, using Sendspin's own volume scale.
- `muted`: optional boolean, defaults to `false`.

The daemon should apply the volume immediately and reflect the new value in `GET /state`.

### Set Output Delay

```json
{
  "command": "set_delay",
  "delay_ms": 50.0
}
```

Fields:

- `delay_ms`: playback offset in milliseconds (float or integer from `0.0` to `5000.0`). Used for multi-room synchronization delay adjustment.

### Pair Token

Retrieve the current Sendspin server pairing token:

```json
{
  "command": "pair_token"
}
```

Response:

```json
{
  "ok": true,
  "token": "482019"
}
```

### Seek

```json
{
  "command": "seek",
  "position": 120.5
}
```

Fields:

- `position`: target playback position in seconds, minimum `0`.

### Release Audio

```json
{
  "command": "release_audio"
}
```

Closes the backend's local audio stream and drops incoming chunks until audio is acquired again. This lets Kodi reclaim the shared audio device while retaining the Sendspin connection.

### Acquire Audio

```json
{
  "command": "acquire_audio"
}
```

Allows the daemon to reopen the configured audio device when new chunks arrive.

### Audio Status

```json
{
  "command": "audio_status"
}
```

Response:

```json
{
  "ok": true,
  "audio": {
    "released": true,
    "stream_active": false
  }
}
```

## `GET /state`

Return the daemon's current playback state.

Example response:

```json
{
  "track": {
    "title": "Song title",
    "artist": "Artist",
    "album": "Album",
    "artwork_url": "https://example.invalid/art.jpg"
  },
  "playback": {
    "position": 52.3,
    "duration": 210.0,
    "speed": 1.0
  },
  "volume": {
    "volume": 42,
    "muted": false
  },
  "player": {
    "static_delay_ms": 250
  },
  "connection": {
    "connected": true
  },
  "audio": {
    "released": false,
    "stream_active": true
  }
}
```

Fields:

- `track.title`: current track title.
- `track.artist`: current artist.
- `track.album`: current album.
- `track.artwork_url`: optional artwork URL.
- `playback.position`: current playback position in seconds.
- `playback.duration`: current track duration in seconds.
- `playback.speed`: `0.0` for paused/stopped, `1.0` for normal playback speed.
- `volume.volume`: current Sendspin volume, integer from `0` to `100`.
- `volume.muted`: current mute state.
- `player.static_delay_ms`: active output delay in milliseconds. Includes delay changes received from the Sendspin server.
- `connection.connected`: whether the daemon currently has an active Sendspin server connection. This is independent of audio release and playback state.
- `audio.released`: whether the daemon has released the local audio output device.
- `audio.stream_active`: whether the daemon currently has an active local audio stream. If the daemon has released the audio device (`released: true`), `stream_active` immediately transitions to `true` when a new stream is received from the server (e.g., during play/resume events), which also sets `playback.speed` to `1.0`. This allows the connecting client to detect the incoming stream and invoke `acquire_audio` to reclaim the audio hardware.

During startup or idle states, `track`, `playback`, and `volume` may be empty objects, but the response must remain valid JSON:

```json
{
  "track": {},
  "playback": {},
  "volume": {},
  "connection": {
    "connected": false
  },
  "audio": {
    "released": true,
    "stream_active": false
  }
}
```

## Curl Examples

```bash
curl http://127.0.0.1:59999/state
```

```bash
curl -X POST http://127.0.0.1:59999/control \
  -H 'Content-Type: application/json' \
  -d '{"command":"pause"}'
```

```bash
curl -X POST http://127.0.0.1:59999/control \
  -H 'Content-Type: application/json' \
  -d '{"command":"set_volume","volume":42,"muted":false}'
```

## Kodi Plugin Routes

Kodi can forward explicit add-on actions to this API:

```text
plugin://service.sendspin?action=play
plugin://service.sendspin?action=pause
plugin://service.sendspin?action=playpause
plugin://service.sendspin?action=next
plugin://service.sendspin?action=previous
```

These routes call `POST /control` internally.
