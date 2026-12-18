# Sendspin Audio Service for Kodi

`service.sendspin` lets a Linux-based Kodi device, including LibreELEC, play audio from a Sendspin server and appear as a synchronized player.

This addon was developed with the assistance of AI.

## What it does

- Makes Kodi available as a Sendspin playback device.
- Keeps Kodi's player display and controls in sync with Sendspin playback.
- Hands the ALSA audio device between Kodi and Sendspin as playback starts, pauses, and stops.

## What you need

- Kodi with support for Python 3 add-ons.
- A Linux-based Kodi device with ALSA audio.
- A Sendspin server, such as Music Assistant.
- Music Assistant users need version 2.10.7 or later.
- Kodi and the server on the same local network for automatic discovery.

The add-on includes native backends for `x86_64`, `i386`, `aarch64`, and `armv7` devices. The `i386` backend is cross-compiled, but has not yet been validated on a 32-bit Kodi device.

## Install

### Recommended: install from the Sendspin Kodi Repository

Install the repository once to receive future add-on updates through Kodi:

1. Download [repository.sendspin.zip](https://shardshunt.github.io/Sendspin-kodi/repository.sendspin.zip).
2. In Kodi, open **Add-ons → Install from zip file** and select the downloaded ZIP. If Kodi asks, allow installation from unknown sources.
3. Open **Install from repository → Sendspin Kodi Repository → Music add-ons**.
4. Select **Sendspin Audio Service** and choose **Install**.
5. Open the add-on settings to configure the connection and playback options below.

Kodi will check the repository for updates automatically. The repository catalog is published to GitHub Pages for stable GitHub Releases, including a pre-release that is later promoted to stable.

### Alternative: install directly from a release ZIP

To install without the repository, download `service.sendspin.zip` from the [latest stable release](https://github.com/shardshunt/Sendspin-kodi/releases/latest) and choose **Add-ons → Install from zip file** in Kodi. Avoid a release marked **Pre-release** unless you want to try an unreleased version. Direct installation does not set up the Kodi repository for future updates.

The service starts automatically when Kodi starts. Once connected, select the Kodi player from your Sendspin server to begin playback.

## Settings

Open **Add-ons → My add-ons → Music add-ons → Sendspin Audio Service → Configure** to view these settings. The defaults work for a typical Kodi and ALSA setup; most users can leave them unchanged.

### Playback

- **Static playback delay (ms)** — adds a fixed delay to Sendspin playback to compensate for audio processing latency, such as an AVR. Range: `0`–`5000` ms, in `50` ms steps. Default: `0`.
- **Kodi to Sendspin volume scale** — multiplier used when mapping volume between Kodi and Sendspin. `1.0` keeps the levels 1:1; adjust only if you want Kodi's volume control to scale Sendspin volume. Default: `1.0`.

### Connection

- **Sendspin server WebSocket URL (optional)** — leave blank to use network discovery; enter a URL such as `ws://192.168.0.10:8927/sendspin` to connect directly to a server. Default: blank.
- **HTTP control API port** *(advanced)* — port used to construct the fallback HTTP control API URL when the URL override is blank. Default: `59999`.
- **HTTP control API URL override** *(advanced)* — optional URL for an HTTP control API. The add-on normally talks to its native backend over a private Unix socket, so leave this blank unless you have a separate HTTP API endpoint. Default: blank.

### Client

- **Native backend executable path** *(advanced)* — optional path to a backend executable. Leave blank to use the backend bundled with the add-on for the detected architecture. Default: blank.
- **Sendspin player name** — name advertised to the Sendspin server. Default: `Kodi`.
- **Audio device override (e.g. `hw:1,0`; leave empty to auto-detect)** *(advanced)* — explicit ALSA device for Sendspin playback. Leave blank to detect the device Kodi is using. Default: blank.
- **Fallback audio device index or ALSA name** — used only when Kodi's output cannot be mapped to an ALSA device. Numeric values select a zero-based index in the detected ALSA playback-device list; an ALSA name such as `hw:1,0` can be used to pin a device. Default: `0` (the first detected playback device), not a device-specific card number.
- **Enable multi-instance guard** — prevents duplicate service instances if Kodi starts the add-on more than once. Default: enabled.
- **Activate visualisation window** — opens Kodi's music visualisation during playback. Default: enabled.
- **Require Kodi helper playback** — keeps Kodi's silent helper track active alongside Sendspin. If Kodi stops it while Sendspin is paused, the add-on releases the audio device; during active Sendspin playback it attempts to restart the helper track. Disable this only if you want Sendspin audio to continue without Kodi's helper player. Default: enabled.

## Troubleshooting

- **Kodi does not appear in the server:** Check that Kodi and the server are on the same local network and that local device discovery is available. You can also enter the server WebSocket URL manually.
- **Playback starts but there is no sound:** Check Kodi's selected audio output and the device's ALSA configuration. If automatic device selection is wrong, try the advanced **Audio device override** setting.
- **Audio is out of sync:** Adjust **Static playback delay (ms)** in small increments.

## Developer information

The remaining sections cover building, deploying, testing, and packaging the add-on.

### Build native backends

The native backend (`sendspin-kodi-backend`) is compiled with CMake, C++20, and ALSA/PortAudio support, using pinned [`sendspin-cpp`](https://github.com/Sendspin/sendspin-cpp) dependencies. Multi-architecture builds are supported for `x86_64`, `i386`, `aarch64`, and `armv7`.

The recommended build uses a containerized Ubuntu 22.04 LTS cross-compilation environment with Podman:

```bash
# Build the full architecture matrix in parallel:
scripts/build_native_backends_all.sh

# Build one architecture for development or device testing:
scripts/build_native_backends_all.sh --arch x86_64

# Build sequentially or limit the number of parallel jobs:
scripts/build_native_backends_all.sh --serial
scripts/build_native_backends_all.sh -j 4

# Build on the host without a container (requires the host toolchain):
scripts/build_native_backends_all.sh --host --arch x86_64
```

The compiled executables are staged under `service.sendspin/resources/bin/<architecture>/`. A single-architecture build is for development and device testing; it does not satisfy the full release matrix check.

### Deploy to a Kodi device

For development deployment to a remote Kodi or LibreELEC box:

```bash
# Upload and restart the service on the default IP (192.168.0.177):
./upload

# Or specify a custom IP:
KODI_IP=192.168.0.x ./upload
```

The script streams the add-on files while preserving remote Python libraries in `resources/lib/`.

### Tests

Install the local Git commit hook once:

```bash
uv run pre-commit install
```

The hook always runs the Python unit tests. It also runs the Kodi and distro
container checks when staged files affect the Kodi add-on, native backend, Kodi
integration tests, or backend build/test setup. Documentation-only changes and
other unrelated files skip those container checks automatically. Run the full
suite manually at any time with:

```bash
scripts/full_test_suite.sh
```

The suite runs Python unit tests, repository-wide pre-commit checks, Kodi API scenarios, and x86_64/i386 backend checks in Ubuntu and Fedora containers. It requires Python 3.11, `uv`, Podman, and network access for container images and distro packages. Use `scripts/full_test_suite.sh --help` for details.

For staged runtime changes, the commit hook reduces the container work to Kodi API scenarios and an x86_64 native backend smoke test in Ubuntu. Native source or build-system changes rebuild the affected backend matrix, while the default full suite remains both architectures across Ubuntu and Fedora. Pull requests also run a dedicated Native backend CI workflow that checks style, unit tests, and builds the complete architecture matrix.

Hardware-dependent playback is not part of the commit hook. To test real audio handoff, run the native Kodi harness on a device with ALSA hardware and a Sendspin server:

```bash
SENDSPIN_SERVER_URL=ws://<server>:8927/sendspin tests/kodi/native_harness.sh
```

The Music Assistant playback test is also available with `tests/kodi/native_playback_test.sh` when its server token and target hardware are configured.

### Implementation notes

When the service starts, it detects the host architecture and launches the matching backend from `resources/bin/<arch>/sendspin-kodi-backend`. The backend advertises Kodi as a Sendspin player using mDNS and the `_sendspin._tcp` service on port `8928` with the `/sendspin` path. If a server WebSocket URL is configured, it connects directly to that address; otherwise it waits for an inbound server connection. On Linux, the backend links to Avahi's client library for DNS-SD advertisement. The Kodi Python service communicates with the backend over a UNIX domain socket (`control.sock`).

#### Audio handoff

To avoid Kodi and ALSA device locking conflicts, the service coordinates playback transitions:

- **Pause:** Return the audio device to Kodi and pause the silent Kodi track.
- **Stop or idle:** After a 2.5-second grace period, return the audio device to Kodi and stop the silent track.
- **Play or resume:** Switch Kodi to a silent alternate output, wait for Kodi's audio engine to release the hardware, then acquire the device for Sendspin. The current Sendspin stream continues without a forced pause/resume reset. Track metadata is updated in Kodi without restarting playback.

#### Local control API

The service communicates with the native backend over a local UNIX domain socket. For testing and external integrations, it also provides an HTTP proxy:

- `http://127.0.0.1:59999`
- `POST /control` for playback commands
- `GET /state` for current track, playback, and volume state

See [SENDSPIN_CONTROL_API.md](SENDSPIN_CONTROL_API.md) for the HTTP contract and examples.

### Release and packaging

Before packaging, sync the Python dependencies listed in `pyproject.toml` into the add-on:

```bash
python scripts/get_libs.py
```

Build and validate all native backends before creating a release:

```bash
scripts/build_native_backends_all.sh
python scripts/release.py --check --token GITHUB_TOKEN
```

To create and validate a local ZIP without creating a draft release:

```bash
python scripts/release.py --package
```

The release workflow creates a draft with the ZIP attached. Choose `latest` or `pre-release`, review the generated notes (or supply custom notes), then publish the draft in GitHub. The tag is derived from the add-on version (`v<version>`).

Renovate checks dependency updates on a weekly schedule and includes pinned `sendspin-cpp` releases, Python packages, GitHub Actions, and Python versions. Python is intentionally restricted to 3.11 because Kodi on supported devices requires that runtime line.

For local release preparation:

```bash
# Create a draft with GitHub-generated notes:
python scripts/release.py --draft --token GITHUB_TOKEN

# Create a pre-release draft or provide custom notes:
python scripts/release.py --draft --release-type pre-release --token GITHUB_TOKEN
python scripts/release.py --draft --notes "Highlights and upgrade notes" --token GITHUB_TOKEN

# Force-create a draft despite non-critical check failures; the full native
# architecture matrix is still required:
python scripts/release.py --draft --force --token GITHUB_TOKEN
```

Plugin versions must follow the `YYYY.Month.Patch` calendar format (for example, `2026.5.0`).
