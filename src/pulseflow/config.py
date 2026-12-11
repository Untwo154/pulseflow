"""Настройки в %APPDATA%\\PulseFlow\\config.json."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

METRICS = ("cpu", "gpu", "ram", "disk", "net")

DEFAULTS: dict = {
    "version": 2,
    "view": "bars",              # bars | rings
    "orientation": "horizontal", # horizontal | vertical
    "sizes": {                   # размер для каждого вида и расположения отдельно
        "bars.horizontal": [880, 170],
        "bars.vertical": [340, 380],
        "rings.horizontal": [900, 190],
        "rings.vertical": [200, 700],
    },
    "scale": 100,                # 75-200 %
    "font_pt": 10,               # 8-24
    "opacity": 85,               # прозрачность фона, 0-100 % (непрозрачность подложки)
    "metrics": list(METRICS),    # набор и порядок
    "thresholds": {
        "load": [60, 80, 90],
        "cpu_temp": [70, 85, 95],
        "gpu_temp": [70, 80, 87],
        "ram": [70, 85, 95],
    },
    "net": {"include_tunnels": False, "adapters": {}},   # adapters: имя -> {"enabled": None|bool, "label": "", "color": ""}
    "gpu": {"select": "auto"},   # auto или имя видеокарты
    "update": {"auto_check": True, "skipped": "", "last_check": 0, "remind_after": 0},
    "layer": "desktop",          # desktop | top
    "click_through": False,
    "locked": False,
    "snap_px": 16,
    "monitor": "",               # имя экрана; пусто = основной
    "positions": {},             # имя экрана -> [доля x, доля y] рабочей области
    "autohide": {"enabled": False, "delay_s": 0.4, "show_s": 10, "fade_s": 0.3},
    "visible": True,
    "autostart": False,
}

MIN_SIZES = {
    "bars.horizontal": (420, 120),
    "bars.vertical": (240, 240),
    "rings.horizontal": (420, 140),
    "rings.vertical": (150, 420),
}


def config_dir() -> Path:
    override = os.environ.get("PULSEFLOW_CONFIG_DIR")
    if override:
        return Path(override)
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "PulseFlow"


def config_path() -> Path:
    return config_dir() / "config.json"


def _merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if k in dst and isinstance(dst[k], dict) and isinstance(v, dict) and k not in ("positions",) and not (k == "adapters"):
            _merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def clamp_config(cfg: dict) -> dict:
    cfg["view"] = cfg.get("view") if cfg.get("view") in ("bars", "rings") else "bars"
    cfg["orientation"] = cfg.get("orientation") if cfg.get("orientation") in ("horizontal", "vertical") else "horizontal"
    cfg["layer"] = cfg.get("layer") if cfg.get("layer") in ("desktop", "top") else "desktop"
    cfg["scale"] = int(min(200, max(75, int(cfg.get("scale", 100)))))
    cfg["font_pt"] = int(min(24, max(8, int(cfg.get("font_pt", 10)))))
    cfg["opacity"] = int(min(100, max(0, int(cfg.get("opacity", 85)))))
    ms = [m for m in cfg.get("metrics", []) if m in METRICS]
    cfg["metrics"] = list(dict.fromkeys(ms)) or list(METRICS)
    for key, (mw, mh) in MIN_SIZES.items():
        w, h = cfg["sizes"].get(key, DEFAULTS["sizes"][key])
        cfg["sizes"][key] = [max(mw, int(w)), max(mh, int(h))]
    if not isinstance(cfg.get("gpu"), dict) or not isinstance(cfg["gpu"].get("select"), str):
        cfg["gpu"] = {"select": "auto"}
    up = cfg.get("update") if isinstance(cfg.get("update"), dict) else {}
    cfg["update"] = {"auto_check": bool(up.get("auto_check", True)), "skipped": str(up.get("skipped", "") or ""),
                     "last_check": float(up.get("last_check", 0) or 0), "remind_after": float(up.get("remind_after", 0) or 0)}
    ah = cfg["autohide"]
    ah["delay_s"] = float(min(2.0, max(0.0, float(ah.get("delay_s", 0.4)))))
    ah["show_s"] = float(min(60.0, max(1.0, float(ah.get("show_s", 10)))))
    ah["fade_s"] = float(min(1.0, max(0.0, float(ah.get("fade_s", 0.3)))))
    return cfg


OLD_SIZES = {"bars.horizontal": [720, 170], "bars.vertical": [330, 290],
             "rings.horizontal": [720, 150], "rings.vertical": [190, 520]}


def migrate(data: dict) -> dict:
    """Настройки версии 1 (0.1.0): добавить память после видеокарты и увеличить размеры, если они были по умолчанию."""
    if int(data.get("version", 1)) < 2:
        ms = list(data.get("metrics", METRICS))
        if "ram" not in ms:
            ms.insert(ms.index("gpu") + 1 if "gpu" in ms else len(ms), "ram")
        data["metrics"] = ms
        sizes = data.get("sizes", {})
        for k, old in OLD_SIZES.items():
            if sizes.get(k) == old:
                sizes[k] = list(DEFAULTS["sizes"][k])
        data["sizes"] = sizes
        data["version"] = 2
    return data


def load() -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    p = config_path()
    try:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _merge(cfg, migrate(data))
    except (OSError, ValueError):
        # повреждённый файл: работаем с умолчаниями, файл перезапишется при сохранении
        pass
    return clamp_config(cfg)


def save(cfg: dict) -> Path:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return p
