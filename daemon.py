#!/usr/bin/python3
"""Persistent background daemon for Monster Control Center (RGB, telemetry, tray & mode sync)."""

import os
import signal
import sys
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.rgb_engine import RGBEngine  # noqa: E402
from backend.rgb_hid import IonicoRGBHardware  # noqa: E402
from backend.server import AppServer  # noqa: E402
from backend.telemetry import TelemetryCollector  # noqa: E402
from backend.tray import StatusNotifierTray  # noqa: E402
from backend.tuxedo import TuxedoController  # noqa: E402

DAEMON_PORT = 18472


def main() -> int:
    stop_event = threading.Event()
    telemetry = TelemetryCollector(interval_sec=1.0)
    tuxedo = TuxedoController()
    rgb_hw = IonicoRGBHardware()
    rgb_engine = RGBEngine(rgb_hw)
    server = AppServer(
        ui_dir=os.path.join(BASE_DIR, "ui"),
        telemetry=telemetry,
        tuxedo=tuxedo,
        rgb=rgb_engine,
        port=DAEMON_PORT,
    )

    init_act = tuxedo.get_active_profile_fast()
    server._last_profile_id = init_act.get("active_profile_id", "")

    def _set_profile_from_tray(pid: str) -> None:
        res = tuxedo.set_profile(pid)
        if res.get("ok"):
            server._last_profile_id = pid
            rgb_engine.on_perf_mode_changed(pid)
            tray.notify_profile_changed(pid)

    tray = StatusNotifierTray(
        get_active_profile=lambda: tuxedo.get_active_profile_fast().get("active_profile_id", ""),
        on_set_profile=_set_profile_from_tray,
        on_apply_preset=rgb_engine.apply_preset,
        on_quit_daemon=stop_event.set,
    )

    def _watcher() -> None:
        while not stop_event.is_set():
            stop_event.wait(2.0)
            if stop_event.is_set():
                break
            act = tuxedo.get_active_profile_fast()
            pid = act.get("active_profile_id", "")
            if pid and server._last_profile_id and pid != server._last_profile_id:
                server._last_profile_id = pid
                rgb_engine.on_perf_mode_changed(pid)
                tray.notify_profile_changed(pid)
            elif pid:
                server._last_profile_id = pid
                tray.notify_profile_changed(pid)

    telemetry.start()
    rgb_engine.start()
    server.start()
    tray.start()
    watcher_thread = threading.Thread(target=_watcher, name="tcc-watcher", daemon=True)
    watcher_thread.start()

    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    stop_event.wait()

    tray.stop()
    server.stop()
    rgb_engine.stop()
    telemetry.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
