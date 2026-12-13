#!/usr/bin/python3
"""Thin GTK4 + Libadwaita + WebKit 6.0 UI window for Monster Control Center."""

import os
import signal
import subprocess
import sys
import time
import urllib.request

os.environ.setdefault("WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS", "1")
os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("WebKit", "6.0")
from gi.repository import Adw, GLib, Gtk, WebKit  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DAEMON_PORT = 18472
DAEMON_URL = f"http://127.0.0.1:{DAEMON_PORT}/"


def _daemon_alive() -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{DAEMON_PORT}/api/daemon/status", timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def _ensure_daemon_running() -> None:
    if _daemon_alive():
        return

    subprocess.run(
        ["systemctl", "--user", "start", "monster-control-daemon.service"],
        capture_output=True,
        check=False,
    )
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if _daemon_alive():
            return
        time.sleep(0.15)

    # Fallback if systemd user unit is unavailable
    subprocess.Popen(
        ["/usr/bin/python3", os.path.join(BASE_DIR, "daemon.py")],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if _daemon_alive():
            return
        time.sleep(0.15)


class MonsterControlApp(Adw.Application):
    """Single-instance GTK4/Adwaita window connected to the persistent daemon."""

    def __init__(self) -> None:
        super().__init__(application_id="com.monster.ControlCenter")
        GLib.set_application_name("Monster Control Center")
        GLib.set_prgname("com.monster.ControlCenter")
        self._window: Adw.ApplicationWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        Gtk.Window.set_default_icon_name("com.monster.ControlCenter")

    def do_activate(self) -> None:
        _ensure_daemon_running()
        if self._window is not None:
            self._window.present()
            return

        win = Adw.ApplicationWindow(application=self)
        win.set_title("Monster Control Center")
        win.set_default_size(1260, 840)
        win.set_size_request(980, 680)
        win.set_icon_name("com.monster.ControlCenter")

        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Monster Control Center"))
        toolbar_view.add_top_bar(header)

        webview = WebKit.WebView()
        settings = webview.get_settings()
        settings.set_enable_developer_extras(False)
        webview.set_vexpand(True)
        webview.set_hexpand(True)
        webview.connect("decide-policy", self._on_decide_policy)
        webview.load_uri(DAEMON_URL)

        toolbar_view.set_content(webview)
        win.set_content(toolbar_view)
        self._window = win
        win.present()

    def _on_decide_policy(
        self,
        _webview: WebKit.WebView,
        decision: WebKit.PolicyDecision,
        decision_type: WebKit.PolicyDecisionType,
    ) -> bool:
        if decision_type in (
            WebKit.PolicyDecisionType.NAVIGATION_ACTION,
            WebKit.PolicyDecisionType.NEW_WINDOW_ACTION,
        ):
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not uri.startswith(DAEMON_URL):
                decision.ignore()
                return True
        return False


def main() -> int:
    app = MonsterControlApp()
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
