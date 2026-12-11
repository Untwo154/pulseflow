"""Видеокарты любого производителя (WDDM 2.x): PDH «GPU Engine» и «GPU Adapter Memory», имена из реестра DirectX.
Права администратора не нужны. Загрузка считается как в диспетчере задач: для каждого движка (eng) суммируется
загрузка по всем процессам, загрузка адаптера это наибольшая загрузка среди его движков."""
from __future__ import annotations

import re
import sys

_ENG = re.compile(r"luid_(0x[0-9a-fA-F]+)_(0x[0-9a-fA-F]+)_phys_(\d+)_eng_(\d+)_engtype_(.+)$")
_MEM = re.compile(r"luid_(0x[0-9a-fA-F]+)_(0x[0-9a-fA-F]+)_phys_(\d+)")
SKIP_ENGINES = ("Security", "LegacyOverlay")
VENDORS = {0x10DE: "nvidia", 0x1002: "amd", 0x1022: "amd", 0x8086: "intel", 0x1414: "software"}


def luid_key(high: str, low: str) -> int:
    return (int(high, 16) << 32) | int(low, 16)


def load_by_luid(engine_values: dict[str, float]) -> dict[int, float]:
    """engine_values: имя экземпляра PDH -> %. Возвращает luid -> загрузка адаптера, %."""
    per_engine: dict[tuple, float] = {}
    for name, v in engine_values.items():
        m = _ENG.search(name)
        if not m or m.group(5).split("_")[0] in SKIP_ENGINES:
            continue
        key = (luid_key(m.group(1), m.group(2)), m.group(3), m.group(4), m.group(5))
        per_engine[key] = per_engine.get(key, 0.0) + max(0.0, v)
    out: dict[int, float] = {}
    for (luid, *_), v in per_engine.items():
        out[luid] = max(out.get(luid, 0.0), min(100.0, v))
    return out


def mem_by_luid(values: dict[str, float]) -> dict[int, float]:
    out: dict[int, float] = {}
    for name, v in values.items():
        m = _MEM.search(name)
        if m:
            k = luid_key(m.group(1), m.group(2))
            out[k] = out.get(k, 0.0) + v
    return out


def read_adapters() -> list[dict]:
    """Адаптеры из реестра HKLM\\SOFTWARE\\Microsoft\\DirectX: luid, имя, производитель, видеопамять. Без программного адаптера."""
    if sys.platform != "win32":
        return []
    import winreg
    res = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\DirectX", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
    except OSError:
        return []
    with root:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, sub) as k:
                    def val(n, default=None):
                        try:
                            return winreg.QueryValueEx(k, n)[0]
                        except OSError:
                            return default
                    luid = val("AdapterLuid")
                    desc = val("Description")
                    if luid is None or not desc:
                        continue
                    vid = int(val("VendorId", 0))
                    res.append({"luid": int(luid), "name": str(desc), "vendor": VENDORS.get(vid, "other"),
                                "vram": float(val("DedicatedVideoMemory", 0) or 0)})
            except OSError:
                continue
    return [a for a in res if a["vendor"] != "software" and a["luid"] != 0]


def short_name(name: str) -> str:
    n = re.sub(r"\((R|TM|r|tm)\)", "", name)
    n = re.sub(r"\b(NVIDIA|GeForce|AMD|Intel|Corporation|Graphics|Series)\b", "", n, flags=re.I)
    n = re.sub(r"\s+", " ", n).strip()
    return n or name


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\((r|tm)\)", "", s.lower()))


def sensor_temp(entries, gpu_name: str):
    """Температура видеокарты не NVIDIA из записей службы (hw, тип датчика, значение, 'Железо/Датчик').
    Типы: GpuAmd=5, GpuIntel=6 (LibreHardwareMonitor), температура=4."""
    want = norm_name(gpu_name)[:28]
    best = None
    for hw, st, val, nm in entries or []:
        if hw not in (5, 6) or st != 4 or "/" not in nm:
            continue
        hwn, sn = nm.split("/", 1)
        a = norm_name(hwn)
        if not a or not (want.startswith(a[:28]) or a.startswith(want[:28])):
            continue
        if sn in ("GPU Core", "GPU Temperature"):
            return float(val)
        if best is None or ("Hot Spot" not in sn and "Memory" not in sn):
            best = float(val)
    return best
