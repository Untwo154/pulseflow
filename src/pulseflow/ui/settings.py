"""Окно настроек с живым предпросмотром: любое изменение сразу видно на виджете.
Применить сохраняет, Отмена возвращает вид до открытия, По умолчанию возвращает исходный вид."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QHeaderView, QLineEdit, QTableWidget, QTableWidgetItem, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSlider, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from pulseflow import config as cfgmod

TITLES = {"cpu": "ЦП (загрузка и температура)", "gpu": "Видеокарта (загрузка и температура)",
          "ram": "Оперативная память и своп",
          "disk": "Диск с наибольшей записью", "net": "Ethernet"}


class SliderRow(QWidget):
    def __init__(self, lo, hi, value, suffix, cb):
        super().__init__()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setValue(value)
        self.label = QLabel()
        self.label.setMinimumWidth(52)
        self.suffix = suffix
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.label)
        self.slider.valueChanged.connect(self._ch)
        self.cb = cb
        self._upd(value)

    def _upd(self, v):
        self.label.setText(f"{v}{self.suffix}")

    def _ch(self, v):
        self._upd(v)
        self.cb(v)

    def set(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(v)
        self.slider.blockSignals(False)
        self._upd(v)


class SettingsDialog(QDialog):
    def __init__(self, app):
        super().__init__(None)
        self.app = app
        self.cfg = app.cfg
        self.snapshot = copy.deepcopy(app.cfg)
        self._building = True
        self.setWindowTitle("PulseFlow: настройки")
        self.setMinimumWidth(460)
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.btn_manual = QPushButton("Руководство по эксплуатации")
        self.btn_manual.clicked.connect(lambda: app.open_manual())
        top.addWidget(self.btn_manual)
        top.addStretch(1)
        self.status = QLabel()
        top.addWidget(self.status)
        root.addLayout(top)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._tab_view()
        self._tab_metrics()
        self._tab_thresholds()
        self._tab_network()
        self._tab_behaviour()
        self._tab_updates()
        bt = QHBoxLayout()
        self.btn_defaults = QPushButton("По умолчанию")
        self.btn_apply = QPushButton("Применить")
        self.btn_cancel = QPushButton("Отмена")
        bt.addWidget(self.btn_defaults)
        bt.addStretch(1)
        bt.addWidget(self.btn_apply)
        bt.addWidget(self.btn_cancel)
        root.addLayout(bt)
        self.btn_apply.clicked.connect(self.apply)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_defaults.clicked.connect(self.defaults)
        self._building = False
        self.refresh()

    # --- вкладки ---
    def _tab_view(self):
        w = QWidget()
        f = QFormLayout(w)
        self.c_view = QComboBox(); self.c_view.addItem("Мини-графики", "bars"); self.c_view.addItem("Кольца", "rings")
        self.c_orient = QComboBox(); self.c_orient.addItem("Горизонтально", "horizontal"); self.c_orient.addItem("Вертикально", "vertical")
        self.s_width = QSpinBox(); self.s_width.setSuffix(" px"); self.s_width.setRange(100, 8000)
        self.r_scale = SliderRow(75, 200, 100, " %", self._set_scale)
        self.s_font = QSpinBox(); self.s_font.setRange(8, 24); self.s_font.setSuffix(" пт")
        self.r_transp = SliderRow(0, 100, 15, " %", self._set_transp)
        f.addRow("Вид", self.c_view)
        f.addRow("Расположение", self.c_orient)
        f.addRow("Ширина", self.s_width)
        f.addRow("Масштаб", self.r_scale)
        f.addRow("Размер шрифта", self.s_font)
        f.addRow("Прозрачность фона", self.r_transp)
        self.c_view.currentIndexChanged.connect(lambda _: self._guard(lambda: self.app.set_view(self.c_view.currentData())))
        self.c_orient.currentIndexChanged.connect(lambda _: self._guard(lambda: self.app.set_orientation(self.c_orient.currentData())))
        self.s_width.valueChanged.connect(lambda v: self._guard(lambda: self.app.set_width(v)))
        self.s_font.valueChanged.connect(lambda v: self._guard(lambda: self.app.set_font(v)))
        self.tabs.addTab(w, "Вид")

    def _tab_metrics(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Отметьте показатели и перетащите строки, чтобы изменить порядок:"))
        self.lst = QListWidget()
        self.lst.setDragDropMode(QAbstractItemView.InternalMove)
        self.lst.setDefaultDropAction(Qt.MoveAction)
        lay.addWidget(self.lst, 1)
        self.lst.itemChanged.connect(lambda _i: self._metrics_changed())
        self.lst.model().rowsMoved.connect(lambda *a: self._metrics_changed())
        gl = QHBoxLayout()
        gl.addWidget(QLabel("Видеокарта в плитке:"))
        self.c_gpu = QComboBox()
        gl.addWidget(self.c_gpu, 1)
        lay.addLayout(gl)
        self.c_gpu.currentIndexChanged.connect(lambda _i: self._guard(lambda: self._gpu_changed()))
        self.tabs.addTab(w, "Показатели")

    def _tab_thresholds(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.th = {}
        for key, title, unit in (("load", "Загрузка ЦП, видеокарты, диска, сети", "%"),
                                 ("cpu_temp", "Температура ЦП", "°C"), ("gpu_temp", "Температура видеокарты", "°C"),
                                 ("ram", "Оперативная память", "%")):
            g = QGroupBox(title)
            fl = QHBoxLayout(g)
            spins = []
            for name in ("жёлтый от", "оранжевый от", "красный от"):
                fl.addWidget(QLabel(name))
                sp = QSpinBox(); sp.setRange(1, 150); sp.setSuffix(" " + unit)
                sp.valueChanged.connect(lambda _v, k=key: self._guard(lambda: self._th_changed(k)))
                fl.addWidget(sp)
                spins.append(sp)
            self.th[key] = spins
            lay.addWidget(g)
        lay.addStretch(1)
        self.tabs.addTab(w, "Пороги")

    def _tab_network(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Адаптеры, трафик которых суммируется в плитке «Сеть». Имя и цвет видны в легенде графика."))
        self.k_tun = QCheckBox("Учитывать VPN-туннели (может удвоить трафик физического адаптера)")
        lay.addWidget(self.k_tun)
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Учитывать", "Адаптер", "Имя в виджете", "Цвет"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tbl.verticalHeader().setVisible(False)
        lay.addWidget(self.tbl, 1)
        self.k_tun.toggled.connect(lambda v: self._guard(lambda: self._net_changed()))
        self.tbl.itemChanged.connect(lambda _i: self._guard(lambda: self._net_changed()))
        self.tabs.addTab(w, "Сеть")

    def _net_rows(self):
        raw = (self.app.last_raw.get("net") or {}).get("adapters") or []
        names = [a["name"] for a in raw]
        for n in self.cfg["net"]["adapters"]:
            if n not in names:
                names.append(n)
        return names

    def _fill_net(self):
        from pulseflow.model import adapter_kind
        ncfg = self.cfg["net"]
        self.k_tun.setChecked(ncfg["include_tunnels"])
        names = self._net_rows()
        self.tbl.blockSignals(True)
        self.tbl.setRowCount(len(names))
        kinds = {"physical": "", "tunnel": " (VPN)", "virtual": " (виртуальный)"}
        for r, n in enumerate(names):
            ov = ncfg["adapters"].get(n, {})
            sel = {a["name"] for a in self.app.proc.net_selection((self.app.last_raw.get("net") or {}).get("adapters") or [])}
            en = ov.get("enabled")
            if en is None:
                en = n in sel or (adapter_kind(n) == "physical")
            c = QTableWidgetItem(); c.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            c.setCheckState(Qt.Checked if en else Qt.Unchecked)
            self.tbl.setItem(r, 0, c)
            it = QTableWidgetItem(n + kinds[adapter_kind(n)]); it.setData(Qt.UserRole, n); it.setFlags(Qt.ItemIsEnabled)
            self.tbl.setItem(r, 1, it)
            self.tbl.setItem(r, 2, QTableWidgetItem(ov.get("label") or self.app.proc.net_label(n)))
            col = ov.get("color") or self.app.proc.net_color(n)
            b = QPushButton(col)
            b.setStyleSheet(f"background:{col}; color:#101010;")
            b.clicked.connect(lambda _=False, name=n: self._pick_color(name))
            self.tbl.setCellWidget(r, 3, b)
        self.tbl.blockSignals(False)

    def _pick_color(self, name):
        cur = self.cfg["net"]["adapters"].get(name, {}).get("color") or self.app.proc.net_color(name)
        col = QColorDialog.getColor(QColor(cur), self, "Цвет адаптера")
        if col.isValid():
            self.set_net_color(name, col.name())

    def set_net_color(self, name, hexcolor):
        self.cfg["net"]["adapters"].setdefault(name, {})["color"] = hexcolor
        self._fill_net()
        self._net_changed()

    def _net_changed(self, refill=False):
        from pulseflow.model import adapter_kind, short_name
        ncfg = self.cfg["net"]
        toggled = ncfg["include_tunnels"] != self.k_tun.isChecked()
        ncfg["include_tunnels"] = self.k_tun.isChecked()
        for r in range(self.tbl.rowCount()):
            name = self.tbl.item(r, 1).data(Qt.UserRole)
            kind = adapter_kind(name)
            default = kind == "physical" or (kind == "tunnel" and ncfg["include_tunnels"])
            ov = ncfg["adapters"].setdefault(name, {})
            checked = self.tbl.item(r, 0).checkState() == Qt.Checked
            ov["enabled"] = None if (checked == default and not toggled) or toggled and checked == default else checked
            if toggled:
                ov["enabled"] = None
            lab = self.tbl.item(r, 2).text().strip()
            ov["label"] = "" if lab == short_name(name) else lab
        if toggled or refill:
            self._building = True
            try:
                self._fill_net()
            finally:
                self._building = False
        self.app.widget.update()

    def _tab_behaviour(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        f = QFormLayout()
        self.c_layer = QComboBox(); self.c_layer.addItem("На уровне рабочего стола", "desktop"); self.c_layer.addItem("Поверх всех окон", "top")
        self.c_monitor = QComboBox()
        self.k_click = QCheckBox("Сквозной щелчок мыши")
        self.k_lock = QCheckBox("Закрепить положение")
        self.k_auto = QCheckBox("Запускать вместе с Windows")
        f.addRow("Слой", self.c_layer)
        f.addRow("Монитор", self.c_monitor)
        f.addRow(self.k_click)
        f.addRow(self.k_lock)
        f.addRow(self.k_auto)
        lay.addLayout(f)
        g = QGroupBox("Автоскрытие")
        gf = QFormLayout(g)
        self.k_hide = QCheckBox("Скрывать виджет, показывать при наведении мыши")
        self.d_delay = QDoubleSpinBox(); self.d_delay.setRange(0, 2); self.d_delay.setSingleStep(0.1); self.d_delay.setSuffix(" с")
        self.d_show = QDoubleSpinBox(); self.d_show.setRange(1, 60); self.d_show.setDecimals(0); self.d_show.setSuffix(" с")
        self.d_fade = QDoubleSpinBox(); self.d_fade.setRange(0, 1); self.d_fade.setSingleStep(0.1); self.d_fade.setSuffix(" с")
        gf.addRow(self.k_hide)
        gf.addRow("Задержка появления", self.d_delay)
        gf.addRow("Время показа", self.d_show)
        gf.addRow("Длительность появления и скрытия", self.d_fade)
        lay.addWidget(g)
        lay.addStretch(1)
        self.tabs.addTab(w, "Поведение")
        self.c_layer.currentIndexChanged.connect(lambda _: self._guard(lambda: self.app.set_top(self.c_layer.currentData() == "top")))
        self.c_monitor.currentIndexChanged.connect(lambda _: self._guard(lambda: self.app.set_monitor(self.c_monitor.currentData())))
        self.k_click.toggled.connect(lambda v: self._guard(lambda: self.app.set_click_through(v)))
        self.k_lock.toggled.connect(lambda v: self._guard(lambda: self.app.set_locked(v)))
        self.k_auto.toggled.connect(lambda v: self._guard(lambda: self._set_autostart(v)))
        self.k_hide.toggled.connect(lambda v: self._guard(lambda: self._ah_changed()))
        for d in (self.d_delay, self.d_show, self.d_fade):
            d.valueChanged.connect(lambda _v: self._guard(lambda: self._ah_changed()))

    def _tab_updates(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.k_upd = QCheckBox("Автоматически проверять обновления (при запуске и раз в сутки)")
        lay.addWidget(self.k_upd)
        self.l_ver = QLabel()
        lay.addWidget(self.l_ver)
        row = QHBoxLayout()
        self.b_check = QPushButton("Проверить сейчас")
        row.addWidget(self.b_check); row.addStretch(1)
        lay.addLayout(row)
        self.l_upd = QLabel(); self.l_upd.setWordWrap(True)
        lay.addWidget(self.l_upd)
        self.b_unskip = QPushButton("Снова предлагать пропущенную версию")
        lay.addWidget(self.b_unskip)
        note = QLabel("Проверка читает публичные релизы github.com/Untwo154/pulseflow без токенов. Скачивание и установка "
                      "выполняются только по вашей кнопке; установщик проверяется по SHA256 из релиза.")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        self.tabs.addTab(w, "Обновления")
        self.k_upd.toggled.connect(lambda v: self._guard(lambda: self._upd_toggled(v)))
        self.b_check.clicked.connect(lambda: (self.app.updates.check(manual=True), self.refresh_update()))
        self.b_unskip.clicked.connect(self._unskip)

    def _upd_toggled(self, v):
        self.cfg["update"]["auto_check"] = bool(v)
        if v:
            self.app.updates.start()
        else:
            self.app.updates.timer.stop()

    def _unskip(self):
        self.cfg["update"]["skipped"] = ""
        self.refresh_update()

    def refresh_update(self):
        from pulseflow import __version__
        sk = self.cfg["update"]["skipped"]
        self.l_ver.setText(f"Установленная версия: {__version__}")
        self.l_upd.setText(self.app.updates.status + (f"\nПропущена версия {sk}" if sk else ""))
        self.b_unskip.setVisible(bool(sk))
        self.b_check.setEnabled(not self.app.updates.busy)

    # --- обработчики ---
    def _guard(self, fn):
        if self._building:
            return
        fn()
        self.refresh_sizes()

    def _set_scale(self, v):
        self._guard(lambda: self.app.set_scale(v))

    def _set_transp(self, v):
        self._guard(lambda: self.app.set_opacity(100 - v))

    def _set_autostart(self, v):
        self.cfg["autostart"] = bool(v)   # реестр меняется по «Применить»

    def _metrics_changed(self):
        if self._building:
            return
        order = [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count()) if self.lst.item(i).checkState() == Qt.Checked]
        if not order:   # хотя бы один показатель должен остаться
            self.refresh()
            return
        self.app.set_metrics(order)

    def _fill_gpu(self):
        sel = (self.cfg.get("gpu") or {}).get("select", "auto")
        names = [g["name"] for g in (self.app.last_raw.get("gpus") or [])]
        if sel != "auto" and sel not in names:
            names.append(sel)
        self.c_gpu.clear()
        self.c_gpu.addItem("Авто (с наибольшей загрузкой)", "auto")
        for n in dict.fromkeys(names):
            self.c_gpu.addItem(n, n)
        self.c_gpu.setCurrentIndex(max(0, self.c_gpu.findData(sel)))

    def _gpu_changed(self):
        self.app.set_gpu_select(self.c_gpu.currentData() or "auto")

    def _th_changed(self, key):
        vals = sorted(s.value() for s in self.th[key])
        self.cfg["thresholds"][key] = vals
        self.app.widget.update()
        self.app.reprocess()

    def _ah_changed(self):
        ah = self.cfg["autohide"]
        ah["enabled"] = self.k_hide.isChecked()
        ah["delay_s"], ah["show_s"], ah["fade_s"] = self.d_delay.value(), self.d_show.value(), self.d_fade.value()
        self.app.autohide.configure()

    # --- состояние ---
    def refresh_sizes(self):
        self._building = True
        try:
            k = f"{self.cfg['view']}.{self.cfg['orientation']}"
            self.s_width.setValue(int(self.cfg["sizes"][k][0]))
        finally:
            self._building = False

    def refresh(self):
        """Показать текущие значения cfg в элементах, не запуская обработчиков."""
        c = self.cfg
        self._building = True
        try:
            self.c_view.setCurrentIndex(self.c_view.findData(c["view"]))
            self.c_orient.setCurrentIndex(self.c_orient.findData(c["orientation"]))
            self.r_scale.set(c["scale"])
            self.s_font.setValue(c["font_pt"])
            self.r_transp.set(100 - c["opacity"])
            self.lst.clear()
            for key in list(c["metrics"]) + [m for m in cfgmod.METRICS if m not in c["metrics"]]:
                it = QListWidgetItem(TITLES[key])
                it.setData(Qt.UserRole, key)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                it.setCheckState(Qt.Checked if key in c["metrics"] else Qt.Unchecked)
                self.lst.addItem(it)
            for key, spins in self.th.items():
                for sp, v in zip(spins, c["thresholds"][key]):
                    sp.setValue(int(v))
            self.c_layer.setCurrentIndex(self.c_layer.findData(c["layer"]))
            self.c_monitor.clear()
            self.c_monitor.addItem("Основной", "")
            for name in self.app.monitor_names():
                self.c_monitor.addItem(name, name)
            self.c_monitor.setCurrentIndex(max(0, self.c_monitor.findData(c.get("monitor", ""))))
            self._fill_gpu()
            self.k_upd.setChecked(c["update"]["auto_check"])
            self.refresh_update()
            self._fill_net()
            self.k_click.setChecked(c["click_through"])
            self.k_lock.setChecked(c["locked"])
            self.k_auto.setChecked(c["autostart"])
            ah = c["autohide"]
            self.k_hide.setChecked(ah["enabled"])
            self.d_delay.setValue(ah["delay_s"]); self.d_show.setValue(ah["show_s"]); self.d_fade.setValue(ah["fade_s"])
            k = f"{c['view']}.{c['orientation']}"
            self.s_width.setValue(int(c["sizes"][k][0]))
        finally:
            self._building = False

    # --- кнопки ---
    def apply(self):
        self.app.apply_settings()
        self.snapshot = copy.deepcopy(self.cfg)
        self.status.setText("Сохранено")

    def cancel(self):
        self.app.restore_config(self.snapshot)
        self.status.setText("")
        self.close()

    def defaults(self):
        d = copy.deepcopy(cfgmod.DEFAULTS)
        for k in ("positions", "monitor", "visible"):
            d[k] = copy.deepcopy(self.cfg[k])
        self.app.restore_config(d)
        self.refresh()
        self.status.setText("Исходный вид (нажмите «Применить»)")

    def closeEvent(self, e):
        if self.app.settings_open:
            self.app.restore_config(self.snapshot, closing=True)
        self.app.settings_open = False
        self.app.settings = None
        self.app.autohide.poll()
        e.accept()
