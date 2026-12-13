"""Direct USB HID controller for ITE 8291 (048d:ce00 keyboard + 048d:6005 light bar)."""

import fcntl
import os
import threading
import time
from typing import Iterable

# _IOC(3, 'H', 0x06, 9) -> HIDIOCSFEATURE(9)
HIDIOCSFEATURE_9 = 0xC0094806

KB_VID_PID = ("0000048D", "0000CE00")
BAR_VID_PID = ("0000048D", "00006005")


def _find_hidraw_path(target_vid: str, target_pid: str) -> str | None:
    base = "/sys/class/hidraw"
    if not os.path.isdir(base):
        return None
    for entry in sorted(os.listdir(base)):
        uevent_path = os.path.join(base, entry, "device", "uevent")
        try:
            with open(uevent_path, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError:
            continue
        for line in content.splitlines():
            if line.startswith("HID_ID="):
                parts = line.split("=", 1)[1].split(":")
                if len(parts) == 3 and parts[1].upper() == target_vid and parts[2].upper() == target_pid:
                    dev_path = os.path.join("/dev", entry)
                    if os.path.exists(dev_path):
                        return dev_path
    return None


class _HidNode:
    """Thread-safe wrapper around a single /dev/hidrawX node."""

    def __init__(self, label: str, vid: str, pid: str) -> None:
        self.label = label
        self.vid = vid
        self.pid = pid
        self._fd: int | None = None
        self._path: str | None = None
        self._last_error: str | None = None
        self._mode_brightness: int | None = None

    def _ensure_open(self) -> int:
        if self._fd is not None:
            return self._fd
        path = _find_hidraw_path(self.vid, self.pid)
        if not path:
            raise FileNotFoundError(f"{self.label} HID device not found")
        self._path = path
        self._fd = os.open(path, os.O_RDWR)
        self._mode_brightness = None
        self._last_error = None
        return self._fd

    def close(self) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
            self._mode_brightness = None

    def send_feature9(self, data: bytes) -> None:
        fd = self._ensure_open()
        buf = bytearray(9)
        buf[: len(data)] = data[:9]
        fcntl.ioctl(fd, HIDIOCSFEATURE_9, buf)

    def write_report65(self, data: bytes) -> int:
        fd = self._ensure_open()
        buf = bytearray(65)
        buf[: len(data)] = data[:65]
        written = os.write(fd, buf)
        if written != 65:
            raise OSError(f"Short HID write: {written}/65")
        return written

    def status(self) -> dict[str, str | bool | None]:
        path = self._path or _find_hidraw_path(self.vid, self.pid)
        return {
            "detected": path is not None,
            "path": path,
            "accessible": bool(path and os.access(path, os.R_OK | os.W_OK)),
            "error": self._last_error,
        }


class IonicoRGBHardware:
    """Controls the 4-zone keyboard (048d:ce00) and 22-LED front lightbar (048d:6005)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.keyboard = _HidNode("Ionico Keyboard", *KB_VID_PID)
        self.lightbar = _HidNode("Ionico Light Bar", *BAR_VID_PID)
        self._lightbar_protocol: str = "static_0x01"

    def set_lightbar_protocol(self, proto: str) -> None:
        if proto in ("direct_0x33", "row_0x16", "static_0x01"):
            with self._lock:
                self._lightbar_protocol = proto
                self.lightbar._mode_brightness = None

    def close(self) -> None:
        with self._lock:
            self.keyboard.close()
            self.lightbar.close()

    def get_status(self) -> dict[str, dict[str, str | bool | None]]:
        with self._lock:
            return {
                "keyboard": self.keyboard.status(),
                "lightbar": self.lightbar.status(),
            }

    def apply_keyboard(
        self,
        zones_rgb: Iterable[tuple[int, int, int]],
        brightness_hw: int,
        force_mode: bool = False,
    ) -> bool:
        brightness_hw = max(0, min(50, int(brightness_hw)))
        zones = list(zones_rgb)[:4]
        while len(zones) < 4:
            zones.append((0, 0, 0))

        with self._lock:
            try:
                if force_mode or self.keyboard._mode_brightness != brightness_hw:
                    self.keyboard.send_feature9(
                        bytes([0x00, 0x08, 0x02, 0x01, 0x00, brightness_hw, 0x08, 0x00, 0x00])
                    )
                    self.keyboard._mode_brightness = brightness_hw

                for idx, (r, g, b) in enumerate(zones):
                    self.keyboard.send_feature9(
                        bytes(
                            [
                                0x00,
                                0x14,
                                0x00,
                                idx + 1,
                                max(0, min(255, int(r))),
                                max(0, min(255, int(g))),
                                max(0, min(255, int(b))),
                                0x00,
                                0x00,
                            ]
                        )
                    )
                self.keyboard._last_error = None
                return True
            except OSError as exc:
                self.keyboard._last_error = str(exc)
                self.keyboard.close()
                return False

    def turn_off_keyboard(self) -> bool:
        with self._lock:
            try:
                self.keyboard.send_feature9(bytes([0x00, 0x09, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]))
                self.keyboard._mode_brightness = 0
                self.keyboard._last_error = None
                return True
            except OSError as exc:
                self.keyboard._last_error = str(exc)
                self.keyboard.close()
                return False

    def apply_lightbar(
        self,
        leds_rgb: Iterable[tuple[int, int, int]],
        brightness_hw: int,
        force_mode: bool = False,
    ) -> bool:
        del force_mode
        brightness_hw = max(0, min(50, int(brightness_hw)))
        leds = [
            (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))))
            for r, g, b in list(leds_rgb)[:22]
        ]
        while len(leds) < 22:
            leds.append((0, 0, 0))

        with self._lock:
            proto = self._lightbar_protocol
            try:
                if proto == "row_0x16":
                    # ITE 8291 rev 0.03 planar BGR row fallback
                    self.lightbar.send_feature9(
                        bytes([0x00, 0x08, 0x02, 0x33, 0x00, brightness_hw, 0x00, 0x00, 0x00])
                    )
                    time.sleep(0.0018)
                    self.lightbar.send_feature9(
                        bytes([0x00, 0x16, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
                    )
                    time.sleep(0.0018)
                    report = bytearray(65)
                    report[0] = 0x00
                    report[1] = 0x00
                    for idx in range(21):
                        r, g, b = leds[idx]
                        report[2 + idx] = b
                        report[23 + idx] = g
                        report[44 + idx] = r
                    self.lightbar.write_report65(bytes(report))
                    time.sleep(0.0018)
                elif proto == "static_0x01":
                    # Official Windows Control Center (usb.pcapng) 9-slot hardware static protocol:
                    # 14 00 01..09 R G B 00 00, followed by 08 02 01 05 <brightness> 08 00 00
                    bins_9 = (
                        (0, 2),
                        (2, 5),
                        (5, 7),
                        (7, 10),
                        (10, 12),
                        (12, 15),
                        (15, 17),
                        (17, 20),
                        (20, 22),
                    )
                    for slot_idx, (lo, hi) in enumerate(bins_9, start=1):
                        seg = leds[lo:hi]
                        n = len(seg)
                        r = sum(c[0] for c in seg) // n
                        g = sum(c[1] for c in seg) // n
                        b = sum(c[2] for c in seg) // n
                        self.lightbar.send_feature9(
                            bytes([0x00, 0x14, 0x00, slot_idx, r, g, b, 0x00, 0x00])
                        )
                        time.sleep(0.0006)
                    self.lightbar.send_feature9(
                        bytes([0x00, 0x08, 0x02, 0x01, 0x05, brightness_hw, 0x08, 0x00, 0x00])
                    )
                    time.sleep(0.0015)
                else:
                    # direct_0x33: keyRGB validated 048d:6005 sequence with per-report pacing
                    self.lightbar.send_feature9(
                        bytes([0x00, 0x08, 0x02, 0x33, 0x00, brightness_hw, 0x08, 0x00, 0x00])
                    )
                    time.sleep(0.0018)
                    self.lightbar.send_feature9(
                        bytes([0x00, 0x12, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
                    )
                    time.sleep(0.0018)

                    report = bytearray(65)
                    report[0] = 0x00
                    for idx in range(21):
                        r, g, b = leds[idx]
                        report[1 + 3 * idx] = r
                        report[2 + 3 * idx] = b
                        report[3 + 3 * idx] = g
                    self.lightbar.write_report65(bytes(report))
                    time.sleep(0.0018)

                    self.lightbar.send_feature9(
                        bytes([0x00, 0x12, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00])
                    )
                    time.sleep(0.0015)

                self.lightbar._mode_brightness = brightness_hw
                self.lightbar._last_error = None
                return True
            except OSError as exc:
                self.lightbar._last_error = str(exc)
                self.lightbar.close()
                return False

    def _send_lightbar_palette(self, slots: list[tuple[int, int, int]]) -> None:
        for slot_idx, (r, g, b) in enumerate(slots, start=1):
            self.lightbar.send_feature9(
                bytes(
                    [
                        0x00,
                        0x14,
                        0x00,
                        slot_idx,
                        max(0, min(255, int(r))),
                        max(0, min(255, int(g))),
                        max(0, min(255, int(b))),
                        0x00,
                        0x00,
                    ]
                )
            )
            time.sleep(0.0008)

    def apply_lightbar_hw_effect(
        self,
        mode_code: int,
        colors_7: Iterable[tuple[int, int, int]],
        brightness_hw: int,
        speed_0_10: int,
        direction: int = 0,
    ) -> bool:
        brightness_hw = max(0, min(50, int(brightness_hw)))
        speed = max(0, min(10, int(speed_0_10)))
        direction = max(0, min(4, int(direction)))
        slots = list(colors_7)[:7]
        if not slots:
            slots = [(0, 230, 118)]
        while len(slots) < 7:
            slots.append(slots[len(slots) % len(slots)])

        with self._lock:
            try:
                # Send palette slots before and after SetMode so ITE 8291 latches new colors cleanly.
                self._send_lightbar_palette(slots)
                time.sleep(0.001)
                self.lightbar.send_feature9(
                    bytes([0x00, 0x08, 0x02, mode_code & 0xFF, speed, brightness_hw, 0x08, direction, 0x00])
                )
                time.sleep(0.002)
                self._send_lightbar_palette(slots)
                time.sleep(0.001)
                self.lightbar._mode_brightness = None
                self.lightbar._last_error = None
                return True
            except OSError as exc:
                self.lightbar._last_error = str(exc)
                self.lightbar.close()
                return False

    def turn_off_lightbar(self) -> bool:
        with self._lock:
            try:
                self.lightbar.send_feature9(bytes([0x00, 0x09, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]))
                self.lightbar._mode_brightness = 0
                self.lightbar._last_error = None
                return True
            except OSError as exc:
                self.lightbar._last_error = str(exc)
                self.lightbar.close()
                return False
