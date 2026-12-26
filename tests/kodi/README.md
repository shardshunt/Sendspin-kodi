# Kodi Container Smoke Test

This harness runs a headless Kodi Omega container with the local add-on bind-mounted into Kodi's add-ons directory. It also starts a tiny mock Sendspin control API so the add-on can exercise its Kodi lifecycle without a playback backend.

It is intended for quick bug reproduction and log collection. It does not replace testing on the target LibreELEC/CoreELEC box, because audio-device locking and ALSA enumeration are host-specific.

## Run

On Bazzite DX, the default path is Podman-native and does not require Docker or Compose:

```bash
tests/kodi/smoke.sh
```

That creates a Podman pod named `sendspin-kodi-test`, starts the mock API and Kodi in that pod, opens `plugin://service.sendspin/`, then prints the last Kodi log lines.

For a broader API scenario run:

```bash
tests/kodi/api_scenarios.sh
```

That run exercises the documented plugin routes, direct control commands, empty state payloads, full track/playback/volume payloads, and paused playback.

Useful follow-up commands:

```bash
podman logs -f sendspin-kodi-test-kodi
podman logs -f sendspin-control-mock
podman pod rm -f sendspin-kodi-test
```

Kodi's web interface is exposed on <http://127.0.0.1:18080>. The JSON-RPC endpoint is <http://127.0.0.1:18080/jsonrpc>.

## Runtime Selection

The smoke script defaults to Podman when `podman` is available. You can force a mode:

```bash
SENDSPIN_KODI_RUNTIME=podman tests/kodi/smoke.sh
SENDSPIN_KODI_RUNTIME=compose tests/kodi/smoke.sh
```

The Compose mode is kept for machines with Docker Compose or Podman Compose:

```bash
docker compose -f tests/kodi/docker-compose.yml logs -f kodi
docker compose -f tests/kodi/docker-compose.yml down
```

## What It Covers

- Kodi can boot with this add-on mounted.
- Kodi can enable and resolve `service.sendspin`.
- The add-on can call `/state` and `/control` on the configured control API.
- Kodi logs contain the add-on startup and cleanup messages.
- `api_scenarios.sh` checks all documented control commands: `play`, `pause`, `toggle_play_pause`, `next`, `previous`, `set_volume`, and `seek`.
- `api_scenarios.sh` installs a small probe script and verifies Kodi launches the configured lyrics provider after track changes. It tests provider dispatch, not CU LRC's scraper/network results.

## What It Skips

The mock API exercises Kodi-side routes and player synchronization only. Use
`native_harness.sh` for the real backend and audio-handoff path.

## Simulated Distribution Smoke Checks

Run the combined Kodi, Ubuntu, and Fedora smoke checks with:

```bash
tests/kodi/distro_smoke.sh
```

The command builds x86_64 and i386 backends, runs the headless Kodi add-on
smoke test, then checks backend libraries and startup in Ubuntu 24.04 and
Fedora containers. Each distribution check also plays a short silent stream
through ALSA's software `null` PCM and queries the backend control socket.
Use `--skip-build` to reuse existing binaries. These checks do not emulate a
kernel sound device or verify end-to-end Sendspin playback; use
`native_harness.sh` and a physical target for those checks.

Build the ABI-matched backend with:

```bash
scripts/build_native_backends_all.sh --arch x86_64
```

Then run:

```bash
SENDSPIN_SERVER_URL=ws://192.168.0.161:8927/sendspin tests/kodi/native_harness.sh
```

By default, the harness resolves the host's current PipeWire/PulseAudio default
sink to its ALSA card and device when the command starts. This requires `pactl`
and a default sink backed by an ALSA playback device. For a virtual or otherwise
unresolvable sink, set `ALSA_DEVICE=hw:CARD,DEVICE` explicitly, for example
`ALSA_DEVICE=hw:0,0`.

If rootless Podman still hides the host ALSA cards, retry the hardware test
with the test container privileged:

```bash
KODI_PRIVILEGED=true \
SENDSPIN_SERVER_URL=ws://192.168.0.161:8927/sendspin \
  tests/kodi/native_harness.sh
```

The native harness uses Podman's host user namespace and retained host groups
so the container process can access `/dev/snd` through the host's device ACLs.
If rootless Podman exposes the device nodes but ALSA still reports `Unknown
PCM`, run the harness rootful with `PODMAN_ROOTFUL=true`.

For a repeatable end-to-end test, create a Music Assistant long-lived access
token and save it locally (the file is outside the repository):

```bash
install -d ~/.config/sendspin-kodi
printf '%s\n' 'YOUR_MUSIC_ASSISTANT_TOKEN' > ~/.config/sendspin-kodi/ma_api_token
chmod 600 ~/.config/sendspin-kodi/ma_api_token
```

Then one command starts Kodi, discovers the Sendspin player, searches for a
test track, starts it through Music Assistant, and follows the Kodi log:

```bash
tests/kodi/native_playback_test.sh
```

By default, the test uses the player name `Sendspin Kodi Test` so it does not
collide with live Kodi instances running on the network. You can override the
track or player name when needed:

```bash
MA_QUERY='The Beatles' MA_PLAYER_NAME='Sendspin Kodi Test' tests/kodi/native_playback_test.sh
```
