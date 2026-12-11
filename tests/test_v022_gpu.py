import copy

from pulseflow import config
from pulseflow.model import GpuSelector, Processor, gpu_title
from pulseflow.sources import gpu


def inst(pid, luid_low, eng, typ, high="0x00000000", phys=0):
    return f"pid_{pid}_luid_{high}_{luid_low}_phys_{phys}_eng_{eng}_engtype_{typ}"


def test_engine_load_like_task_manager():
    vals = {
        inst(100, "0x000133F4", 0, "3D"): 20.0,
        inst(200, "0x000133F4", 0, "3D"): 15.5,        # другой процесс на том же движке: складываются
        inst(100, "0x000133F4", 1, "VideoDecode"): 8.0,
        inst(100, "0x000133F4", 2, "Security"): 90.0,    # служебный движок не учитывается
        inst(300, "0x000144AD", 0, "3D"): 4.0,
        inst(300, "0x0001445B", 0, "3D"): 1.0,
    }
    r = gpu.load_by_luid(vals)
    assert abs(r[0x133F4] - 35.5) < 1e-9          # max по движкам, а не сумма движков
    assert r[0x144AD] == 4.0
    over = {inst(1, "0x00000001", 0, "3D"): 70.0, inst(2, "0x00000001", 0, "3D"): 60.0}
    assert gpu.load_by_luid(over)[1] == 100.0     # потолок 100 %


def test_memory_by_luid():
    vals = {"luid_0x00000000_0x000133F4_phys_0": 3.0e9, "luid_0x00000000_0x000144AD_phys_0": 1.0e8}
    m = gpu.mem_by_luid(vals)
    assert m[0x133F4] == 3.0e9 and m[0x144AD] == 1.0e8


def test_luid_high_part():
    assert gpu.luid_key("0x00000001", "0x00000002") == (1 << 32) | 2


def test_short_names():
    assert gpu.short_name("NVIDIA GeForce RTX 4060 Ti") == "RTX 4060 Ti"
    assert gpu.short_name("Intel(R) UHD Graphics 770") == "UHD 770"
    assert gpu.short_name("AMD Radeon RX 7800 XT") == "Radeon RX 7800 XT"
    assert gpu_title("AMD Radeon(TM) Graphics") == "GPU Radeon"


def test_amd_temperature_from_service_entries():
    entries = [(5, 4, 61.0, "AMD Radeon RX 7800 XT/GPU Core"), (5, 4, 74.0, "AMD Radeon RX 7800 XT/GPU Hot Spot"),
               (2, 4, 50.0, "AMD Ryzen 7 7800X3D/Core (Tctl/Tdie)")]
    assert gpu.sensor_temp(entries, "AMD Radeon RX 7800 XT") == 61.0
    assert gpu.sensor_temp(entries, "AMD Radeon(TM) Graphics") is None
    assert gpu.sensor_temp(entries, "NVIDIA GeForce RTX 4060 Ti") is None
    assert gpu.sensor_temp([], "x") is None


def g(name, load, temp=None, used=0.0, total=0.0, vendor="amd"):
    return {"luid": hash(name) & 0xFFFF, "name": name, "vendor": vendor, "load": load, "temp": temp,
            "mem_used": used, "mem_total": total, "integrated": total == 0}


def test_selector_hysteresis():
    s = GpuSelector()
    t = 0.0
    assert s.update({"A": 30.0, "B": 2.0}, t) == "A"
    # B стала выше на 20 %, но меньше 3 с: выбор не меняется
    for dt in (1, 2):
        assert s.update({"A": 30.0, "B": 60.0}, t + dt) == "A"
    assert s.update({"A": 30.0, "B": 60.0}, t + 4.2) == "B"
    # обе ниже порога 5 %: остаётся прежний
    assert s.update({"A": 4.0, "B": 0.5}, t + 10) == "B"
    assert s.update({"A": 4.0, "B": 0.5}, t + 20) == "B"
    # кратковременный всплеск не переключает
    assert s.update({"A": 80.0, "B": 60.0}, t + 30) == "B"
    assert s.update({"A": 10.0, "B": 60.0}, t + 31) == "B"


def test_selector_manual_and_vanished():
    s = GpuSelector()
    assert s.update({"A": 1.0, "B": 90.0}, 0.0, manual="A") == "A"
    assert s.update({"A": 1.0, "B": 90.0}, 5.0, manual="Z") in ("A", "B")   # выбранной нет: автоматический режим
    assert s.update({}, 6.0) is None


def feed(raw, cfg=None, now=0.0, proc=None):
    cfg = cfg or config.load()
    p = proc or Processor(cfg)
    return p, p.feed(raw, now=now)


def test_processor_amd_discrete_and_integrated():
    amd = g("AMD Radeon RX 7800 XT", 42.0, 61.0, 6.2 * 1024 ** 3, 16 * 1024 ** 3)
    igpu = g("AMD Radeon(TM) Graphics", 3.0, None, 0.4 * 1024 ** 3, 0.0)
    p, m = feed({"gpus": [igpu, amd]})
    assert m["gpu"].title == "GPU Radeon RX 7800 XT"
    assert round(m["gpu"].percent) == 42 and m["gpu"].info == "61 °C"
    assert m["gpu"].extra == "память 6,2 / 16,0 ГБ"
    assert len(m["gpu"].details) == 2


def test_processor_integrated_only():
    igpu = g("Intel(R) UHD Graphics 770", 12.0, None, 0.5 * 1024 ** 3, 0.0, vendor="intel")
    _, m = feed({"gpus": [igpu]})
    assert m["gpu"].title == "GPU UHD 770" and m["gpu"].info == "—" and m["gpu"].extra.startswith("общая память")


def test_processor_manual_select_and_none():
    a, b = g("AMD Radeon RX 7800 XT", 70.0, 60.0, 1, 2 ** 34), g("Intel(R) UHD Graphics 770", 5.0, None, 1, 0.0, vendor="intel")
    cfg = config.load(); cfg["gpu"]["select"] = "Intel(R) UHD Graphics 770"
    _, m = feed({"gpus": [a, b]}, cfg)
    assert m["gpu"].title == "GPU UHD 770"
    _, m = feed({"gpus": []})
    assert m["gpu"].title == "Видеокарта" and m["gpu"].percent is None


def test_processor_old_raw_format_still_works():
    _, m = feed({"gpu_load": 33.0, "gpu_temp": 50.0})
    assert round(m["gpu"].percent) == 33 and m["gpu"].info == "50 °C" and m["gpu"].title == "Видеокарта"


def test_config_gpu_update_defaults_and_migration():
    c = config.clamp_config({**copy.deepcopy(config.DEFAULTS), "gpu": 5, "update": "x"})
    assert c["gpu"] == {"select": "auto"} and c["update"]["auto_check"] is True
