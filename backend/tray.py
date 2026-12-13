"""Native GNOME StatusNotifierItem + D-Bus menu tray icon for Monster Control Center."""

import os
import shutil
import subprocess
import threading
from typing import Any, Callable

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="ContextMenu">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Activate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Scroll">
      <arg type="i" name="delta" direction="in"/>
      <arg type="s" name="orientation" direction="in"/>
    </method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewAttentionIcon"/>
    <signal name="NewOverlayIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus">
      <arg type="s" name="status"/>
    </signal>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="u" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
  </interface>
</node>
"""

DBUSMENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="updatesNeeded" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ias)" name="removedProps"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parent"/>
    </signal>
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
  </interface>
</node>
"""

_USER_ICON_DIR = os.path.expanduser("~/.local/share/icons/hicolor")
ICON_THEME_DIR = (
    _USER_ICON_DIR
    if os.path.isfile(os.path.join(_USER_ICON_DIR, "48x48", "apps", "com.monster.ControlCenter.png"))
    else "/usr/share/icons/hicolor"
)
ICON_PNG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets",
    "icon-48.png",
)
LAUNCHER_BIN = (
    shutil.which("monster-control-center")
    or ("/usr/bin/monster-control-center" if os.path.isfile("/usr/bin/monster-control-center") else os.path.expanduser("~/.local/bin/monster-control-center"))
)


def _load_sni_pixmaps() -> list[tuple[int, int, bytes]]:
    if not os.path.isfile(ICON_PNG_PATH):
        return []
    pixmaps: list[tuple[int, int, bytes]] = []
    try:
        base_pb = GdkPixbuf.Pixbuf.new_from_file(ICON_PNG_PATH)
        for size in (24, 48):
            pb = (
                base_pb
                if (base_pb.get_width() == size and base_pb.get_height() == size)
                else base_pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
            )
            if pb is None:
                continue
            if not pb.get_has_alpha():
                pb = pb.add_alpha(False, 0, 0, 0)
            w, h = pb.get_width(), pb.get_height()
            stride = pb.get_rowstride()
            pixels = pb.get_pixels()
            argb = bytearray(w * h * 4)
            dst = 0
            for y in range(h):
                row_off = y * stride
                for x in range(w):
                    src = row_off + x * 4
                    argb[dst] = pixels[src + 3]
                    argb[dst + 1] = pixels[src]
                    argb[dst + 2] = pixels[src + 1]
                    argb[dst + 3] = pixels[src + 2]
                    dst += 4
            pixmaps.append((w, h, bytes(argb)))
    except Exception:
        return []
    return pixmaps

PROFILE_LABELS = {
    "custom_silent_profile": "Silent (Sessiz)",
    "custom_cool_profile": "Cool (Dengeli)",
    "custom_freezy_profile": "Freezy (Turbo)",
}


class StatusNotifierTray:
    """Exports Monster Control Center onto GNOME's StatusNotifierWatcher system tray."""

    def __init__(
        self,
        get_active_profile: Callable[[], str],
        on_set_profile: Callable[[str], None],
        on_apply_preset: Callable[[str], None],
        on_quit_daemon: Callable[[], None],
    ) -> None:
        self._get_active_profile = get_active_profile
        self._on_set_profile = on_set_profile
        self._on_apply_preset = on_apply_preset
        self._on_quit_daemon = on_quit_daemon

        self._loop: GLib.MainLoop | None = None
        self._thread: threading.Thread | None = None
        self._conn: Gio.DBusConnection | None = None
        self._bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._owner_id = 0
        self._watch_id = 0
        self._reg_ids: list[int] = []
        self._revision = 1
        self._active_profile_id = ""

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="tray-sni", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._loop is not None:
            GLib.idle_add(self._shutdown_on_loop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def notify_profile_changed(self, profile_id: str) -> None:
        if profile_id == self._active_profile_id:
            return
        self._active_profile_id = profile_id
        if self._loop is not None and self._conn is not None:
            GLib.idle_add(self._emit_refresh)

    def _emit_refresh(self) -> bool:
        self._revision += 1
        if self._conn is not None:
            try:
                self._conn.emit_signal(
                    None,
                    "/StatusNotifierItem",
                    "org.kde.StatusNotifierItem",
                    "NewToolTip",
                    None,
                )
                self._conn.emit_signal(
                    None,
                    "/com/canonical/dbusmenu",
                    "com.canonical.dbusmenu",
                    "LayoutUpdated",
                    GLib.Variant("(ui)", (self._revision, 0)),
                )
            except Exception:
                pass
        return False

    def _shutdown_on_loop(self) -> bool:
        for rid in self._reg_ids:
            if self._conn is not None:
                try:
                    self._conn.unregister_object(rid)
                except Exception:
                    pass
        self._reg_ids.clear()
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
            self._watch_id = 0
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
            self._owner_id = 0
        if self._loop is not None:
            self._loop.quit()
        return False

    def _run(self) -> None:
        try:
            self._active_profile_id = self._get_active_profile()
        except Exception:
            pass

        self._loop = GLib.MainLoop()
        self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML)
        menu_info = Gio.DBusNodeInfo.new_for_xml(DBUSMENU_XML)

        self._reg_ids.append(
            self._conn.register_object(
                "/StatusNotifierItem",
                sni_info.interfaces[0],
                self._on_sni_method,
                self._on_sni_get_prop,
                None,
            )
        )
        self._reg_ids.append(
            self._conn.register_object(
                "/com/canonical/dbusmenu",
                menu_info.interfaces[0],
                self._on_menu_method,
                self._on_menu_get_prop,
                None,
            )
        )

        self._owner_id = Gio.bus_own_name_on_connection(
            self._conn,
            self._bus_name,
            Gio.BusNameOwnerFlags.NONE,
            lambda *_a: self._register_with_watcher(),
            None,
        )
        self._watch_id = Gio.bus_watch_name_on_connection(
            self._conn,
            "org.kde.StatusNotifierWatcher",
            Gio.BusNameWatcherFlags.NONE,
            lambda *_a: self._register_with_watcher(),
            None,
        )

        self._loop.run()

    def _register_with_watcher(self) -> None:
        if self._conn is None:
            return
        try:
            self._conn.call(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher",
                "org.kde.StatusNotifierWatcher",
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (self._bus_name,)),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
                None,
            )
        except Exception:
            pass

    def _launch_gui(self) -> None:
        try:
            subprocess.Popen(
                [LAUNCHER_BIN],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    def _on_sni_method(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        method: str,
        _params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method in ("Activate", "SecondaryActivate"):
            threading.Thread(target=self._launch_gui, daemon=True).start()
        invocation.return_value(None)

    def _on_sni_get_prop(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        prop: str,
    ) -> GLib.Variant | None:
        mode_label = PROFILE_LABELS.get(self._active_profile_id, "Aktif")
        props: dict[str, GLib.Variant] = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "monster-control-center"),
            "Title": GLib.Variant("s", "Monster Control Center"),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("u", 0),
            "IconName": GLib.Variant("s", "com.monster.ControlCenter"),
            "IconThemePath": GLib.Variant("s", ICON_THEME_DIR),
            "IconPixmap": GLib.Variant("a(iiay)", _load_sni_pixmaps()),
            "OverlayIconName": GLib.Variant("s", ""),
            "AttentionIconName": GLib.Variant("s", ""),
            "AttentionMovieName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant(
                "(sa(iiay)ss)",
                ("monster-control-center", [], "Monster Control Center", f"Mod: {mode_label}"),
            ),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/com/canonical/dbusmenu"),
        }
        return props.get(prop)

    def _build_menu_items(self) -> list[tuple[int, dict[str, GLib.Variant]]]:
        active = self._active_profile_id
        return [
            (
                1,
                {
                    "label": GLib.Variant("s", "Monster Control Center'ı Aç"),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (2, {"type": GLib.Variant("s", "separator"), "visible": GLib.Variant("b", True)}),
            (
                10,
                {
                    "label": GLib.Variant("s", "Mod: Silent (Sessiz)"),
                    "toggle-type": GLib.Variant("s", "radio"),
                    "toggle-state": GLib.Variant("i", 1 if active == "custom_silent_profile" else 0),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (
                11,
                {
                    "label": GLib.Variant("s", "Mod: Cool (Dengeli)"),
                    "toggle-type": GLib.Variant("s", "radio"),
                    "toggle-state": GLib.Variant("i", 1 if active == "custom_cool_profile" else 0),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (
                12,
                {
                    "label": GLib.Variant("s", "Mod: Freezy (Turbo)"),
                    "toggle-type": GLib.Variant("s", "radio"),
                    "toggle-state": GLib.Variant("i", 1 if active == "custom_freezy_profile" else 0),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (3, {"type": GLib.Variant("s", "separator"), "visible": GLib.Variant("b", True)}),
            (
                20,
                {
                    "label": GLib.Variant("s", "RGB: Monster Yeşili"),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (
                21,
                {
                    "label": GLib.Variant("s", "RGB: Müzik Ekolayzır"),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (
                22,
                {
                    "label": GLib.Variant("s", "RGB: Işıkları Kapat"),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
            (4, {"type": GLib.Variant("s", "separator"), "visible": GLib.Variant("b", True)}),
            (
                99,
                {
                    "label": GLib.Variant("s", "Arka Plan Servisini Durdur"),
                    "enabled": GLib.Variant("b", True),
                    "visible": GLib.Variant("b", True),
                },
            ),
        ]

    def _on_menu_method(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        method: str,
        params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method == "GetLayout":
            parent_id, _depth, _prop_names = params.unpack()
            items = self._build_menu_items()
            if parent_id == 0:
                children = [GLib.Variant("(ia{sv}av)", (item_id, props, [])) for item_id, props in items]
                layout = (0, {"children-display": GLib.Variant("s", "submenu")}, children)
            else:
                match = next(((iid, pr) for iid, pr in items if iid == parent_id), (parent_id, {}))
                layout = (match[0], match[1], [])
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self._revision, layout)))
            return

        if method == "GetGroupProperties":
            ids, _prop_names = params.unpack()
            items = dict(self._build_menu_items())
            out = [(iid, items[iid]) for iid in ids if iid in items]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (out,)))
            return

        if method == "GetProperty":
            iid, name = params.unpack()
            items = dict(self._build_menu_items())
            val = items.get(iid, {}).get(name, GLib.Variant("s", ""))
            invocation.return_value(GLib.Variant("(v)", (val,)))
            return

        if method == "Event":
            iid, event_id, _data, _ts = params.unpack()
            if event_id == "clicked":
                self._handle_menu_click(iid)
            invocation.return_value(None)
            return

        if method == "EventGroup":
            events = params.unpack()[0]
            for iid, event_id, _data, _ts in events:
                if event_id == "clicked":
                    self._handle_menu_click(iid)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
            return

        if method == "AboutToShow":
            self._active_profile_id = self._get_active_profile() or self._active_profile_id
            invocation.return_value(GLib.Variant("(b)", (True,)))
            return

        if method == "AboutToShowGroup":
            self._active_profile_id = self._get_active_profile() or self._active_profile_id
            ids = params.unpack()[0]
            invocation.return_value(GLib.Variant("(aiai)", (ids, [])))
            return

        invocation.return_value(None)

    def _handle_menu_click(self, item_id: int) -> None:
        actions: dict[int, Callable[[], Any]] = {
            1: self._launch_gui,
            10: lambda: self._on_set_profile("custom_silent_profile"),
            11: lambda: self._on_set_profile("custom_cool_profile"),
            12: lambda: self._on_set_profile("custom_freezy_profile"),
            20: lambda: self._on_apply_preset("monster_green"),
            21: lambda: self._on_apply_preset("music_vu"),
            22: lambda: self._on_apply_preset("night_off"),
            99: self._on_quit_daemon,
        }
        fn = actions.get(item_id)
        if fn:
            threading.Thread(target=fn, daemon=True).start()

    def _on_menu_get_prop(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface: str,
        prop: str,
    ) -> GLib.Variant | None:
        props: dict[str, GLib.Variant] = {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", []),
        }
        return props.get(prop)
