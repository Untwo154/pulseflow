import hashlib
import io
import json
import time
import urllib.error

import pytest

from pulseflow import config, updater
from pulseflow.app import PulseApp
from pulseflow.collector import DemoCollector

DATA = b"MZ-test-installer-bytes" * 5000
SHA = hashlib.sha256(DATA).hexdigest()
BASE = "https://github.com/Untwo154/pulseflow/releases/download/v0.2.2/"


def release_json(version="0.2.2", digest=True, sums=False, size=len(DATA), url=None, **extra):
    assets = [{"name": f"PulseFlow-Setup-{version}.exe", "size": size, "digest": f"sha256:{SHA}" if digest else None,
               "browser_download_url": url or f"{BASE}PulseFlow-Setup-{version}.exe"}]
    if sums:
        assets.append({"name": "SHA256SUMS.txt", "size": 100, "browser_download_url": BASE + "SHA256SUMS.txt"})
    d = {"tag_name": "v" + version, "name": "PulseFlow " + version, "draft": False, "prerelease": False,
         "html_url": "https://github.com/Untwo154/pulseflow/releases/tag/v" + version, "body": "## Что нового\n- видеокарты AMD и Intel",
         "assets": assets, "published_at": "2026-12-11T12:00:00Z"}
    d.update(extra)
    return d


def fetcher(data, sums_text=None):
    def f(url):
        if url == updater.API_LATEST:
            if isinstance(data, Exception):
                raise data
            return json.dumps(data).encode() if not isinstance(data, bytes) else data
        if url.endswith("SHA256SUMS.txt"):
            if sums_text is None:
                raise updater.UpdateError("сервер ответил 404")
            return sums_text.encode()
        raise AssertionError(url)
    return f


class FakeResp(io.BytesIO):
    def __init__(self, b):
        super().__init__(b); self.length = len(b)
    def __enter__(self): return self
    def __exit__(self, *a): return False


def opener_of(b, calls=None):
    def o(url):
        if calls is not None:
            calls.append(url)
        return FakeResp(b)
    return o


def test_version_compare():
    assert updater.parse_version("v0.2.10") == (0, 2, 10)
    assert updater.is_newer("0.2.10", "0.2.9") and updater.is_newer("0.3", "0.2.9")
    assert not updater.is_newer("0.2.2", "0.2.2") and not updater.is_newer("0.2.1", "0.2.2")
    with pytest.raises(updater.UpdateError):
        updater.parse_version("beta")


def test_check_latest_variants():
    assert updater.check_latest("0.2.2", fetcher(release_json("0.2.2"))) is None
    assert updater.check_latest("0.2.3", fetcher(release_json("0.2.2"))) is None
    r = updater.check_latest("0.2.1", fetcher(release_json("0.2.2")))
    assert r.version == "0.2.2" and r.asset_name == "PulseFlow-Setup-0.2.2.exe" and r.digest == "sha256:" + SHA
    assert "видеокарты" in r.body


def test_check_latest_errors():
    for bad in (updater.UpdateError("сервер ответил 404"), b"<html>", b"{}", release_json(draft=True), release_json(prerelease=True)):
        with pytest.raises(updater.UpdateError):
            updater.check_latest("0.2.1", fetcher(bad))
    nosetup = release_json(); nosetup["assets"] = []
    with pytest.raises(updater.UpdateError):
        updater.check_latest("0.2.1", fetcher(nosetup))


def test_foreign_asset_url_rejected():
    with pytest.raises(updater.UpdateError):
        updater.check_latest("0.2.1", fetcher(release_json(url="https://evil.example.com/PulseFlow-Setup-0.2.2.exe")))
    with pytest.raises(updater.UpdateError):
        updater.check_latest("0.2.1", fetcher(release_json(url="http://github.com/Untwo154/pulseflow/releases/download/v0.2.2/PulseFlow-Setup-0.2.2.exe")))


def test_http_get_maps_errors(monkeypatch):
    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(updater.urllib.request, "urlopen", boom)
    with pytest.raises(updater.UpdateError, match="404"):
        updater.http_get(updater.API_LATEST)
    def net(req, timeout=0):
        raise urllib.error.URLError("нет сети")
    monkeypatch.setattr(updater.urllib.request, "urlopen", net)
    with pytest.raises(updater.UpdateError, match="нет связи"):
        updater.http_get(updater.API_LATEST)
    with pytest.raises(updater.UpdateError):
        updater.http_get("http://api.github.com/x")


def test_sha_sources():
    sums = f"{SHA}  PulseFlow-Setup-0.2.2.exe\n{'0' * 64}  other.txt\n"
    r = updater.parse_release(release_json(sums=True, digest=False))
    assert updater.expected_sha256(r, fetcher(release_json(), sums)) == (SHA, "SHA256SUMS.txt")
    r2 = updater.parse_release(release_json(sums=False, digest=True))
    assert updater.expected_sha256(r2, fetcher(None)) == (SHA, "digest ассета GitHub")
    # SHA256SUMS.txt недоступен, но есть digest
    r3 = updater.parse_release(release_json(sums=True, digest=True))
    assert updater.expected_sha256(r3, fetcher(release_json()))[1] == "digest ассета GitHub"
    # подтвердить нечем
    r4 = updater.parse_release(release_json(sums=False, digest=False))
    with pytest.raises(updater.UpdateError, match="контрольной суммы"):
        updater.expected_sha256(r4, fetcher(None))
    assert updater.parse_sums("abc  PulseFlow-Setup-0.2.2.exe", "PulseFlow-Setup-0.2.2.exe") is None
    assert updater.parse_sums(f"{SHA} *PulseFlow-Setup-0.2.2.exe", "PulseFlow-Setup-0.2.2.exe") == SHA


def test_download_ok(tmp_path):
    r = updater.parse_release(release_json())
    seen = []
    p = updater.download_verified(r, tmp_path, progress=lambda a, b: seen.append((a, b)), opener=opener_of(DATA))
    assert p.read_bytes() == DATA and seen and seen[-1][0] == len(DATA)
    assert not list(tmp_path.glob("*.part"))
    calls = []
    p2 = updater.download_verified(r, tmp_path, opener=opener_of(DATA, calls))   # уже скачан и цел: повторной загрузки нет
    assert p2 == p and not calls


def test_download_hash_mismatch_removes_file(tmp_path):
    r = updater.parse_release(release_json())
    bad = b"X" * len(DATA)
    with pytest.raises(updater.UpdateError, match="SHA256 не совпала"):
        updater.download_verified(r, tmp_path, opener=opener_of(bad))
    assert list(tmp_path.iterdir()) == []


def test_download_size_mismatch_and_no_hash(tmp_path):
    r = updater.parse_release(release_json(size=len(DATA) + 5))
    with pytest.raises(updater.UpdateError, match="размер"):
        updater.download_verified(r, tmp_path, opener=opener_of(DATA))
    assert list(tmp_path.iterdir()) == []
    r = updater.parse_release(release_json(digest=False))
    calls = []
    with pytest.raises(updater.UpdateError):
        updater.download_verified(r, tmp_path, opener=opener_of(DATA, calls))
    assert not calls and list(tmp_path.iterdir()) == []      # без хеша файл даже не скачивается


def test_download_cancel(tmp_path):
    r = updater.parse_release(release_json())
    with pytest.raises(updater.UpdateError, match="отменена"):
        updater.download_verified(r, tmp_path, opener=opener_of(DATA), cancelled=lambda: True)
    assert list(tmp_path.iterdir()) == []


def test_launch_installer_codes(tmp_path):
    got = []
    def ex(code):
        def f(path, params):
            got.append((path, params)); return code
        return f
    assert updater.launch_installer(tmp_path / "a.exe", ex(42))
    assert not updater.launch_installer(tmp_path / "a.exe", ex(5))
    assert "/SILENT" in got[0][1] and "/RELAUNCH" in got[0][1]


# --- менеджер и окна ---
def make(qapp, data, execute=None, sums=None):
    cfg = config.load()
    app = PulseApp(qapp, cfg, DemoCollector(), with_tray=True, update_fetch=fetcher(data, sums),
                   update_execute=execute or (lambda p, a: 42))
    app.updates.run_async = False
    app.start(show=True)
    return app


def done(app):
    app.timer.stop(); app.autohide.timer.stop(); app.widget.close()
    if app.updates.dialog is not None:
        app.updates.dialog.close()
    if app.settings is not None:
        app.settings.close()


def test_manager_notifies_once_and_menu(qapp, monkeypatch):
    app = make(qapp, release_json("9.0.0"))
    shown = []
    monkeypatch.setattr(app.tray.icon, "showMessage", lambda *a, **k: shown.append(a))
    app.updates.check(manual=False)
    assert app.updates.release.version == "9.0.0" and len(shown) == 1 and "9.0.0" in shown[0][0]
    assert app.tray.actions["update_now"].isVisible() or not app.tray.menu.isVisible()
    assert "9.0.0" in app.tray.actions["update_now"].text()
    app.updates.check(manual=False)
    assert len(shown) == 1          # повторно в этом же запуске не беспокоим
    done(app)


def test_manager_skip_later_and_error(qapp, monkeypatch):
    app = make(qapp, release_json("9.0.0"))
    shown = []
    monkeypatch.setattr(app.tray.icon, "showMessage", lambda *a, **k: shown.append(a))
    rel = updater.parse_release(release_json("9.0.0"))
    app.updates.skip(rel)
    app.updates.check(manual=False)
    assert not shown and app.cfg["update"]["skipped"] == "9.0.0"
    assert not app.tray.actions["update_now"].isVisible()
    app.cfg["update"]["skipped"] = ""
    app.updates.later(rel)
    app.updates.check(manual=False)
    assert not shown and app.cfg["update"]["remind_after"] > time.time()
    app.updates.fetch = fetcher(updater.UpdateError("сервер ответил 404"))
    app.updates.check(manual=True)
    assert "404" in app.updates.status
    done(app)


def test_manager_up_to_date(qapp):
    app = make(qapp, release_json("0.2.2"))
    app.updates.check(manual=True)
    assert "последняя версия" in app.updates.status and app.updates.release is None
    done(app)


def test_dialog_download_and_install(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("PULSEFLOW_UPDATES_DIR", str(tmp_path / "u"))
    app = make(qapp, release_json("9.0.0", size=len(DATA)), execute=None)
    launched, quit_calls = [], []
    app.updates.execute = lambda p, a: (launched.append((p, a)), 42)[1]
    monkeypatch.setattr(app, "quit", lambda *a: quit_calls.append(1))
    app.updates.check(manual=True)               # ручная проверка открывает окно
    dlg = app.updates.dialog
    assert dlg is not None and "видеокарты" in dlg.text.toPlainText()
    assert not launched                          # без нажатия ничего не запускается
    # скачивание: подменяем открытие потока
    orig = updater.download_verified
    monkeypatch.setattr(updater, "download_verified", lambda rel, **k: orig(rel, opener=opener_of(DATA), **k))
    dlg.go()
    assert launched and launched[0][0].endswith("PulseFlow-Setup-9.0.0.exe") and "/RELAUNCH" in launched[0][1]
    assert quit_calls == [1]
    done(app)


def test_dialog_hash_mismatch_does_not_launch(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("PULSEFLOW_UPDATES_DIR", str(tmp_path / "u"))
    app = make(qapp, release_json("9.0.0", size=len(DATA)))
    launched = []
    app.updates.execute = lambda p, a: (launched.append(p), 42)[1]
    app.updates.check(manual=True)
    orig = updater.download_verified
    monkeypatch.setattr(updater, "download_verified", lambda rel, **k: orig(rel, opener=opener_of(b"X" * len(DATA)), **k))
    app.updates.dialog.go()
    assert not launched and "SHA256" in app.updates.dialog.info.text()
    assert not list((tmp_path / "u").glob("*.exe"))
    done(app)


def test_uac_refused_keeps_widget(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("PULSEFLOW_UPDATES_DIR", str(tmp_path / "u"))
    app = make(qapp, release_json("9.0.0", size=len(DATA)), execute=lambda p, a: 5)
    quit_calls = []
    monkeypatch.setattr(app, "quit", lambda *a: quit_calls.append(1))
    app.updates.check(manual=True)
    orig = updater.download_verified
    monkeypatch.setattr(updater, "download_verified", lambda rel, **k: orig(rel, opener=opener_of(DATA), **k))
    app.updates.dialog.go()
    assert not quit_calls and "не приняла" in app.updates.dialog.info.text()
    done(app)


def test_settings_updates_tab(qapp):
    app = make(qapp, release_json("0.2.2"))
    dlg = app.open_settings()
    titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    assert "Обновления" in titles
    dlg.k_upd.setChecked(False)
    assert app.cfg["update"]["auto_check"] is False and not app.updates.timer.isActive()
    dlg.k_upd.setChecked(True)
    assert app.cfg["update"]["auto_check"] is True and app.updates.timer.isActive()
    dlg.b_check.click()
    assert "последняя версия" in dlg.l_upd.text()
    dlg.cancel()
    done(app)


def test_cancel_settings_keeps_skipped(qapp):
    app = make(qapp, release_json("0.2.2"))
    dlg = app.open_settings()
    app.cfg["update"]["skipped"] = "9.9.9"
    dlg.cancel()
    assert app.cfg["update"]["skipped"] == "9.9.9"
    done(app)


def test_gpu_select_in_settings(qapp):
    app = make(qapp, release_json("0.2.2"))
    app.on_raw(app.collector.sample())
    dlg = app.open_settings()
    items = [dlg.c_gpu.itemText(i) for i in range(dlg.c_gpu.count())]
    assert items[0].startswith("Авто") and any("UHD" in x for x in items)
    dlg.c_gpu.setCurrentIndex(dlg.c_gpu.findData("Intel(R) UHD Graphics 770"))
    assert app.cfg["gpu"]["select"] == "Intel(R) UHD Graphics 770"
    app.on_raw(app.collector.sample())
    assert app.proc.metrics["gpu"].title == "GPU UHD 770"
    dlg.cancel()
    assert app.cfg["gpu"]["select"] == "auto"
    done(app)
