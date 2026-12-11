"""Сбор сырых показаний раз в 1 с: PDH (ЦП, диски, сеть), NVML (видеокарта), общая память службы (температура ЦП)."""
from __future__ import annotations

import math
import random
import sys
import time

from pulseflow.model import is_physical_ethernet


class Collector:
    def __init__(self):
        from pulseflow.sources.nvml import Nvml
        from pulseflow.sources.pdh import PdhQuery
        from pulseflow.sources.shm import SensorsReader

        self.q = PdhQuery()
        if not self.q.add("cpu", r"\Processor Information(_Total)\% Processor Utility"):
            self.q.add("cpu", r"\Processor(_Total)\% Processor Time")
        self.q.add("disk_idle", r"\PhysicalDisk(*)\% Idle Time")
        self.q.add("disk_write", r"\PhysicalDisk(*)\Disk Write Bytes/sec")
        self.q.add("net_rx", r"\Network Interface(*)\Bytes Received/sec")
        self.q.add("net_tx", r"\Network Interface(*)\Bytes Sent/sec")
        self.q.add("net_bw", r"\Network Interface(*)\Current Bandwidth")
        self.q.collect()
        self.nvml = Nvml()
        self.sensors = SensorsReader()
        self.last_sensors: dict | None = None

    def sample(self) -> dict:
        self.q.collect()
        cpu = self.q.value("cpu", 0x200 | 0x8000)
        if cpu is not None:
            cpu = max(0.0, min(100.0, cpu))
        idle = self.q.array("disk_idle")
        wr = self.q.array("disk_write")
        disks = {}
        for name, w in wr.items():
            if name == "_Total":
                continue
            busy = None if name not in idle else max(0.0, min(100.0, 100.0 - idle[name]))
            disks[name] = {"write_bps": w, "busy": busy}
        rx, tx, bw = self.q.array("net_rx"), self.q.array("net_tx"), self.q.array("net_bw")
        phys = [n for n in bw if is_physical_ethernet(n) and bw.get(n, 0) > 0]
        net = None
        if phys:
            net = {"rx_Bps": sum(rx.get(n, 0.0) for n in phys), "tx_Bps": sum(tx.get(n, 0.0) for n in phys),
                   "link_bps": max(bw[n] for n in phys), "adapters": phys}
        gl, gt = self.nvml.read()
        s = self.sensors.read()
        self.last_sensors = s
        return {"cpu_load": cpu, "cpu_temp": (s or {}).get("cpu_temp"), "gpu_load": gl, "gpu_temp": gt,
                "disks": disks, "net": net, "service": self.sensors.status, "all_net": sorted(bw)}

    def close(self):
        self.q.close()
        self.nvml.close()
        self.sensors.close()


class DemoCollector:
    """Синтетические показания для offscreen-превью, тестов и --demo (без Windows)."""

    def __init__(self, seed: int = 7, service: bool = True):
        self.r = random.Random(seed)
        self.t = 0
        self.service = service

    def sample(self) -> dict:
        self.t += 1
        t, r = self.t, self.r
        wave = lambda base, amp, per: max(0.0, min(100.0, base + amp * math.sin(t / per) + r.uniform(-3, 3)))
        return {
            "cpu_load": wave(23, 8, 5), "cpu_temp": (48 + r.uniform(-1, 1)) if self.service else None,
            "gpu_load": wave(25, 6, 7), "gpu_temp": 43 + r.uniform(-1, 1),
            "disks": {"0 C:": {"write_bps": 3e6, "busy": wave(5, 3, 3)},
                      "1 D:": {"write_bps": 1.2 * 1024 ** 3, "busy": wave(67, 10, 4)}},
            "net": {"rx_Bps": 142e6 / 8, "tx_Bps": 36e6 / 8, "link_bps": 142e6 / 0.18},
            "service": "служба датчиков работает" if self.service else "служба датчиков не запущена",
        }

    def close(self):
        pass


def make_collector(demo: bool = False):
    if demo or sys.platform != "win32":
        return DemoCollector()
    return Collector()
