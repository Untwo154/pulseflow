from pulseflow.model import DiskSelector, LevelHold, Processor, Smoother, adapter_kind, level_of, fmt_rate
from pulseflow import config

MB = 1024 * 1024


def test_disk_single_always_shown():
    s = DiskSelector()
    assert s.update({"0 C:": 0.0}, 0) == "0 C:"
    assert s.update({"0 C:": 500 * MB}, 1) == "0 C:"


def test_disk_hysteresis_needs_3s_and_20pct():
    s = DiskSelector()
    assert s.update({"0 C:": 10 * MB, "1 D:": 5 * MB}, 0) == "0 C:"
    # D быстрее на 50 %, но только 2 с: не переключаемся
    assert s.update({"0 C:": 10 * MB, "1 D:": 15 * MB}, 1) == "0 C:"
    assert s.update({"0 C:": 10 * MB, "1 D:": 15 * MB}, 2) == "0 C:"
    assert s.update({"0 C:": 10 * MB, "1 D:": 15 * MB}, 4) == "1 D:"


def test_disk_less_than_20pct_no_switch():
    s = DiskSelector()
    s.update({"0 C:": 10 * MB, "1 D:": 1 * MB}, 0)
    for t in range(1, 10):
        assert s.update({"0 C:": 10 * MB, "1 D:": 11.5 * MB}, t) == "0 C:"


def test_disk_floor_1mbs():
    s = DiskSelector()
    s.update({"0 C:": 0.5 * MB, "1 D:": 0.1 * MB}, 0)
    for t in range(1, 10):
        assert s.update({"0 C:": 0.1 * MB, "1 D:": 0.9 * MB}, t) == "0 C:"


def test_disk_interrupted_candidate_resets():
    s = DiskSelector()
    s.update({"0 C:": 10 * MB, "1 D:": 1 * MB}, 0)
    s.update({"0 C:": 10 * MB, "1 D:": 20 * MB}, 1)
    s.update({"0 C:": 10 * MB, "1 D:": 9 * MB}, 2)
    s.update({"0 C:": 10 * MB, "1 D:": 20 * MB}, 3)
    assert s.update({"0 C:": 10 * MB, "1 D:": 20 * MB}, 5) == "0 C:"
    assert s.update({"0 C:": 10 * MB, "1 D:": 20 * MB}, 6) == "1 D:"


def test_net_filter():
    for n in ("Realtek Gaming 2.5GbE Family Controller", "Realtek PCIe 2.5GbE Family Controller", "Intel[R] Ethernet Connection I219-V",
              "TP-Link Wireless USB Adapter", "Intel[R] Wi-Fi 6 AX201 160MHz"):
        assert adapter_kind(n) == "physical", n
    for n in ("tun_incy", "Wintun Userspace Tunnel", "OpenVPN Data Channel Offload", "TAP-Windows Adapter V9"):
        assert adapter_kind(n) == "tunnel", n
    for n in ("VirtualBox Host-Only Ethernet Adapter", "Npcap Loopback Adapter", "Hyper-V Virtual Ethernet Adapter",
              "vEthernet (Default Switch)", "Bluetooth Device [Personal Area Network]", "WAN Miniport (IP)"):
        assert adapter_kind(n) == "virtual", n


def _adapters(**kw):
    return [{"name": "Realtek Gaming 2.5GbE Family Controller", "rx": kw.get("rx", 0.0), "tx": kw.get("tx", 0.0), "link": 1e9},
            {"name": "TP-Link Wireless USB Adapter", "rx": kw.get("wrx", 0.0), "tx": 0.0, "link": kw.get("wlink", 0.0)},
            {"name": "tun_incy", "rx": kw.get("trx", 0.0), "tx": 0.0, "link": 100e9},
            {"name": "Npcap Loopback Adapter", "rx": 0.0, "tx": 0.0, "link": 1.2e9}]


def test_net_small_traffic_is_visible_not_zero():
    # причина «0» в 0.1.0: 205 КБ/с по гигабитному каналу = 0,16 %, округлялось до «0 %» и график был плоским
    p = Processor(config.load())
    m = p.feed({"net": {"adapters": _adapters(rx=205 * 1024, tx=28 * 1024)}}, 0)["net"]
    assert m.big == "1,9 Мбит/с" and m.info == "0,2 %"
    assert m.series[-1] and sum(m.series[-1].values()) > 0


def test_net_sum_over_adapters_excludes_tunnel_by_default():
    cfg = config.load()
    p = Processor(cfg)
    m = p.feed({"net": {"adapters": _adapters(rx=1e6, tx=0, wrx=2e6, wlink=300e6, trx=9e6)}}, 0)["net"]
    assert set(m.colors) == {"Ethernet", "Wi-Fi"}
    assert m.big == "24 Мбит/с"                       # (1+2) МБ/с * 8
    assert abs(sum(s for _, s in m.shares) - 1.0) < 1e-9
    cfg["net"]["include_tunnels"] = True
    m = p.feed({"net": {"adapters": _adapters(rx=1e6, tx=0, wrx=2e6, wlink=300e6, trx=9e6)}}, 1)["net"]
    assert set(m.colors) == {"Ethernet", "Wi-Fi", "VPN"}


def test_net_labels_colors_and_override():
    cfg = config.load()
    cfg["net"]["adapters"]["Realtek Gaming 2.5GbE Family Controller"] = {"label": "Кабель", "color": "#112233"}
    cfg["net"]["adapters"]["TP-Link Wireless USB Adapter"] = {"enabled": False}
    p = Processor(cfg)
    m = p.feed({"net": {"adapters": _adapters(rx=1e6, wrx=2e6, wlink=300e6)}}, 0)["net"]
    assert m.colors == {"Кабель": "#112233"}


def test_memory_tile():
    p = Processor(config.load())
    GB = 1024 ** 3
    m = p.feed({"mem": {"load": 38.0, "used": 12.1 * GB, "total": 31.9 * GB, "swap_used": 1.4 * GB, "swap_total": 4.0 * GB}}, 0)["ram"]
    assert round(m.percent) == 38 and m.info == "12,1 / 31,9 ГБ" and m.extra == "своп 1,4 / 4,0 ГБ"
    m = p.feed({"mem": {"load": 10.0, "used": GB, "total": 8 * GB, "swap_used": 0, "swap_total": 0}}, 1)["ram"]
    assert m.extra == "своп отключён"


def test_config_migration_v1_adds_ram():
    d = config.migrate({"version": 1, "metrics": ["cpu", "gpu", "disk", "net"], "sizes": {"bars.horizontal": [720, 170]}})
    assert d["metrics"] == ["cpu", "gpu", "ram", "disk", "net"] and d["sizes"]["bars.horizontal"] == [880, 170] and d["version"] == 2


def test_levels_and_hold():
    assert level_of(None, [60, 80, 90]) == 0
    assert level_of(59, [60, 80, 90]) == 0
    assert level_of(61, [60, 80, 90]) == 1
    assert level_of(95, [60, 80, 90]) == 3
    h = LevelHold(2.0)
    assert h.update(1, 0) == 0
    assert h.update(1, 1) == 0
    assert h.update(1, 2) == 1
    assert h.update(0, 2.5) == 1


def test_smoother():
    s = Smoother(2)
    assert s.push(10) == 10
    assert s.push(20) == 15
    assert s.push(None) is None


def test_processor_net_percent_by_max_direction_and_dash():
    cfg = config.load()
    p = Processor(cfg)
    raw = {"cpu_load": 50, "cpu_temp": None, "gpu_load": 10, "gpu_temp": 45,
           "disks": {"0 C:": {"write_bps": 2 * MB, "busy": 30}},
           "net": {"adapters": [{"name": "Realtek Gaming 2.5GbE Family Controller", "rx": 50e6 / 8, "tx": 100e6 / 8, "link": 1e9}]}}
    m = p.feed(raw, 0)
    assert round(m["net"].percent) == 10 and m["net"].info == "10 %"
    assert m["cpu"].info == "—"            # служба не запущена -> прочерк
    assert m["gpu"].info == "45 °C"
    assert m["disk"].title == "Диск 0 C:"
    assert "запись 2 МБ/с" == m["disk"].info
    assert len(m["cpu"].history) == 1


def test_fmt_rate():
    assert fmt_rate(1.2 * 1024 ** 3) == "1,2 ГБ/с"
    assert fmt_rate(5 * MB) == "5 МБ/с"
