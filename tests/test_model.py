from pulseflow.model import DiskSelector, LevelHold, Processor, Smoother, is_physical_ethernet, level_of, fmt_rate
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
    for n in ("Realtek Gaming 2.5GbE Family Controller", "Realtek PCIe 2.5GbE Family Controller", "Intel[R] Ethernet Connection I219-V"):
        assert is_physical_ethernet(n), n
    for n in ("tun_incy", "Wintun Userspace Tunnel", "VirtualBox Host-Only Ethernet Adapter", "Npcap Loopback Adapter",
              "Hyper-V Virtual Ethernet Adapter", "vEthernet (Default Switch)", "TAP-Windows Adapter V9", "OpenVPN Data Channel Offload",
              "Bluetooth Device (Personal Area Network)", "Intel[R] Wi-Fi 6 AX201 160MHz", "WAN Miniport (IP)"):
        assert not is_physical_ethernet(n), n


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
           "net": {"rx_Bps": 50e6 / 8, "tx_Bps": 100e6 / 8, "link_bps": 1e9}}
    m = p.feed(raw, 0)
    assert round(m["net"].percent) == 10
    assert m["cpu"].info == "—"            # служба не запущена -> прочерк
    assert m["gpu"].info == "45 °C"
    assert m["disk"].title == "Диск 0 C:"
    assert "запись 2 МБ/с" == m["disk"].info
    assert len(m["cpu"].history) == 1


def test_fmt_rate():
    assert fmt_rate(1.2 * 1024 ** 3) == "1,2 ГБ/с"
    assert fmt_rate(5 * MB) == "5 МБ/с"
