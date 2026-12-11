import json
import math

from pulseflow import config
from pulseflow.sources import shm


def test_config_roundtrip_and_clamp():
    c = config.load()
    assert c["view"] == "bars" and c["layer"] == "desktop"
    c["scale"] = 500
    c["metrics"] = ["net", "cpu", "bogus", "cpu"]
    config.save(config.clamp_config(c))
    d = config.load()
    assert d["scale"] == 200
    assert d["metrics"] == ["net", "cpu"]


def test_config_corrupt_file_uses_defaults():
    p = config.config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{not json", encoding="utf-8")
    assert config.load()["view"] == "bars"


def test_shm_roundtrip():
    b = shm.build(cpu_temp=55.5, core=60.0, flags=shm.FLAG_CPU_TEMP | shm.FLAG_ELEVATED,
                  entries=[(2, 2, 55.5, "Intel Core i9/CPU Package")])
    d = shm.parse(b)
    assert d["cpu_temp"] == 55.5 and d["cpu_core_max"] == 60.0
    assert d["gpu_hotspot"] is None
    assert d["entries"][0][3] == "Intel Core i9/CPU Package"
    assert not d["stale"]


def test_shm_stale_and_bad_magic():
    old = shm.filetime_now() - 6 * 10_000_000
    assert shm.parse(shm.build(cpu_temp=40, ft=old))["stale"]
    assert shm.parse(b"\0" * 64) is None
