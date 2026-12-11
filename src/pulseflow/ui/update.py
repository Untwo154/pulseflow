"""Обновления в интерфейсе: менеджер проверок (таймеры, уведомление в трее) и окно со списком изменений."""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QTextBrowser,
                               QVBoxLayout)

from pulseflow import __version__, updater
from pulseflow.diaglog import log

FIRST_CHECK_S = 60
EVERY_S = 24 * 3600
REMIND_S = 24 * 3600


class UpdateManager(QObject):
    """Проверка при запуске (через минуту) и раз в сутки; ничего не скачивает и не ставит без кнопки пользователя."""
    result = Signal(object, bool)      # (Release | None | строка ошибки, ручная проверка)
    progress = Signal(int, int)
    downloaded = Signal(object)        # путь к проверенному файлу или строка ошибки

    def __init__(self, app, fetch=None, execute=None, first_delay_s: float = FIRST_CHECK_S, run_async: bool = True):
        super().__init__()
        self.app = app
        self.fetch = fetch or updater.http_get
        self.execute = execute or updater.shell_execute
        self.run_async = run_async
        self.release = None
        self.status = "Проверка ещё не выполнялась"
        self.notified: set[str] = set()
        self.dialog = None
        self.busy = False
        self._wired = False
        self._cancel = False
        self.result.connect(self._on_result)
        self.downloaded.connect(self._on_downloaded)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._auto)
        self.first_delay_s = first_delay_s

    def start(self):
        if self.app.tray and not self._wired:
            self._wired = True
            self.app.tray.icon.messageClicked.connect(self.show_dialog)
        if self.cfg["auto_check"]:
            self.timer.start(int(self.first_delay_s * 1000))

    @property
    def cfg(self) -> dict:
        return self.app.cfg["update"]

    def _auto(self):
        if self.cfg["auto_check"]:
            self.check(manual=False)
        self.timer.start(EVERY_S * 1000)

    # --- проверка ---
    def check(self, manual: bool = True):
        if self.busy:
            return
        self.busy = True
        if manual:
            self.status = "Проверка…"
        if self.run_async:
            threading.Thread(target=self._work, args=(manual,), daemon=True, name="update-check").start()
        else:
            self._work(manual)

    def _work(self, manual: bool):
        try:
            res = updater.check_latest(__version__, self.fetch)
        except updater.UpdateError as e:
            log.warning("проверка обновлений: %s", e)
            res = str(e)
        except Exception as e:  # noqa: BLE001
            log.exception("проверка обновлений: непредвиденная ошибка")
            res = f"внутренняя ошибка: {e}"
        self.result.emit(res, manual)

    def _stamp(self) -> str:
        return time.strftime("%d.%m.%Y %H:%M")

    def _on_result(self, res, manual: bool):
        self.busy = False
        self.cfg["last_check"] = time.time()
        if isinstance(res, str):
            self.status = f"Не удалось проверить ({self._stamp()}): {res}"
        elif res is None:
            self.release = None
            self.status = f"Установлена последняя версия {__version__} (проверено {self._stamp()})"
            if manual and self.app.tray:
                self.app.tray.icon.showMessage("PulseFlow", f"Установлена последняя версия {__version__}")
        else:
            self.release = res
            self.status = f"Доступна версия {res.version} (проверено {self._stamp()})"
            log.info("найдено обновление %s (установлена %s)", res.version, __version__)
            skipped = self.cfg["skipped"] == res.version
            remind = time.time() < self.cfg["remind_after"]
            if manual:
                self.show_dialog()
            elif not skipped and not remind and res.version not in self.notified:
                self.notified.add(res.version)
                if self.app.tray:
                    self.app.tray.icon.showMessage(f"PulseFlow: доступна версия {res.version}",
                                                   "Нажмите, чтобы посмотреть изменения и обновить.")
        self.app.save()
        if self.app.tray:
            self.app.tray.sync_update(self.release if (self.release and self.cfg["skipped"] != self.release.version) else None)
        if self.app.settings is not None:
            self.app.settings.refresh_update()

    # --- окно ---
    def show_dialog(self, *_):
        if self.release is None:
            return
        if self.dialog is not None:
            self.dialog.raise_(); self.dialog.activateWindow()
            return
        self.dialog = UpdateDialog(self, self.release)
        self.dialog.finished.connect(lambda _r: setattr(self, "dialog", None))
        self.dialog.show()

    def skip(self, rel):
        self.cfg["skipped"] = rel.version
        self.app.save()
        if self.app.tray:
            self.app.tray.sync_update(None)

    def later(self, rel):
        self.cfg["remind_after"] = time.time() + REMIND_S
        self.app.save()

    # --- загрузка и установка (только по кнопке) ---
    def download(self, rel):
        self._cancel = False
        def work():
            try:
                p = updater.download_verified(rel, progress=lambda a, b: self.progress.emit(a, b), fetch=self.fetch,
                                              cancelled=lambda: self._cancel)
                log.info("установщик %s загружен и проверен: %s", rel.version, p)
                self.downloaded.emit(p)
            except updater.UpdateError as e:
                log.warning("загрузка обновления: %s", e)
                self.downloaded.emit(str(e))
            except Exception as e:  # noqa: BLE001
                log.exception("загрузка обновления")
                self.downloaded.emit(f"внутренняя ошибка: {e}")
        if self.run_async:
            threading.Thread(target=work, daemon=True, name="update-download").start()
        else:
            work()

    def _on_downloaded(self, res):
        if self.dialog is not None:
            self.dialog.on_downloaded(res)

    def install(self, path) -> bool:
        """Запустить проверенный установщик (после нажатия кнопки). Виджет закрывается, только если запуск принят."""
        ok = updater.launch_installer(path, self.execute)
        log.info("запуск установщика %s: %s", path, "принят" if ok else "отклонён (отмена UAC или ошибка)")
        if ok:
            self.app.quit()
        return ok


class UpdateDialog(QDialog):
    def __init__(self, mgr: UpdateManager, rel):
        super().__init__(None)
        self.mgr, self.rel, self.path = mgr, rel, None
        self.setWindowTitle("PulseFlow: доступно обновление")
        self.setMinimumSize(520, 420)
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>Доступна версия {rel.version}</b> (установлена {__version__})")
        lay.addWidget(head)
        lay.addWidget(QLabel("Что изменилось:"))
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setMarkdown(rel.body or "Описание изменений не приложено.")
        lay.addWidget(self.text, 1)
        self.bar = QProgressBar(); self.bar.setVisible(False)
        self.info = QLabel(""); self.info.setWordWrap(True)
        lay.addWidget(self.bar); lay.addWidget(self.info)
        row = QHBoxLayout()
        self.b_go = QPushButton("Скачать и установить")
        self.b_skip = QPushButton("Пропустить версию")
        self.b_later = QPushButton("Позже")
        for b in (self.b_go, self.b_skip):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.b_later)
        lay.addLayout(row)
        self.b_go.clicked.connect(self.go)
        self.b_skip.clicked.connect(self._skip)
        self.b_later.clicked.connect(self._later)
        mgr.progress.connect(self.on_progress)

    def go(self):
        if self.path is not None:                   # файл уже проверен: повторная попытка запуска
            self._install(); return
        self.b_go.setEnabled(False); self.b_skip.setEnabled(False)
        self.bar.setVisible(True); self.bar.setRange(0, 0)
        self.info.setText("Загрузка установщика и проверка SHA256…")
        self.mgr.download(self.rel)

    def on_progress(self, done, total):
        if total > 0:
            self.bar.setRange(0, 1000); self.bar.setValue(int(done * 1000 / total))
            self.info.setText(f"Загрузка: {done / 1048576:.1f} из {total / 1048576:.1f} МБ")

    def on_downloaded(self, res):
        self.bar.setVisible(False)
        self.b_skip.setEnabled(True); self.b_go.setEnabled(True)
        if isinstance(res, str):
            self.info.setText(f"Не удалось получить обновление: {res}")
            return
        self.path = res
        self.info.setText("Установщик загружен, SHA256 совпала. Сейчас Windows запросит подтверждение, виджет закроется и "
                          "запустится снова после установки.")
        self.b_go.setText("Установить сейчас")
        self._install()

    def _install(self):
        if not self.mgr.install(self.path):
            self.info.setText("Windows не приняла запуск установщика (возможно, отменён запрос прав). "
                              "Можно повторить кнопкой «Установить сейчас».")

    def _skip(self):
        self.mgr.skip(self.rel); self.close()

    def _later(self):
        self.mgr.later(self.rel); self.close()

    def closeEvent(self, e):
        self.mgr._cancel = True
        try:
            self.mgr.progress.disconnect(self.on_progress)
        except (RuntimeError, TypeError):
            pass
        e.accept()
