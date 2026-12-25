# Sendspin Audio Service for Kodi

[![Latest release](https://img.shields.io/github/v/release/shardshunt/Sendspin-kodi?label=latest%20release)](https://github.com/shardshunt/Sendspin-kodi/releases/latest)
[![Release downloads](https://img.shields.io/github/downloads/shardshunt/Sendspin-kodi/total?label=downloads)](https://github.com/shardshunt/Sendspin-kodi/releases)
[![GitHub stars](https://img.shields.io/github/stars/shardshunt/Sendspin-kodi?style=social)](https://github.com/shardshunt/Sendspin-kodi/stargazers)

`service.sendspin` lets a Linux-based Kodi device play audio from a Sendspin server as a synchronized player.

This addon was developed with the assistance of AI.



## Requirements

- Kodi with Python add-on support, running on Linux with ALSA audio.
- A Sendspin server, such as Music Assistant 2.10.7 or later.
- Kodi and the server on the same network for automatic discovery.

The add-on includes native backends for `x86_64`, `i386`, `aarch64`, and `armv7`.

## Install

### Recommended: install from the Sendspin Kodi Repository

Install the repository once to receive add-on updates through Kodi:

1. Download [repository.sendspin.zip](https://shardshunt.github.io/Sendspin-kodi/repository.sendspin.zip).
2. In Kodi, choose **Add-ons → Install from zip file** and select the downloaded ZIP. Allow installation from unknown sources if prompted.
3. Choose **Install from repository → Sendspin Kodi Repository → Music add-ons**.
4. Select **Sendspin Audio Service** and choose **Install**.

### Alternative: install a release ZIP

Download `service.sendspin.zip` from the [latest stable release](https://github.com/shardshunt/Sendspin-kodi/releases/latest) and install it through **Add-ons → Install from zip file**. This does not configure automatic updates through the Kodi repository.

The service starts with Kodi. Once connected, select the Kodi player from your Sendspin server.

## Settings

Open **Add-ons → My add-ons → Music add-ons → Sendspin Audio Service → Configure**.

### Playback

- **Static playback delay (ms)** — playback timing adjustment. Range `0`–`5000`, in `50` ms steps. Default: `0`. If using music assistant I recommend you use the web interface for this.
- **Kodi to Sendspin volume scale** — volume multiplier; `1.0` maps levels 1:1. Default: `1.0`. Useful where the sendspin does not align with kodi at the same volume setting.
- **Refresh lyrics when the Sendspin track changes** — asks the configured lyrics script to look up lyrics after the track title or artist changes. Default: enabled.
- **Lyrics script add-on ID** — provider to refresh after each track change. Default: `script.cu.lrclyrics` (CU LRC Lyrics). Sendspin stops the existing invocation of this provider, then launches it again so it performs a fresh lookup. If the configured provider is missing, Sendspin skips the lookup. Other providers need to support Kodi's `RunScript`; Kodi has no shared lyrics refresh protocol. Leave blank to disable it.

### Connection

- **Sendspin server WebSocket URL (optional)** — leave blank for discovery, or enter a server URL such as `ws://192.168.1.10:8927/sendspin`. Default: blank.
- **HTTP control API port** *(advanced)* — port used for the fallback HTTP control API. Default: `59999`.
- **HTTP control API URL override** *(advanced)* — optional fallback API URL. Usually leave blank; the add-on normally uses its native backend directly. Default: blank.

### Client

- **Native backend executable path** *(advanced)* — leave blank to use the bundled backend. Default: blank.
- **Sendspin player name** — name shown to the server. Default: `Kodi`.
- **Audio device override** *(advanced)* — ALSA device for Sendspin playback; leave blank to detect Kodi's device. Default: blank.
- **Fallback audio device index or ALSA name** — used when automatic device detection cannot identify the output. Default: `0` (first detected ALSA playback device).
- **Enable multi-instance guard** — prevents duplicate service instances. Default: enabled.
- **Activate visualisation window** — opens Kodi's music visualisation during playback. Default: enabled.
- **Lyrics refresh method** — choose how Kodi refreshes lyrics after a Sendspin track change: `CU LRC Lyrics provider` stops and relaunches the configured script; `Reset Kodi player` reopens the silent helper and reloads the active music visualisation window; `None` updates metadata without triggering a lyrics refresh. Default: `CU LRC Lyrics provider`.
- **Lyrics provider add-on ID** — script add-on ID used by the provider method. Default: `script.cu.lrclyrics`. CU LRC Lyrics must be installed for the default provider method; if it is missing, the refresh is skipped. Other compatible script providers can be entered here.
- **Require Kodi helper playback** — keeps Kodi's silent helper track active and releases audio if Kodi stops it while Sendspin is paused. Default: enabled.

## Troubleshooting

- **Kodi does not appear on the server:** Check network discovery or enter the server WebSocket URL in the add-on settings.
- **No sound:** Check Kodi's audio output and ALSA device. If needed, set **Audio device override**.
- **Audio is out of sync:** Adjust **Static playback delay (ms)**.

## Development

### Build native backends

Build all supported architectures with Podman:

```bash
scripts/build_native_backends_all.sh
```

For development on one architecture:

```bash
scripts/build_native_backends_all.sh --arch x86_64
```

### Deploy to Kodi

```bash
KODI_IP=<device-ip> ./upload
```

### Checks

Install the commit hook and run the full check suite with:

```bash
uv run pre-commit install
scripts/full_test_suite.sh
```

The full suite requires Python 3.11, `uv`, Podman, and network access to fetch container images and packages.

### Release

Sync add-on dependencies, build all native backends, and validate the release package:

```bash
python scripts/get_libs.py
scripts/build_native_backends_all.sh
python scripts/release.py --check --token GITHUB_TOKEN
```

Create a draft release with:

```bash
python scripts/release.py --draft --token GITHUB_TOKEN
```

The draft includes the installable ZIP. Review it in GitHub and publish it to update the Kodi repository. Add `--release-type pre-release` to prepare a pre-release. Versions use the `YYYY.Month.Patch` format, such as `2026.5.0`.
