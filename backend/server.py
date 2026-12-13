"""Local HTTP + JSON API server bridging the WebKit UI and hardware backends."""

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import threading
from typing import Any
from urllib.parse import urlparse

from backend.rgb_engine import RGBEngine
from backend.telemetry import TelemetryCollector
from backend.tuxedo import TuxedoController


class _ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


class AppServer:
    """Hosts UI static assets and hardware control endpoints on 127.0.0.1."""

    def __init__(
        self,
        ui_dir: str,
        telemetry: TelemetryCollector,
        tuxedo: TuxedoController,
        rgb: RGBEngine,
        port: int = 18472,
    ) -> None:
        self.ui_dir = os.path.abspath(ui_dir)
        self.telemetry = telemetry
        self.tuxedo = tuxedo
        self.rgb = rgb
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.requested_port: int = port
        self.port: int = 0
        self._last_profile_id: str = ""

    def start(self) -> int:
        app = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status: int, payload: Any) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read_json_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path == "/api/daemon/status":
                    self._send_json(
                        HTTPStatus.OK,
                        {"running": True, "pid": os.getpid(), "port": app.port},
                    )
                    return
                if path == "/api/telemetry":
                    self._send_json(HTTPStatus.OK, app.telemetry.snapshot())
                    return
                if path == "/api/hardware":
                    hw = app.tuxedo.get_status()
                    hw["rgb_devices"] = app.rgb.hardware.get_status()
                    app._last_profile_id = hw.get("active_profile_id", "")
                    self._send_json(HTTPStatus.OK, hw)
                    return
                if path == "/api/hardware/active":
                    act = app.tuxedo.get_active_profile_fast()
                    pid = act.get("active_profile_id", "")
                    changed = bool(pid and app._last_profile_id and pid != app._last_profile_id)
                    if pid:
                        app._last_profile_id = pid
                    if changed:
                        app.rgb.on_perf_mode_changed(pid)
                    self._send_json(HTTPStatus.OK, {**act, "changed": changed})
                    return
                if path == "/api/rgb/state":
                    self._send_json(HTTPStatus.OK, app.rgb.get_state())
                    return
                if path == "/api/audio/sources":
                    self._send_json(HTTPStatus.OK, {"sources": app.rgb.list_audio_sources()})
                    return

                rel = "index.html" if path == "/" else path.lstrip("/")
                target = os.path.abspath(os.path.join(app.ui_dir, rel))
                if not target.startswith(app.ui_dir + os.sep) or not os.path.isfile(target):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    return

                ctype, _ = mimetypes.guess_type(target)
                with open(target, "rb") as f:
                    data = f.read()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                try:
                    body = self._read_json_body()
                    if path == "/api/hardware/profile":
                        pid = str(body.get("profile_id", ""))
                        res = app.tuxedo.set_profile(pid)
                        if res.get("ok"):
                            app._last_profile_id = pid
                            app.rgb.on_perf_mode_changed(pid)
                        self._send_json(HTTPStatus.OK, res)
                        return
                    if path == "/api/hardware/profile-notify":
                        pid = str(body.get("profile_id", ""))
                        if pid:
                            app._last_profile_id = pid
                            app.rgb.on_perf_mode_changed(pid)
                        self._send_json(HTTPStatus.OK, {"ok": True, "profile_id": pid})
                        return
                    if path == "/api/hardware/charging":
                        res = app.tuxedo.set_charging_profile(str(body.get("charging_profile", "")))
                        self._send_json(HTTPStatus.OK, res)
                        return
                    if path == "/api/hardware/fn-lock":
                        res = app.tuxedo.set_fn_lock(bool(body.get("enabled", False)))
                        self._send_json(HTTPStatus.OK, res)
                        return
                    if path == "/api/hardware/touchpad":
                        res = app.tuxedo.set_touchpad(bool(body.get("enabled", True)))
                        self._send_json(HTTPStatus.OK, res)
                        return
                    if path == "/api/rgb/config":
                        state = app.rgb.update_config(body)
                        if body.get("sync_with_perf_mode") or (
                            "perf_mode_presets" in body and state.get("config", {}).get("sync_with_perf_mode")
                        ):
                            act = app.tuxedo.get_active_profile_fast()
                            pid = act.get("active_profile_id", "")
                            if pid:
                                app._last_profile_id = pid
                                app.rgb.on_perf_mode_changed(pid)
                                state = app.rgb.get_state()
                        self._send_json(HTTPStatus.OK, state)
                        return
                    if path == "/api/rgb/preset/apply":
                        self._send_json(HTTPStatus.OK, app.rgb.apply_preset(str(body.get("preset_id", ""))))
                        return
                    if path == "/api/rgb/preset/save":
                        self._send_json(HTTPStatus.OK, app.rgb.save_custom_preset(str(body.get("name", ""))))
                        return
                    if path == "/api/rgb/preset/delete":
                        self._send_json(HTTPStatus.OK, app.rgb.delete_custom_preset(str(body.get("preset_id", ""))))
                        return

                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        self._httpd = _ReusableHTTPServer(("127.0.0.1", self.requested_port), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="http-api", daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
