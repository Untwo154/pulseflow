"""Обработка показаний: сглаживание, история, выбор диска, сумма Ethernet, цвета по порогам."""
from __future__ import annotations

import math
import re
import time
from collections import deque
from dataclasses import dataclass, field

HISTORY = 60

GREEN, YELLOW, ORANGE, RED = "#4cc46e", "#f2c440", "#f28c38", "#e5484d"
LEVEL_COLORS = (GREEN, YELLOW, ORANGE, RED)

# Виртуальные и туннельные адаптеры, которые не считаются в Ethernet
_NET_EXCLUDE = re.compile(
    r"tun_incy|wintun|virtualbox|vbox|npcap|loopback|hyper-v|vethernet|openvpn|tap-windows|tap-|\bdco\b|"
    r"wireguard|bluetooth|isatap|teredo|6to4|wan miniport|kernel debug|pseudo|vmware|zerotier|tailscale|"
    r"wi-?fi|wireless|802\.11|wlan|microsoft kernel|ip-https|ras async|nordlynx|radmin|hamachi",
    re.IGNORECASE,
)


def is_physical_ethernet(name: str) -> bool:
    return not _NET_EXCLUDE.search(name or "")


class Smoother:
    """Среднее за n последних опросов."""

    def __init__(self, n: int = 2):
        self.buf: deque = deque(maxlen=n)

    def push(self, v: float | None) -> float | None:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            self.buf.clear()
            return None
        self.buf.append(float(v))
        return sum(self.buf) / len(self.buf)


def level_of(value: float | None, limits) -> int:
    if value is None:
        return 0
    lvl = 0
    for i, lim in enumerate(limits):
        if value > lim:
            lvl = i + 1
    return lvl


class LevelHold:
    """Цвет меняется только если новый уровень держится hold_s секунд (не мигает на границе)."""

    def __init__(self, hold_s: float = 2.0):
        self.hold_s = hold_s
        self.level = 0
        self._cand = 0
        self._since = 0.0

    def update(self, lvl: int, now: float) -> int:
        if lvl == self.level:
            self._cand = lvl
            return self.level
        if lvl != self._cand:
            self._cand, self._since = lvl, now
        if now - self._since >= self.hold_s:
            self.level = lvl
        return self.level


class DiskSelector:
    """Показывается диск с наибольшей записью; другой выбирается, если он быстрее на 20 % 3 с подряд.
    Если запись на все диски меньше 1 МБ/с, выбор не меняется."""

    def __init__(self, ratio: float = 1.2, hold_s: float = 3.0, floor_bps: float = 1024 * 1024):
        self.ratio, self.hold_s, self.floor = ratio, hold_s, floor_bps
        self.current: str | None = None
        self._cand: str | None = None
        self._since = 0.0

    def update(self, writes: dict[str, float], now: float) -> str | None:
        if not writes:
            self.current = None
            return None
        if self.current not in writes:
            self.current = max(writes, key=lambda k: writes[k])
            self._cand = None
            return self.current
        if len(writes) == 1:
            return self.current
        best = max(writes, key=lambda k: writes[k])
        cur_w = writes[self.current]
        if max(writes.values()) < self.floor or best == self.current or writes[best] < max(cur_w, 1.0) * self.ratio:
            self._cand = None
            return self.current
        if best != self._cand:
            self._cand, self._since = best, now
        if now - self._since >= self.hold_s - 1e-9:
            self.current, self._cand = best, None
        return self.current


@dataclass
class Metric:
    key: str
    title: str
    percent: float | None = None
    info: str = ""
    info_level: int = 0          # уровень цвета для температуры
    level: int = 0
    history: deque = field(default_factory=lambda: deque(maxlen=HISTORY))
    details: list = field(default_factory=list)   # список дисков для подсказки


def fmt_rate(bps: float) -> str:
    if bps >= 1024 ** 3:
        return f"{bps / 1024 ** 3:.1f} ГБ/с".replace(".", ",")
    if bps >= 1024 ** 2:
        return f"{bps / 1024 ** 2:.0f} МБ/с"
    if bps >= 1024:
        return f"{bps / 1024:.0f} КБ/с"
    return f"{bps:.0f} Б/с"


def fmt_mbit(bytes_ps: float) -> str:
    v = bytes_ps * 8 / 1e6
    return f"{v:.0f}" if v >= 10 else f"{v:.1f}".replace(".", ",")


def disk_label(instance: str) -> str:
    # PDH: "0 C:" или "1 D: E:"
    parts = instance.split()
    if not parts:
        return "Диск"
    return "Диск " + " ".join(parts)


class Processor:
    """Превращает сырой отсчёт коллектора в набор Metric для отрисовки."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.disk_sel = DiskSelector()
        self.sm = {k: Smoother(2) for k in ("cpu", "gpu", "disk", "net", "cpu_t", "gpu_t")}
        self.hold = {k: LevelHold(2.0) for k in ("cpu", "gpu", "disk", "net", "cpu_t", "gpu_t")}
        self.metrics = {
            "cpu": Metric("cpu", "ЦП"),
            "gpu": Metric("gpu", "Видеокарта"),
            "disk": Metric("disk", "Диск"),
            "net": Metric("net", "Ethernet"),
        }

    def _lvl(self, key, value, limits, now):
        return self.hold[key].update(level_of(value, limits), now)

    def feed(self, raw: dict, now: float | None = None) -> dict[str, Metric]:
        now = time.monotonic() if now is None else now
        th = self.cfg["thresholds"]
        m = self.metrics

        cpu = self.sm["cpu"].push(raw.get("cpu_load"))
        cpu_t = self.sm["cpu_t"].push(raw.get("cpu_temp"))
        m["cpu"].percent = cpu
        m["cpu"].level = self._lvl("cpu", cpu, th["load"], now)
        m["cpu"].info = "—" if cpu_t is None else f"{cpu_t:.0f} °C"
        m["cpu"].info_level = self._lvl("cpu_t", cpu_t, th["cpu_temp"], now)

        gpu = self.sm["gpu"].push(raw.get("gpu_load"))
        gpu_t = self.sm["gpu_t"].push(raw.get("gpu_temp"))
        m["gpu"].percent = gpu
        m["gpu"].level = self._lvl("gpu", gpu, th["load"], now)
        m["gpu"].info = "—" if gpu_t is None else f"{gpu_t:.0f} °C"
        m["gpu"].info_level = self._lvl("gpu_t", gpu_t, th["gpu_temp"], now)

        disks: dict = raw.get("disks") or {}
        writes = {k: v.get("write_bps", 0.0) for k, v in disks.items()}
        sel = self.disk_sel.update(writes, now)
        if sel is not None:
            d = disks[sel]
            busy = self.sm["disk"].push(d.get("busy"))
            m["disk"].title = disk_label(sel)
            m["disk"].percent = busy
            m["disk"].info = "запись " + fmt_rate(d.get("write_bps", 0.0))
        else:
            m["disk"].title, m["disk"].percent, m["disk"].info = "Диск", None, "—"
        m["disk"].level = self._lvl("disk", m["disk"].percent, th["load"], now)
        m["disk"].details = [
            (disk_label(k), v.get("busy"), fmt_rate(v.get("write_bps", 0.0))) for k, v in sorted(disks.items())
        ]

        net = raw.get("net")
        if net:
            link = net.get("link_bps") or 0
            rx, tx = net.get("rx_Bps", 0.0), net.get("tx_Bps", 0.0)
            pct = (max(rx, tx) * 8 / link * 100.0) if link else None
            m["net"].percent = self.sm["net"].push(None if pct is None else min(100.0, pct))
            m["net"].info = f"↓ {fmt_mbit(rx)} ↑ {fmt_mbit(tx)}"
        else:
            m["net"].percent, m["net"].info = None, "—"
        m["net"].level = self._lvl("net", m["net"].percent, th["load"], now)

        for k in m.values():
            k.history.append(k.percent if k.percent is not None else 0.0)
        return m
