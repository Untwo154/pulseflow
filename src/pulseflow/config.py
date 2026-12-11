"""Настройки в %APPDATA%\\PulseFlow\\config.json."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

METRICS = ("cpu", "gpu", "disk", "net")

DEFAULTS: dict = {
    "version": 1,
    "view": "bars",              # bars | rings
    "orientation": "horizontal", # horizontal | vertical
    "sizes": {                   # размер для каждого вида и расположения отдельно
        "bars.horizontal": [720, 170],
        "bars.vertical": [330, 290],
        "rings.horizontal": [720, 150],
        "rings.vertical": [190, 520],
    },
    "scale": 100,                # 75-200 %
    "font_pt": 10,               # 8-24
    "opacity": 85,               # прозрачность фона, 0-100 % (непрозрачность подложки)
    "metrics": list(METRICS),    # набор и порядок
    "thresholds": {
        "load": [60, 80, 90],
        "cpu_temp": [70, 85, 95],
        "gpu_temp": [70, 80, 87],
    },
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
    "bars.horizontal": (360, 120),
    "bars.vertical": (240, 200),
    "rings.horizontal": (360, 120),
    "rings.vertical": (150, 360),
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
        if k in dst and isinstance(dst[k], dict) and isinstance(v, dict) and k not in ("positions",):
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
    ah = cfg["autohide"]
    ah["delay_s"] = float(min(2.0, max(0.0, float(ah.get("delay_s", 0.4)))))
    ah["show_s"] = float(min(60.0, max(1.0, float(ah.get("show_s", 10)))))
    ah["fade_s"] = float(min(1.0, max(0.0, float(ah.get("fade_s", 0.3)))))
    return cfg


def load() -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    p = config_path()
    try:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _merge(cfg, data)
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
