import asyncio
import os
import re

import logger
import xbmc
import xbmcaddon
import xbmcgui
from async_utils import run_blocking
from service import SendspinServiceController

ADDON = xbmcaddon.Addon()
ADDON_PATH = ADDON.getAddonInfo("path")


def is_setting_enabled(name: str, default: bool = True) -> bool:
    value = ADDON.getSetting(name)
    if value == "":
        return default
    return value.lower() == "true"


def get_setting_int(name: str, default: int) -> int:
    try:
        return max(0, int(ADDON.getSetting(name)))
    except (TypeError, ValueError):
        return default


async def refresh_active_lyrics_window() -> str | None:
    """Reload the active skin window so its onload lyric hook sees new metadata."""
    # Kodi calls MusicVisualisation.xml's window "visualisation" in built-ins.
    window = "visualisation"
    if not window or not xbmc.getCondVisibility(f"Window.IsActive({window})"):
        return None

    # CU LRC and similar skin integrations are normally launched by a window's
    # onload handler. Reopening the media item alone does not reload that window.
    # Moving away and back leaves the Kodi player and Sendspin audio stream alone.
    xbmc.executebuiltin("ActivateWindow(Home)", True)
    await asyncio.sleep(0.15)
    xbmc.executebuiltin(f"ActivateWindow({window})", True)
    return window


async def refresh_lyrics(addon_id: str, title: str, artist: str, log) -> bool:
    """Restart the configured lyrics script against Kodi's current music tag."""
    addon_id = addon_id.strip()
    if not addon_id:
        return False
    if not re.fullmatch(r"[A-Za-z0-9._-]+", addon_id):
        log.warning("Ignoring invalid lyrics add-on ID: %r", addon_id)
        return False
    if not xbmc.getCondVisibility(f"System.HasAddon({addon_id})"):
        log.debug("Lyrics add-on %s is not installed; skipping refresh", addon_id)
        return False
    try:
        # Queue the stop without waiting: waiting for a modal lyrics script to
        # exit can block Kodi's GUI thread and freeze the whole application.
        log.info("Requesting stop for lyrics provider %s before refresh", addon_id)
        xbmc.executebuiltin(f"StopScript({addon_id})")
        await asyncio.sleep(0.3)
        xbmc.executebuiltin(f"RunScript({addon_id})")
        log.info("Requested lyrics script launch from %s for %s - %s", addon_id, artist, title)
        return True
    except Exception as e:
        log.warning("Could not trigger lyrics add-on %s: %s", addon_id, e)
        return False


def dummy_pause_timeout_expired(
    has_track: bool,
    is_playing: bool,
    paused_since: float | None,
    now: float,
    timeout_seconds: int,
) -> bool:
    return (
        has_track
        and not is_playing
        and paused_since is not None
        and timeout_seconds > 0
        and now - paused_since >= timeout_seconds
    )


class SendspinKodiPlayer(xbmc.Player):
    def __init__(self, controller: SendspinServiceController, monitor):
        super().__init__()
        self.controller = controller
        self.monitor = monitor

    def onPlayBackStopped(self):  # noqa: N802 - Kodi callback name
        if self.controller._should_forward_kodi_player_event():
            self.monitor.stop_event_triggered = True

    def onPlayBackResumed(self):  # noqa: N802 - Kodi callback name
        if self.controller._should_forward_kodi_player_event():
            self.controller.logger.info("Kodi player resume callback received.")
            self.monitor.resume_event_triggered = True


def forward_kodi_pause_state_change(
    controller: SendspinServiceController,
    is_kodi_playing: bool,
    is_kodi_paused: bool,
    previous_pause_state: bool,
    allow_resume: bool = True,
) -> bool:
    if not is_kodi_playing:
        return False
    if is_kodi_paused != previous_pause_state:
        if is_kodi_paused:
            controller.handle_kodi_pause()
        elif allow_resume:
            controller.handle_kodi_resume()
    return is_kodi_paused


def kodi_dummy_stop_confirmed(
    dummy_was_playing: bool,
    dummy_is_playing: bool,
    sendspin_is_playing: bool,
    user_released_audio: bool,
    missing_seconds: float,
    grace_seconds: float = 1.0,
) -> bool:
    return (
        dummy_was_playing
        and not dummy_is_playing
        and sendspin_is_playing
        and not user_released_audio
        and missing_seconds >= grace_seconds
    )


def get_state_volume(state: dict) -> tuple[int, bool] | None:
    volume_payload = state.get("volume")
    if not isinstance(volume_payload, dict):
        return None

    sendspin_volume = volume_payload.get("volume")
    muted = volume_payload.get("muted", False)

    if sendspin_volume is None:
        return None

    try:
        return max(0, min(100, int(sendspin_volume))), bool(muted)
    except (TypeError, ValueError):
        return None


def is_sendspin_active(track_info: dict, playback_state: dict, audio_state: dict) -> bool:
    if audio_state.get("stream_active", False):
        return True
    try:
        if float(playback_state.get("speed", 0)) > 0:
            return True
    except (TypeError, ValueError):
        pass
    if not track_info:
        return False
    try:
        return float(playback_state.get("speed", 0)) > 0
    except (TypeError, ValueError):
        return False


class SendspinMonitor(xbmc.Monitor):
    def __init__(self, controller: SendspinServiceController, log):
        super().__init__()
        self.controller = controller
        self.log = log
        self.wake_event_triggered = False
        self.stop_event_triggered = False
        self.resume_event_triggered = False
        self.audio_device_setting_changed = False

    def onNotification(self, sender, method, data):  # noqa: N802 - Kodi callback name
        if method == "System.OnWake":
            self.log.info("System wake notification received.")
            self.wake_event_triggered = True
        elif method in {"Player.OnStop", "Player.OnAVStop", "Player.OnPlayBackStopped"}:
            if self.controller._should_forward_kodi_player_event():
                self.log.info("Kodi playback stop notification received.")
                self.stop_event_triggered = True
        elif method in {"Player.OnResume", "Player.OnPlayBackResumed"}:
            if self.controller._should_forward_kodi_player_event():
                self.log.info("Kodi playback resume notification received.")
                self.resume_event_triggered = True

    def onSettingsChanged(self):  # noqa: N802 - Kodi callback name
        self.audio_device_setting_changed = True


async def run_session(controller: SendspinServiceController):
    """Kodi service lifecycle that claims the audio device only while Sendspin is active."""
    log = logger.init_logger()
    log.info("--- Sendspin Service Session Starting ---")

    try:
        log.info("Initializing Sendspin control session...")
        await controller.setup()

        monitor = SendspinMonitor(controller, log)
        player = SendspinKodiPlayer(controller, monitor)
        dummy_path = os.path.join(ADDON_PATH, "resources", "silent.mp3")

        rewind_before_end_seconds = 5.0
        poll_interval_seconds = 0.5
        volume_poll_interval_seconds = 1.0
        last_volume_poll_time = 0.0
        last_seen_sendspin_volume_state = None
        last_seen_kodi_volume_state = None
        last_seen_metadata = None
        last_kodi_pause_state = False
        pending_kodi_resume_since = None
        pending_kodi_resume_from_callback = False
        current_duration = 0
        audio_claimed = False
        dummy_playback_unavailable_logged = False
        dummy_player_restart_until = 0.0
        paused_ticks = 0
        user_released_audio = False
        stop_requested = False
        dummy_playback_was_active = False
        dummy_playback_missing_since = None
        pending_reset_resume = False
        reset_retry_count = 0
        reset_wait_ticks = 0
        connection_seen = False
        connection_lost_since = None
        connection_stale_grace_seconds = 15.0
        dummy_pause_timeout_seconds = get_setting_int("dummy_pause_timeout_minutes", 10) * 60
        dummy_pause_started_at = None
        dummy_pause_timeout_handled = False

        list_item = xbmcgui.ListItem("Sendspin Active")
        music_tag = list_item.getMusicInfoTag()
        music_tag.setTitle("Sendspin Audio")
        music_tag.setArtist("Sendspin")

        async def start_playback():
            log.info("Starting dummy playback track...")
            player.play(dummy_path, list_item)
            await asyncio.sleep(1.0)
            try:
                player.updateInfoTag(list_item)
            except Exception as e:
                log.warning(f"Could not update playing info tag after playback start: {e}")
            # Route Kodi's playback stream to virtual null-sink to release physical audio hardware
            await run_blocking(controller.route_kodi_to_null_sink)
            await run_blocking(controller.suspend_physical_sinks, True)
            xbmc.executebuiltin("Dialog.Close(all, true)")
            if is_setting_enabled("activate_visualisation_enabled"):
                xbmc.executebuiltin("ActivateWindow(visualisation)")

        async def reset_session_state(reason: str):
            nonlocal audio_claimed
            nonlocal user_released_audio
            nonlocal paused_ticks
            nonlocal pending_reset_resume
            nonlocal reset_retry_count
            nonlocal reset_wait_ticks
            nonlocal last_seen_sendspin_volume_state
            nonlocal last_seen_metadata
            nonlocal current_duration

            log.warning("Resetting Kodi session state (%s)...", reason)
            if audio_claimed:
                log.info("Releasing audio to Kodi before backend recovery...")
                try:
                    await run_blocking(controller.release_sendspin_audio_to_kodi)
                except Exception as e:
                    log.warning(f"Could not release audio during backend recovery: {e}")

            if controller.native_backend_available:
                await run_blocking(controller.restart_native_backend)

            audio_claimed = False
            user_released_audio = False
            paused_ticks = 0
            pending_reset_resume = False
            reset_retry_count = 0
            reset_wait_ticks = 0
            last_seen_sendspin_volume_state = None
            last_seen_metadata = None
            current_duration = 0

        async def handle_kodi_audio_device_change():
            if not monitor.audio_device_setting_changed:
                return False

            monitor.audio_device_setting_changed = False
            changed_device = await run_blocking(controller.get_user_audio_device_change)
            if changed_device is None:
                return False

            log.info("Kodi audio device changed in settings: %s", changed_device)
            if audio_claimed:
                log.info("Releasing Sendspin audio before applying Kodi audio device change.")
                await run_blocking(controller.release_sendspin_audio)

            controller.update_sendspin_audio_device(changed_device)
            if controller.native_backend_available:
                await run_blocking(controller.restart_native_backend)
            return True

        log.info("Entering Sendspin service loop. Audio will be claimed on active playback.")

        while not monitor.abortRequested():
            if await handle_kodi_audio_device_change():
                audio_claimed = False
                user_released_audio = False
                pending_reset_resume = False
                reset_retry_count = 0
                reset_wait_ticks = 0
                last_seen_metadata = None
                current_duration = 0
                continue

            if monitor.wake_event_triggered:
                monitor.wake_event_triggered = False
                log.info("Processing Kodi wake event; resetting session state.")
                await reset_session_state("System.OnWake")
                connection_seen = False
                connection_lost_since = None

            if monitor.stop_event_triggered:
                monitor.stop_event_triggered = False
                pending_kodi_resume_since = None
                pending_kodi_resume_from_callback = False
                stop_requested = True
                dummy_playback_was_active = False
                dummy_playback_missing_since = None
                log.info("Processing Kodi stop request; stopping Sendspin playback and releasing audio.")
                if controller.native_backend_available:
                    controller.send_stop()
                if audio_claimed:
                    await run_blocking(controller.release_sendspin_audio_to_kodi)
                audio_claimed = False
                user_released_audio = True
                pending_reset_resume = False
                reset_retry_count = 0
                reset_wait_ticks = 0
                last_seen_metadata = None
                paused_ticks = 0
                try:
                    if player.isPlaying() and "silent.mp3" in player.getPlayingFile():
                        controller.suppress_kodi_player_events()
                        player.stop()
                except Exception as e:
                    log.warning(f"Could not stop the dummy Kodi player after manual stop: {e}")
                continue

            if monitor.resume_event_triggered:
                monitor.resume_event_triggered = False
                pending_kodi_resume_since = asyncio.get_running_loop().time()
                pending_kodi_resume_from_callback = True
                log.info("Queuing Kodi resume for stop confirmation.")

            was_audio_claimed_before = audio_claimed
            loop_time = asyncio.get_running_loop().time()
            sendspin_state = await run_blocking(controller.get_sendspin_state)
            track_info = {}
            playback_state = {}
            audio_state = {}
            sendspin_volume_state = None

            if controller.backend_needs_recovery():
                log.warning("Native backend process or control socket is unavailable; attempting recovery.")
                await reset_session_state("native backend unavailable or exited")
                connection_seen = False
                connection_lost_since = None
                continue

            if sendspin_state:
                track_info = sendspin_state.get("track") or {}
                playback_state = sendspin_state.get("playback") or {}
                audio_state = sendspin_state.get("audio") or {}
                sendspin_volume_state = get_state_volume(sendspin_state)

                connection_state = sendspin_state.get("connection")
                if isinstance(connection_state, dict) and isinstance(connection_state.get("connected"), bool):
                    if connection_state["connected"]:
                        connection_seen = True
                        connection_lost_since = None
                    elif connection_seen:
                        if connection_lost_since is None:
                            connection_lost_since = loop_time
                            log.warning("Sendspin server connection is no longer active; starting stale-session timer.")
                        elif loop_time - connection_lost_since >= connection_stale_grace_seconds:
                            await reset_session_state("stale Sendspin connection reported by control API")
                            connection_seen = False
                            connection_lost_since = None
                            continue

            has_track = bool(track_info)
            audio_active = audio_state.get("stream_active", False)
            try:
                speed = float(playback_state.get("speed", 0))
            except (TypeError, ValueError):
                speed = 0.0
            is_playing = audio_active or speed > 0.0

            if stop_requested:
                if is_playing:
                    await asyncio.sleep(poll_interval_seconds)
                    continue
                log.info("Sendspin backend confirmed stopped playback.")
                stop_requested = False

            if pending_reset_resume:
                paused_ticks = 0
                if audio_state.get("released", False):
                    log.info("Audio released during handoff resync; canceling resume retry.")
                    pending_reset_resume = False
                    reset_retry_count = 0
                elif not is_playing:
                    reset_retry_count += 1
                    if reset_retry_count <= 5:
                        log.warning(
                            f"Stream failed to resume after handoff resync (attempt {reset_retry_count}/5). Retrying play..."
                        )
                        await run_blocking(controller.send_play)
                        is_playing = True
                    else:
                        log.error("Stream failed to resume after 5 attempts. Giving up.")
                        pending_reset_resume = False
                        reset_retry_count = 0
                else:
                    if reset_wait_ticks > 0:
                        reset_wait_ticks -= 1
                    else:
                        log.info("Stream successfully resumed after handoff resync.")
                        pending_reset_resume = False
                        reset_retry_count = 0

            # Sync playback and audio device state
            is_kodi_playing = False
            if player.isPlaying():
                try:
                    is_kodi_playing = "silent.mp3" in player.getPlayingFile()
                except Exception as e:
                    log.warning(f"Could not read playing file: {e}")
            is_kodi_paused = xbmc.getCondVisibility("Player.Paused") if is_kodi_playing else False
            if pending_kodi_resume_since is not None:
                if stop_requested:
                    pending_kodi_resume_since = None
                    pending_kodi_resume_from_callback = False
                elif pending_kodi_resume_from_callback:
                    if loop_time - pending_kodi_resume_since >= 1.0:
                        pending_kodi_resume_since = None
                        pending_kodi_resume_from_callback = False
                        if is_kodi_playing:
                            log.info("Kodi resume callback confirmed; forwarding to Sendspin.")
                            controller.handle_kodi_resume()
                            last_kodi_pause_state = False
                        else:
                            log.info("Kodi player stopped during resume confirmation; treating it as a stop.")
                            monitor.stop_event_triggered = True
                            continue
                elif is_kodi_playing and is_kodi_paused:
                    pending_kodi_resume_since = None
                    last_kodi_pause_state = True
                elif loop_time - pending_kodi_resume_since >= 1.0:
                    pending_kodi_resume_since = None
                    pending_kodi_resume_from_callback = False
                    if is_kodi_playing:
                        log.info("Kodi resume confirmed; forwarding to Sendspin.")
                        controller.handle_kodi_resume()
                        last_kodi_pause_state = False
                    else:
                        log.info("Kodi dummy disappeared during resume confirmation; treating it as a stop.")
                        monitor.stop_event_triggered = True
                        continue
            elif is_kodi_playing and last_kodi_pause_state and not is_kodi_paused:
                if controller._should_forward_kodi_player_event():
                    # Some Kodi builds do not deliver onPlayBackResumed for the
                    # helper player. Confirm the unpaused state on the next polls.
                    pending_kodi_resume_since = loop_time
            else:
                last_kodi_pause_state = forward_kodi_pause_state_change(
                    controller,
                    is_kodi_playing,
                    is_kodi_paused,
                    last_kodi_pause_state,
                    allow_resume=False,
                )

            if pending_kodi_resume_since is not None:
                # Sendspin is still paused while we confirm Kodi's resume. Do not
                # let the paused-state sync immediately pause the dummy again.
                await asyncio.sleep(poll_interval_seconds)
                continue

            if is_playing or not has_track:
                dummy_pause_started_at = None
                dummy_pause_timeout_handled = False
            elif dummy_pause_timeout_seconds > 0 and dummy_pause_started_at is None:
                dummy_pause_started_at = loop_time

            if not dummy_pause_timeout_handled and dummy_pause_timeout_expired(
                has_track,
                is_playing,
                dummy_pause_started_at,
                loop_time,
                dummy_pause_timeout_seconds,
            ):
                dummy_pause_timeout_handled = True
                if is_kodi_playing:
                    log.info(
                        "Sendspin has been paused for %s minutes; stopping Kodi dummy playback.",
                        dummy_pause_timeout_seconds // 60,
                    )
                    controller.suppress_kodi_player_events(3.0)
                    try:
                        player.stop()
                    except Exception as e:
                        log.warning(f"Could not stop Kodi dummy playback after pause timeout: {e}")

            if is_kodi_playing:
                dummy_playback_was_active = True
                dummy_playback_missing_since = None
                dummy_player_restart_until = 0.0
            elif not is_playing:
                dummy_playback_was_active = False
                dummy_playback_missing_since = None
                dummy_player_restart_until = 0.0
            elif dummy_playback_was_active and not user_released_audio:
                if dummy_playback_missing_since is None:
                    dummy_playback_missing_since = loop_time
                    if dummy_player_restart_until > loop_time:
                        log.info("Kodi dummy player is reopening for metadata refresh; preserving Sendspin playback.")
                    else:
                        log.info(
                            "Kodi dummy player disappeared while Sendspin is playing; checking for a transient gap."
                        )
                if dummy_player_restart_until > loop_time:
                    await asyncio.sleep(poll_interval_seconds)
                    continue
                elif kodi_dummy_stop_confirmed(
                    dummy_playback_was_active,
                    is_kodi_playing,
                    is_playing,
                    user_released_audio,
                    loop_time - dummy_playback_missing_since,
                ):
                    log.info("Kodi dummy player stop confirmed by polling; stopping Sendspin playback.")
                    monitor.stop_event_triggered = True
                    continue

                await asyncio.sleep(poll_interval_seconds)
                continue

            if is_kodi_playing:
                user_released_audio = False
                dummy_playback_unavailable_logged = False
            elif not audio_claimed:
                dummy_playback_unavailable_logged = False

            if not has_track and not is_playing and not audio_claimed:
                # State 3: Stopped/Idle
                user_released_audio = False
                if is_kodi_playing:
                    log.info("Sendspin idle: stopping dummy playback.")
                    controller.suppress_kodi_player_events()
                    try:
                        player.stop()
                    except Exception as e:
                        log.warning(f"Could not stop player: {e}")
            else:
                # State 1 or 2: Playing or Paused
                if is_playing:
                    paused_ticks = 0
                    if not audio_claimed and not user_released_audio:
                        log.info("Sendspin playing: acquiring audio device.")
                        # Prepare Kodi's audio device (switch to alternate, suspend physical sinks, etc.)
                        await run_blocking(controller.prepare_kodi_audio_for_sendspin)

                        # Wait dynamically for Kodi to release the ALSA pcm device (up to 3.0s, polling every 100ms)
                        # This uses is_kodi_holding_pcm to prevent arbitrary static sleeps.
                        for attempt in range(30):
                            is_holding = await run_blocking(controller.is_kodi_holding_pcm)
                            if not is_holding:
                                log.info(f"Kodi released the ALSA device (detected after {attempt * 0.1:.1f}s).")
                                break
                            await asyncio.sleep(0.1)

                        # Now try to acquire the Sendspin daemon audio output (with quick retry in case of minor settling delays)
                        acquired = False
                        for _ in range(15):
                            if await run_blocking(controller.acquire_sendspin_audio):
                                acquired = True
                                break
                            await asyncio.sleep(0.1)

                        if acquired:
                            audio_claimed = True
                            await asyncio.sleep(0.2)  # Give the playback backend time to lock the hardware device
                            log.info("Playback active; resyncing stream after audio handoff...")
                            controller.suppress_kodi_player_events(3.0)
                            await run_blocking(controller.send_pause)
                            await asyncio.sleep(0.2)
                            await run_blocking(controller.send_play)
                            pending_reset_resume = True
                            reset_retry_count = 0
                            reset_wait_ticks = 1
                        else:
                            log.warning("Failed to acquire Sendspin audio device.")

                    if not is_kodi_playing:
                        if not is_playing and is_setting_enabled("require_dummy_playback") and was_audio_claimed_before:
                            log.info("Dummy playback stopped and Sendspin paused; releasing audio.")
                            controller.release_sendspin_audio_to_kodi()
                            audio_claimed = False
                            user_released_audio = True
                        elif not user_released_audio and (
                            not audio_claimed or is_setting_enabled("require_dummy_playback")
                        ):
                            log.info("Sendspin playing but dummy playback inactive: restarting dummy playback...")
                            await start_playback()
                            is_kodi_playing = True
                            is_kodi_paused = False
                        elif audio_claimed:
                            if not dummy_playback_unavailable_logged:
                                log.info("Kodi dummy playback is unavailable; continuing with native Sendspin audio.")
                                dummy_playback_unavailable_logged = True

                    if is_kodi_playing and is_kodi_paused and not controller.kodi_pause_is_pending():
                        log.info("Sendspin playing: resuming Kodi dummy playback.")
                        controller.suppress_kodi_player_events()
                        try:
                            player.pause()
                        except Exception as e:
                            log.warning(f"Could not pause player: {e}")
                else:
                    # State 2: Paused
                    user_released_audio = False
                    if audio_claimed:
                        paused_ticks += 1
                        if (
                            paused_ticks >= 5
                        ):  # 2.5 seconds (5 ticks * 0.5s) grace period of continuous paused state before releasing audio
                            log.info("Sendspin paused: releasing audio device back to Kodi.")
                            controller.release_sendspin_audio_to_kodi()
                            audio_claimed = False
                    else:
                        paused_ticks = 0

                    if is_kodi_playing and not is_kodi_paused:
                        log.info("Sendspin paused: pausing Kodi dummy playback.")
                        controller.suppress_kodi_player_events()
                        try:
                            player.pause()
                        except Exception as e:
                            log.warning(f"Could not pause player: {e}")

            # Handle volume sync
            if loop_time - last_volume_poll_time >= volume_poll_interval_seconds:
                last_volume_poll_time = loop_time
                kodi_volume_state = controller.get_kodi_volume_state()

                if last_seen_sendspin_volume_state is None:
                    last_seen_sendspin_volume_state = sendspin_volume_state
                elif (
                    audio_claimed
                    and sendspin_volume_state is not None
                    and sendspin_volume_state != last_seen_sendspin_volume_state
                ):
                    last_seen_sendspin_volume_state = sendspin_volume_state
                    sendspin_volume, sendspin_muted = sendspin_volume_state
                    kodi_volume = controller.apply_sendspin_volume_to_kodi(sendspin_volume, sendspin_muted)
                    kodi_volume_state = controller.get_kodi_volume_state()
                    last_seen_kodi_volume_state = kodi_volume_state
                    log.info(
                        "Applied Sendspin volume to Kodi: "
                        f"sendspin_volume={sendspin_volume} muted={sendspin_muted} kodi_volume={kodi_volume}"
                    )

                if last_seen_kodi_volume_state is None:
                    last_seen_kodi_volume_state = kodi_volume_state
                elif audio_claimed and kodi_volume_state != last_seen_kodi_volume_state:
                    last_seen_kodi_volume_state = kodi_volume_state
                    mapped_volume = controller.apply_kodi_volume_to_sendspin(kodi_volume_state)
                    log.info(
                        "Kodi volume changed: "
                        f"kodi_volume={kodi_volume_state['volume']} "
                        f"muted={kodi_volume_state['muted']} "
                        f"mapped_sendspin_volume={mapped_volume}"
                    )

                current_delay_ms = await run_blocking(controller.get_delay_ms_setting)
                server_delay_ms = await run_blocking(controller.reconcile_output_delay, current_delay_ms)
                if server_delay_ms is not None:
                    current_delay_ms = server_delay_ms
                if current_delay_ms != controller._last_applied_delay_ms:
                    if controller.set_sendspin_delay(current_delay_ms):
                        log.info("Applied Sendspin delay from Kodi setting: %sms", current_delay_ms)

            # Handle metadata updates
            if has_track and track_info:
                title = track_info.get("title")
                artist = track_info.get("artist") or "Unknown Artist"
                album = track_info.get("album") or "Unknown Album"
                artwork_url = track_info.get("artwork_url")
                metadata = (title, artist, album, artwork_url)
                track_changed = last_seen_metadata is None or (title, artist) != last_seen_metadata[:2]
                lyrics_method = ADDON.getSetting("lyrics_refresh_method").strip().lower() or "cu_lrc"

                if title and metadata != last_seen_metadata:
                    list_item.setLabel(title)

                    tag = list_item.getMusicInfoTag()
                    tag.setMediaType("song")
                    tag.setTitle(title)
                    tag.setArtist(artist)
                    tag.setAlbum(album)

                    log.info(
                        "%s: %s - %s (%s)",
                        "Track changed to" if track_changed else "Track metadata updated",
                        tag.getArtist(),
                        tag.getTitle(),
                        tag.getAlbum(),
                    )
                    if track_changed:
                        user_released_audio = False

                    if artwork_url:
                        list_item.setArt({"thumb": artwork_url})

                    if is_kodi_playing:
                        if track_changed and lyrics_method == "reset_player":
                            log.info("Reopening Kodi dummy player to refresh player metadata.")
                            controller.suppress_kodi_player_events(3.0)
                            dummy_player_restart_until = asyncio.get_running_loop().time() + 3.0
                            dummy_playback_missing_since = None
                            current_duration = 0
                            try:
                                player.play(dummy_path, list_item)
                                is_kodi_playing = False
                                # Kodi opens the MP3 asynchronously. Give PAPlayer
                                # time to install the new item before pushing its
                                # InfoTag and asking the skin's lyrics hook to run.
                                await asyncio.sleep(0.5)
                                player.updateInfoTag(list_item)
                                current_tag = player.getMusicInfoTag()
                                log.info(
                                    "Kodi player metadata ready for lyrics refresh: %s - %s",
                                    current_tag.getArtist(),
                                    current_tag.getTitle(),
                                )
                                refreshed_window = await refresh_active_lyrics_window()
                                if refreshed_window:
                                    log.info(
                                        "Reloaded active Kodi window %s for updated track metadata.", refreshed_window
                                    )
                            except Exception as e:
                                dummy_player_restart_until = 0.0
                                log.warning("Could not reopen Kodi dummy player for metadata refresh: %s", e)
                        else:
                            try:
                                player.updateInfoTag(list_item)
                            except Exception as e:
                                log.warning(f"Could not update playing info tag: {e}")
                    elif (
                        track_changed
                        and lyrics_method == "reset_player"
                        and dummy_player_restart_until > asyncio.get_running_loop().time()
                    ):
                        # A second track arrived before Kodi reported the first
                        # reopen complete. Replace its queued item with the latest tag.
                        controller.suppress_kodi_player_events(3.0)
                        dummy_player_restart_until = asyncio.get_running_loop().time() + 3.0
                        try:
                            player.play(dummy_path, list_item)
                        except Exception as e:
                            dummy_player_restart_until = 0.0
                            log.warning("Could not update Kodi dummy player during metadata refresh: %s", e)
                    elif (
                        track_changed
                        and is_playing
                        and (not audio_claimed or is_setting_enabled("require_dummy_playback"))
                    ):
                        await start_playback()

                    if track_changed and lyrics_method == "cu_lrc":
                        await refresh_lyrics(ADDON.getSetting("lyrics_addon_id"), title, artist, log)
                    last_seen_metadata = metadata

            # Handle seeking and duration sync
            if has_track and playback_state and is_kodi_playing:
                try:
                    position = playback_state.get("position", 0)
                    duration = playback_state.get("duration", 0)

                    if duration > 0 and duration != current_duration:
                        player.getMusicInfoTag().setDuration(int(duration))
                        current_duration = duration

                    current_kodi_pos = player.getTime()
                    if abs(current_kodi_pos - position) > 2.0:
                        player.seekTime(position)
                except Exception as e:
                    log.warning(f"Could not sync playback position/duration: {e}")

            # Dummy track EOF loop/rewind check
            if is_kodi_playing:
                try:
                    total_time = player.getTotalTime()
                    current_time = player.getTime()
                except RuntimeError as e:
                    log.warning(f"Could not read dummy playback position: {e}")
                    await asyncio.sleep(poll_interval_seconds)
                    continue

                if total_time > rewind_before_end_seconds:
                    remaining_time = total_time - current_time
                    if remaining_time <= rewind_before_end_seconds:
                        log.info(
                            f"Dummy track nearing EOF ({current_time:.1f}/{total_time:.1f}s). Seeking back to start."
                        )
                        player.seekTime(0)
                        await asyncio.sleep(1.0)
                        continue

            await asyncio.sleep(poll_interval_seconds)

    except Exception as e:
        log.error(f"Async loop encountered an error: {e}")
    finally:
        log.info("Starting cleanup and audio restoration.")
        await controller.cleanup()
        log.info("--- Sendspin Service Session Finished ---")
