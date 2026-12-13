"""Real-time system telemetry collector for Monster / TongFang Linux laptops."""

from collections import deque
import json
import os
import subprocess
import threading
import time
from typing import Any


def _read_text(path: str, default: str = "") -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return default


def _read_int(path: str, default: int | None = None) -> int | None:
    raw = _read_text(path)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _parse_cpu_model() -> str:
    for line in _read_text("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return "Intel Core CPU"


class TelemetryCollector:
    """Samples CPU, GPU, RAM, NVMe SSDs, battery, and fan sensors at 1 Hz."""

    def __init__(self, interval_sec: float = 1.0) -> None:
        self.interval_sec = interval_sec
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._cpu_model = _parse_cpu_model()
        self._prev_cpu_times: dict[str, tuple[int, int]] = {}
        self._prev_disk_io: dict[str, tuple[int, int, float]] = {}
        self._history: deque[dict[str, Any]] = deque(maxlen=60)
        self._latest: dict[str, Any] = {}
        self._last_read_ts: float = 0.0
        self._last_sample_ts: float = 0.0

        # Prime one sample immediately so initial GET /api/telemetry is populated.
        self._sample_once()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="telemetry", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        self._last_read_ts = now
        if now - self._last_sample_ts > 2.0:
            try:
                self._sample_once()
            except Exception:
                pass
        with self._lock:
            return {
                **self._latest,
                "history": list(self._history),
            }

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            started = time.monotonic()
            if started - self._last_read_ts <= 8.0:
                try:
                    self._sample_once()
                except Exception:
                    pass
            elapsed = time.monotonic() - started
            wait_time = max(0.2, self.interval_sec - elapsed)
            self._stop_event.wait(wait_time)

    def _sample_cpu(self) -> dict[str, Any]:
        total_pct = 0.0
        cores_pct: list[float] = []
        new_times: dict[str, tuple[int, int]] = {}

        for line in _read_text("/proc/stat").splitlines():
            if not line.startswith("cpu"):
                continue
            parts = line.split()
            name = parts[0]
            nums = [int(x) for x in parts[1:11]]
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
            total = sum(nums)
            new_times[name] = (idle, total)

            if name in self._prev_cpu_times:
                prev_idle, prev_total = self._prev_cpu_times[name]
                d_total = total - prev_total
                d_idle = idle - prev_idle
                pct = ((d_total - d_idle) / d_total * 100.0) if d_total > 0 else 0.0
                pct = max(0.0, min(100.0, round(pct, 1)))
            else:
                pct = 0.0

            if name == "cpu":
                total_pct = pct
            else:
                cores_pct.append(pct)

        self._prev_cpu_times = new_times

        freqs_mhz: list[float] = []
        cpu_base = "/sys/devices/system/cpu"
        for entry in sorted(os.listdir(cpu_base)):
            if entry.startswith("cpu") and entry[3:].isdigit():
                khz = _read_int(os.path.join(cpu_base, entry, "cpufreq/scaling_cur_freq"))
                if khz:
                    freqs_mhz.append(khz / 1000.0)

        avg_ghz = round((sum(freqs_mhz) / len(freqs_mhz)) / 1000.0, 2) if freqs_mhz else 0.0
        max_ghz = round(max(freqs_mhz) / 1000.0, 2) if freqs_mhz else 0.0

        pkg_temp = None
        core_temps: list[float] = []
        for hw in os.listdir("/sys/class/hwmon"):
            hw_path = os.path.join("/sys/class/hwmon", hw)
            if _read_text(os.path.join(hw_path, "name")) == "coretemp":
                for fn in sorted(os.listdir(hw_path)):
                    if fn.startswith("temp") and fn.endswith("_input"):
                        prefix = fn[:-6]
                        val = _read_int(os.path.join(hw_path, fn))
                        if val is None:
                            continue
                        deg = round(val / 1000.0, 1)
                        label = _read_text(os.path.join(hw_path, f"{prefix}_label"))
                        if "Package" in label:
                            pkg_temp = deg
                        else:
                            core_temps.append(deg)
                break

        if pkg_temp is None and core_temps:
            pkg_temp = max(core_temps)

        return {
            "model": self._cpu_model,
            "util_pct": total_pct,
            "cores_pct": cores_pct,
            "core_count": len(cores_pct) or os.cpu_count() or 1,
            "avg_ghz": avg_ghz,
            "max_ghz": max_ghz,
            "temp_c": pkg_temp if pkg_temp is not None else 0.0,
            "core_max_c": max(core_temps) if core_temps else (pkg_temp or 0.0),
        }

    def _sample_gpu(self) -> dict[str, Any]:
        cmd = [
            "nvidia-smi",
            "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,clocks.current.graphics",
            "--format=csv,noheader,nounits",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=2.0, check=True)
            line = res.stdout.strip().splitlines()[0]
            cols = [c.strip() for c in line.split(",")]

            def _num(val: str, default: float = 0.0) -> float:
                try:
                    return float(val)
                except ValueError:
                    return default

            vram_used = int(_num(cols[3]))
            vram_total = int(_num(cols[4], 1))
            return {
                "available": True,
                "name": cols[0],
                "temp_c": round(_num(cols[1]), 1),
                "util_pct": round(_num(cols[2]), 1),
                "vram_used_mb": vram_used,
                "vram_total_mb": vram_total,
                "vram_pct": round(vram_used / max(vram_total, 1) * 100.0, 1),
                "power_w": round(_num(cols[5]), 1),
                "clock_mhz": int(_num(cols[6])),
            }
        except Exception:
            return {
                "available": False,
                "name": "NVIDIA GPU",
                "temp_c": 0.0,
                "util_pct": 0.0,
                "vram_used_mb": 0,
                "vram_total_mb": 0,
                "vram_pct": 0.0,
                "power_w": 0.0,
                "clock_mhz": 0,
            }

    def _sample_ram(self) -> dict[str, Any]:
        mem: dict[str, int] = {}
        for line in _read_text("/proc/meminfo").splitlines():
            if ":" not in line:
                continue
            k, rest = line.split(":", 1)
            val_str = rest.strip().split()[0]
            try:
                mem[k] = int(val_str)
            except ValueError:
                pass

        total_kb = mem.get("MemTotal", 1)
        avail_kb = mem.get("MemAvailable", mem.get("MemFree", 0))
        used_kb = max(0, total_kb - avail_kb)
        swap_total_kb = mem.get("SwapTotal", 0)
        swap_free_kb = mem.get("SwapFree", 0)
        swap_used_kb = max(0, swap_total_kb - swap_free_kb)

        return {
            "total_gb": round(total_kb / (1024 * 1024), 1),
            "used_gb": round(used_kb / (1024 * 1024), 1),
            "avail_gb": round(avail_kb / (1024 * 1024), 1),
            "util_pct": round(used_kb / max(total_kb, 1) * 100.0, 1),
            "swap_total_gb": round(swap_total_kb / (1024 * 1024), 1),
            "swap_used_gb": round(swap_used_kb / (1024 * 1024), 1),
        }

    def _sample_disks(self) -> dict[str, Any]:
        now = time.monotonic()
        disk_io: dict[str, tuple[float, float]] = {}
        new_io: dict[str, tuple[int, int, float]] = {}

        for line in _read_text("/proc/diskstats").splitlines():
            parts = line.split()
            if len(parts) < 14:
                continue
            dev = parts[2]
            if not dev.startswith("nvme") or "p" in dev.split("n", 2)[-1]:
                continue
            read_sec = int(parts[5])
            write_sec = int(parts[9])
            new_io[dev] = (read_sec, write_sec, now)
            if dev in self._prev_disk_io:
                pr, pw, pt = self._prev_disk_io[dev]
                dt = max(0.1, now - pt)
                r_mbs = max(0.0, (read_sec - pr) * 512 / (1024 * 1024) / dt)
                w_mbs = max(0.0, (write_sec - pw) * 512 / (1024 * 1024) / dt)
                disk_io[dev] = (round(r_mbs, 2), round(w_mbs, 2))
            else:
                disk_io[dev] = (0.0, 0.0)
        self._prev_disk_io = new_io

        # Map mounted partitions (/dev/nvmeXnYpZ -> mountpoints) from /proc/mounts without subprocesses
        mounts_by_nvme: dict[str, list[tuple[str, str]]] = {}
        seen_part_devs: set[str] = set()
        for line in _read_text("/proc/mounts").splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            src, mnt = parts[0], parts[1].replace("\\040", " ")
            if not src.startswith("/dev/nvme"):
                continue
            part_name = os.path.basename(src)
            if part_name in seen_part_devs:
                continue
            seen_part_devs.add(part_name)
            base_dev = part_name.split("p", 1)[0] if "p" in part_name else part_name
            mounts_by_nvme.setdefault(base_dev, []).append((part_name, mnt))

        nvmes: list[dict[str, Any]] = []
        for dev in sorted(os.listdir("/sys/block")):
            if not dev.startswith("nvme"):
                continue
            bpath = os.path.join("/sys/block", dev)
            model = _read_text(os.path.join(bpath, "device/model"), dev)
            sectors = _read_int(os.path.join(bpath, "size"), 0) or 0
            size_gb = round(sectors * 512 / (1000**3), 0)

            temp_c = None
            hwmon_dir = os.path.join(bpath, "device")
            for root_dir in (hwmon_dir, os.path.join(hwmon_dir, "hwmon")):
                if os.path.isdir(root_dir):
                    for sub in os.listdir(root_dir):
                        cand = os.path.join(root_dir, sub, "temp1_input")
                        if sub.startswith("hwmon") and os.path.exists(cand):
                            val = _read_int(cand)
                            if val is not None:
                                temp_c = round(val / 1000.0, 1)
                                break
                if temp_c is not None:
                    break

            used_bytes = 0
            total_bytes = 0
            mountpoints: list[str] = []
            for _part_name, mnt in mounts_by_nvme.get(dev, []):
                try:
                    vst = os.statvfs(mnt)
                    t_b = vst.f_blocks * vst.f_frsize
                    u_b = max(0, t_b - vst.f_bavail * vst.f_frsize)
                    if t_b > 0:
                        total_bytes += t_b
                        used_bytes += u_b
                        mountpoints.append(mnt)
                except OSError:
                    continue

            mounted = total_bytes > 0
            used_gb = round(used_bytes / (1024**3), 1) if mounted else 0.0
            mounted_total_gb = round(total_bytes / (1024**3), 1) if mounted else 0.0
            used_pct = round(used_bytes / total_bytes * 100.0, 1) if mounted else None

            r_mbs, w_mbs = disk_io.get(dev, (0.0, 0.0))
            nvmes.append(
                {
                    "device": dev,
                    "model": model,
                    "size_gb": int(size_gb),
                    "temp_c": temp_c if temp_c is not None else 0.0,
                    "read_mbs": r_mbs,
                    "write_mbs": w_mbs,
                    "mounted": mounted,
                    "used_gb": used_gb,
                    "mounted_total_gb": mounted_total_gb,
                    "used_pct": used_pct,
                    "mountpoints": mountpoints,
                }
            )

        st = os.statvfs("/")
        fs_total = st.f_blocks * st.f_frsize
        fs_free = st.f_bavail * st.f_frsize
        fs_used = max(0, fs_total - fs_free)

        return {
            "nvmes": nvmes,
            "root_used_gb": round(fs_used / (1024**3), 1),
            "root_total_gb": round(fs_total / (1024**3), 1),
            "root_pct": round(fs_used / max(fs_total, 1) * 100.0, 1),
        }

    def _sample_power_and_fans(self) -> dict[str, Any]:
        battery_pct = None
        battery_status = "Unknown"
        ac_online = None
        health_pct = None
        full_wh = None
        design_wh = None
        voltage_v = None
        cycle_count = None

        ps_dir = "/sys/class/power_supply"
        if os.path.isdir(ps_dir):
            for entry in sorted(os.listdir(ps_dir)):
                ep = os.path.join(ps_dir, entry)
                if entry.startswith("BAT") and battery_pct is None:
                    battery_pct = _read_int(os.path.join(ep, "capacity"))
                    battery_status = _read_text(os.path.join(ep, "status"), "Unknown")
                    cc = _read_int(os.path.join(ep, "cycle_count"))
                    if cc is not None and cc > 0:
                        cycle_count = cc
                    v_now = _read_int(os.path.join(ep, "voltage_now"))
                    v_des = _read_int(os.path.join(ep, "voltage_min_design")) or v_now
                    if v_now is not None and v_now > 0:
                        voltage_v = round(v_now / 1_000_000.0, 2)

                    e_full = _read_int(os.path.join(ep, "energy_full"))
                    e_des = _read_int(os.path.join(ep, "energy_full_design"))
                    if e_full and e_des and e_des > 0:
                        health_pct = round(min(100.0, max(0.0, (e_full / e_des) * 100.0)), 1)
                        full_wh = round(e_full / 1_000_000.0, 1)
                        design_wh = round(e_des / 1_000_000.0, 1)
                    else:
                        c_full = _read_int(os.path.join(ep, "charge_full"))
                        c_des = _read_int(os.path.join(ep, "charge_full_design"))
                        if c_full and c_des and c_des > 0:
                            health_pct = round(min(100.0, max(0.0, (c_full / c_des) * 100.0)), 1)
                            if v_des and v_des > 0:
                                full_wh = round((c_full * v_des) / 1e12, 1)
                                design_wh = round((c_des * v_des) / 1e12, 1)
                elif entry.startswith("AC") or entry.startswith("ADP"):
                    online = _read_int(os.path.join(ep, "online"))
                    if online is not None:
                        ac_online = bool(online)

        tcc_fans: dict[str, Any] = {}
        try:
            res = subprocess.run(
                [
                    "busctl",
                    "--json=short",
                    "call",
                    "com.tuxedocomputers.tccd",
                    "/com/tuxedocomputers/tccd",
                    "com.tuxedocomputers.tccd",
                    "GetFanDataJSON",
                ],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=True,
            )
            payload = json.loads(res.stdout)
            fan_data = json.loads(payload["data"][0])
            tcc_fans = {
                "cpu_temp": fan_data.get("cpu", {}).get("temp", {}).get("data", -1),
                "cpu_speed": fan_data.get("cpu", {}).get("speed", {}).get("data", -1),
                "gpu_temp": fan_data.get("gpu1", {}).get("temp", {}).get("data", -1),
                "gpu_speed": fan_data.get("gpu1", {}).get("speed", {}).get("data", -1),
            }
        except Exception:
            pass

        return {
            "battery_pct": battery_pct if battery_pct is not None else 100,
            "battery_status": battery_status,
            "ac_online": ac_online if ac_online is not None else True,
            "health_pct": health_pct,
            "full_wh": full_wh,
            "design_wh": design_wh,
            "voltage_v": voltage_v,
            "cycle_count": cycle_count,
            "fans": tcc_fans,
        }

    def _sample_once(self) -> None:
        cpu = self._sample_cpu()
        gpu = self._sample_gpu()
        ram = self._sample_ram()
        storage = self._sample_disks()
        power = self._sample_power_and_fans()
        ts = int(time.time())

        point = {
            "ts": ts,
            "cpu_util": cpu["util_pct"],
            "cpu_temp": cpu["temp_c"],
            "gpu_util": gpu["util_pct"],
            "gpu_temp": gpu["temp_c"],
            "ram_pct": ram["util_pct"],
        }

        with self._lock:
            self._latest = {
                "ts": ts,
                "cpu": cpu,
                "gpu": gpu,
                "ram": ram,
                "storage": storage,
                "power": power,
            }
            self._history.append(point)
            self._last_sample_ts = time.monotonic()
