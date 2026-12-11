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

PALETTE = ["#4cc4e0", "#f2a24a", "#b07cf0", "#6ee08a", "#f06a9a", "#e8e05a"]

_TUNNEL = re.compile(r"tun_incy|wintun|openvpn|tap-windows|\bdco\b|wireguard|nordlynx|zerotier|tailscale|radmin|hamachi|vpn|tunnel", re.I)
_VIRTUAL = re.compile(r"virtualbox|vbox|npcap|loopback|hyper-v|vethernet|bluetooth|isatap|teredo|6to4|wan miniport|kernel debug|"
                      r"pseudo|vmware|microsoft kernel|ip-https|ras async|wi-?fi direct|virtual|miniport", re.I)


def adapter_kind(name: str) -> str:
    """physical (Ethernet и Wi-Fi), tunnel (VPN), virtual (виртуальные, петля, Bluetooth)."""
    if _TUNNEL.search(name or ""):
        return "tunnel"
    if _VIRTUAL.search(name or ""):
        return "virtual"
    return "physical"


def is_physical_ethernet(name: str) -> bool:
    return adapter_kind(name) == "physical"


def short_name(name: str) -> str:
    n = name.lower()
    if re.search(r"wi-?fi|wireless|беспровод|802\.11|wlan", n):
        return "Wi-Fi"
    if re.search(r"ethernet|gbe|realtek|\blan\b|gigabit|controller", n):
        return "Ethernet"
    if adapter_kind(name) == "tunnel":
        return "VPN"
    return name[:12]


def fmt_speed(bps_bytes: float) -> str:
    bits = bps_bytes * 8
    if bits >= 1e6:
        v = bits / 1e6
        return (f"{v:.0f}" if v >= 10 else f"{v:.1f}".replace(".", ",")) + " Мбит/с"
    return f"{bps_bytes / 1024:.0f} КБ/с"


def fmt_gb(b: float) -> str:
    return f"{b / 1024 ** 3:.1f}".replace(".", ",")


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


class GpuSelector:
    """Показывается видеокарта с наибольшей загрузкой; другая выбирается, если она загружена на 20 % сильнее 3 с подряд.
    Если все адаптеры загружены меньше 5 %, выбор не меняется. Ручной выбор имеет приоритет."""

    def __init__(self, ratio: float = 1.2, hold_s: float = 3.0, floor: float = 5.0):
        self.ratio, self.hold_s, self.floor = ratio, hold_s, floor
        self.current: str | None = None
        self._cand: str | None = None
        self._since = 0.0

    def update(self, loads: dict[str, float], now: float, manual: str | None = None) -> str | None:
        if not loads:
            self.current = None
            return None
        if manual and manual in loads:
            self.current, self._cand = manual, None
            return manual
        if self.current not in loads:
            # первый выбор: наибольшая загрузка; при равенстве дискретная идёт первой (порядок словаря)
            self.current = max(loads, key=lambda k: loads[k])
            self._cand = None
            return self.current
        best = max(loads, key=lambda k: loads[k])
        cur = loads[self.current]
        if len(loads) == 1 or max(loads.values()) < self.floor or best == self.current or loads[best] < max(cur, 1.0) * self.ratio:
            self._cand = None
            return self.current
        if best != self._cand:
            self._cand, self._since = best, now
        if now - self._since >= self.hold_s - 1e-9:
            self.current, self._cand = best, None
        return self.current


def gpu_title(name: str) -> str:
    from pulseflow.sources.gpu import short_name as gshort
    t = gshort(name)
    return "GPU " + (t if len(t) <= 22 else t[:21] + "…")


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
    big: str | None = None        # крупный текст вместо процента (сеть: скорость)
    extra: str = ""               # вторая строка (память: своп)
    legend: list = field(default_factory=list)    # [(подпись, цвет)] для сети
    series: deque = field(default_factory=lambda: deque(maxlen=HISTORY))   # сеть: {адаптер: байт/с}
    colors: dict = field(default_factory=dict)    # сеть: адаптер -> цвет
    shares: list = field(default_factory=list)    # сеть, кольцо: [(цвет, доля 0..1)]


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
        self.gpu_sel = GpuSelector()
        self.sm = {k: Smoother(2) for k in ("cpu", "gpu", "disk", "net", "cpu_t", "gpu_t", "ram")}
        self.hold = {k: LevelHold(2.0) for k in ("cpu", "gpu", "disk", "net", "cpu_t", "gpu_t", "ram")}
        self.net_seen: list[str] = []
        self.metrics = {
            "cpu": Metric("cpu", "ЦП"),
            "gpu": Metric("gpu", "Видеокарта"),
            "ram": Metric("ram", "Память"),
            "disk": Metric("disk", "Диск"),
            "net": Metric("net", "Сеть"),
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

        self._feed_gpu(raw, th, now)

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

        mem = raw.get("mem")
        if mem:
            m["ram"].percent = self.sm["ram"].push(mem["load"])
            m["ram"].info = f"{fmt_gb(mem['used'])} / {fmt_gb(mem['total'])} ГБ"
            if mem.get("swap_total", 0) > 0:
                m["ram"].extra = f"своп {fmt_gb(mem['swap_used'])} / {fmt_gb(mem['swap_total'])} ГБ"
            else:
                m["ram"].extra = "своп отключён"
        else:
            m["ram"].percent, m["ram"].info, m["ram"].extra = None, "—", ""
        m["ram"].level = self._lvl("ram", m["ram"].percent, th.get("ram", [70, 85, 95]), now)

        self._feed_net(raw.get("net"), th, now)

        for k in m.values():
            k.history.append(k.percent if k.percent is not None else 0.0)
        return m

    # --- видеокарты: адаптер с наибольшей загрузкой или выбранный вручную ---
    def _feed_gpu(self, raw, th, now):
        m = self.metrics["gpu"]
        gpus = raw.get("gpus")
        if gpus is None:     # старый формат отсчёта: одна видеокарта
            gpus = [{"name": "", "load": raw.get("gpu_load"), "temp": raw.get("gpu_temp"), "mem_used": 0.0, "mem_total": 0.0, "integrated": False}] \
                if raw.get("gpu_load") is not None or raw.get("gpu_temp") is not None else []
        by_name: dict[str, dict] = {}
        for g in gpus:
            by_name.setdefault(g["name"], g)
        manual = (self.cfg.get("gpu") or {}).get("select") or "auto"
        loads = {n: (g.get("load") or 0.0) for n, g in by_name.items()}
        sel = self.gpu_sel.update(loads, now, None if manual == "auto" else manual)
        if sel is None:
            m.title, m.extra, m.details = "Видеокарта", "", []
            gpu = self.sm["gpu"].push(None)
            gpu_t = self.sm["gpu_t"].push(None)
        else:
            g = by_name[sel]
            if sel != getattr(self, "_gpu_shown", sel):
                self.sm["gpu"].buf.clear(); self.sm["gpu_t"].buf.clear()   # другой адаптер: сглаживание с нуля
            self._gpu_shown = sel
            gpu = self.sm["gpu"].push(g.get("load"))
            gpu_t = self.sm["gpu_t"].push(g.get("temp"))
            m.title = gpu_title(sel) if sel else "Видеокарта"
            tot, used = g.get("mem_total", 0.0), g.get("mem_used", 0.0)
            if tot > 0:
                m.extra = f"память {fmt_gb(used)} / {fmt_gb(tot)} ГБ"
            elif used > 16 * 1024 * 1024:
                m.extra = f"общая память {fmt_gb(used)} ГБ"
            else:
                m.extra = ""
            m.details = [(n, x.get("load"), x.get("temp")) for n, x in by_name.items()]
        m.percent = gpu
        m.level = self._lvl("gpu", gpu, th["load"], now)
        m.info = "—" if gpu_t is None else f"{gpu_t:.0f} °C"
        m.info_level = self._lvl("gpu_t", gpu_t, th["gpu_temp"], now)

    # --- сеть: все адаптеры с трафиком, стековый график ---
    def net_selection(self, adapters: list[dict]) -> list[dict]:
        ncfg = self.cfg.get("net", {})
        over = ncfg.get("adapters", {})
        res = []
        for a in adapters:
            en = (over.get(a["name"]) or {}).get("enabled")
            if en is None:
                kind = adapter_kind(a["name"])
                en = kind == "physical" or (kind == "tunnel" and ncfg.get("include_tunnels", False))
            alive = a.get("link", 0) > 0 or a.get("rx", 0) + a.get("tx", 0) > 0
            if en and alive:
                res.append(a)
        return res

    def net_label(self, name: str) -> str:
        lab = (self.cfg.get("net", {}).get("adapters", {}).get(name) or {}).get("label")
        return lab or short_name(name)

    def net_color(self, name: str) -> str:
        c = (self.cfg.get("net", {}).get("adapters", {}).get(name) or {}).get("color")
        if c:
            return c
        if name not in self.net_seen:
            self.net_seen.append(name)
        return PALETTE[self.net_seen.index(name) % len(PALETTE)]

    def _feed_net(self, net, th, now):
        mt = self.metrics["net"]
        sel = self.net_selection(net["adapters"]) if net else []
        if not net or not sel:
            mt.percent, mt.info, mt.big, mt.legend, mt.shares = None, "—", "—", [], []
            mt.series.append({})
            mt.level = self._lvl("net", None, th["load"], now)
            return
        rx = sum(a["rx"] for a in sel); tx = sum(a["tx"] for a in sel)
        link = sum(a["link"] for a in sel if a["link"] > 0) or max((a["link"] for a in sel), default=0)
        pct = (max(rx, tx) * 8 / link * 100.0) if link else None
        mt.percent = self.sm["net"].push(None if pct is None else min(100.0, pct))
        total = rx + tx
        mt.big = fmt_speed(total)
        mt.info = "—" if mt.percent is None else (f"{mt.percent:.1f}".replace(".", ",") if mt.percent < 10 else f"{mt.percent:.0f}") + " %"
        labels, used = {}, {}
        for a in sel:
            lab = self.net_label(a["name"])
            used[lab] = used.get(lab, 0) + 1
            labels[a["name"]] = lab if used[lab] == 1 else f"{lab} {used[lab]}"
        mt.colors = {labels[a["name"]]: self.net_color(a["name"]) for a in sel}
        mt.series.append({labels[a["name"]]: a["rx"] + a["tx"] for a in sel})
        mt.legend = [(lab, mt.colors[lab]) for lab in mt.colors]
        mt.shares = [(mt.colors[labels[a["name"]]], (a["rx"] + a["tx"]) / total) for a in sel] if total > 0 else []
        mt.level = self._lvl("net", mt.percent, th["load"], now)
