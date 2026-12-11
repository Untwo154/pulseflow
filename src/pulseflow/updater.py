"""Проверка и установка обновлений через публичные релизы GitHub (без токенов, анонимный запрос).

Порядок: узнать последний релиз -> сравнить версию -> по кнопке пользователя скачать установщик в
%LOCALAPPDATA%\\PulseFlow\\updates -> сверить SHA256 (SHA256SUMS.txt релиза, запасной источник: поле digest ассета)
-> по кнопке запустить установщик. Без подтверждённого хеша установщик не запускается."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pulseflow import __version__

REPO = "Untwo154/pulseflow"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
ALLOWED_PREFIX = f"https://github.com/{REPO}/releases/download/"
SETUP_RE = re.compile(r"^PulseFlow-Setup-[0-9][0-9A-Za-z.\-]*\.exe$")
SUMS_NAME = "SHA256SUMS.txt"
TIMEOUT = 20
INSTALL_ARGS = "/SILENT /SUPPRESSMSGBOXES /NORESTART /RELAUNCH"


class UpdateError(Exception):
    """Любая ожидаемая неудача: сеть, формат ответа, хеш. Текст понятен пользователю."""


def parse_version(s: str) -> tuple[int, ...]:
    m = re.match(r"^\s*[vV]?(\d+(?:\.\d+)*)", s or "")
    if not m:
        raise UpdateError(f"не удалось разобрать версию «{s}»")
    parts = [int(x) for x in m.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


@dataclass
class Release:
    version: str
    tag: str
    body: str
    page: str
    asset_name: str
    asset_url: str
    asset_size: int
    digest: str = ""            # «sha256:…» из API, запасной источник хеша
    sums_url: str = ""          # SHA256SUMS.txt в релизе
    published: str = ""


def _headers() -> dict:
    return {"User-Agent": f"PulseFlow/{__version__}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def http_get(url: str, timeout: float = TIMEOUT) -> bytes:
    """Одиночный GET; все сетевые ошибки (включая 404 и ограничение запросов) превращаются в UpdateError."""
    if not url.startswith("https://"):
        raise UpdateError("разрешены только адреса https")
    req = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise UpdateError(f"сервер ответил {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"нет связи с GitHub ({getattr(e, 'reason', e)})") from e


def parse_release(data: dict) -> Release:
    if not isinstance(data, dict) or "tag_name" not in data:
        raise UpdateError("неожиданный ответ GitHub")
    if data.get("draft") or data.get("prerelease"):
        raise UpdateError("последний релиз помечен как черновик или предварительный")
    tag = str(data["tag_name"])
    parse_version(tag)
    setup, sums = None, None
    for a in data.get("assets") or []:
        name = str(a.get("name", ""))
        if SETUP_RE.match(name):
            setup = a
        elif name == SUMS_NAME:
            sums = a
    if setup is None:
        raise UpdateError("в релизе нет установщика PulseFlow-Setup-*.exe")
    url = str(setup.get("browser_download_url", ""))
    if not url.startswith(ALLOWED_PREFIX):
        raise UpdateError("адрес установщика не принадлежит репозиторию PulseFlow")
    sums_url = str(sums.get("browser_download_url", "")) if sums else ""
    if sums_url and not sums_url.startswith(ALLOWED_PREFIX):
        sums_url = ""
    return Release(version=".".join(map(str, parse_version(tag))), tag=tag, body=str(data.get("body") or ""),
                   page=str(data.get("html_url") or RELEASES_PAGE), asset_name=str(setup["name"]), asset_url=url,
                   asset_size=int(setup.get("size") or 0), digest=str(setup.get("digest") or ""), sums_url=sums_url,
                   published=str(data.get("published_at") or ""))


def check_latest(current: str = __version__, fetch: Callable[[str], bytes] = http_get) -> Release | None:
    """Последний релиз, если он новее current; иначе None. Ошибки: UpdateError."""
    raw = fetch(API_LATEST)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise UpdateError("ответ GitHub не разобран") from e
    rel = parse_release(data)
    return rel if is_newer(rel.version, current) else None


def parse_sums(text: str, name: str) -> str | None:
    """Формат sha256sum: «<64 hex>  <имя>» (допускается «*» перед именем)."""
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m and m.group(2) == name:
            return m.group(1).lower()
    return None


def expected_sha256(rel: Release, fetch: Callable[[str], bytes] = http_get) -> tuple[str, str]:
    """(хеш, источник). Сначала SHA256SUMS.txt, затем digest ассета. Если подтвердить нечем: UpdateError."""
    if rel.sums_url:
        try:
            h = parse_sums(fetch(rel.sums_url).decode("utf-8", "replace"), rel.asset_name)
            if h:
                return h, SUMS_NAME
        except UpdateError:
            pass
    m = re.match(r"^sha256:([0-9a-fA-F]{64})$", rel.digest or "")
    if m:
        return m.group(1).lower(), "digest ассета GitHub"
    raise UpdateError("в релизе нет контрольной суммы SHA256, установка отменена")


def updates_dir() -> Path:
    override = os.environ.get("PULSEFLOW_UPDATES_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "PulseFlow" / "updates"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _open_stream(url: str):
    if not url.startswith("https://"):
        raise UpdateError("разрешены только адреса https")
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=_headers()), timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        raise UpdateError(f"сервер ответил {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"нет связи с GitHub ({getattr(e, 'reason', e)})") from e


def download_verified(rel: Release, dest_dir: Path | None = None, progress: Callable[[int, int], None] | None = None,
                      fetch: Callable[[str], bytes] = http_get, opener: Callable = _open_stream,
                      cancelled: Callable[[], bool] = lambda: False) -> Path:
    """Скачать установщик и сверить SHA256. Несовпадение: файл удаляется, UpdateError. Возвращает путь к проверенному файлу."""
    want, source = expected_sha256(rel, fetch)           # сначала убеждаемся, что проверить будет чем
    d = Path(dest_dir) if dest_dir else updates_dir()
    d.mkdir(parents=True, exist_ok=True)
    final, part = d / rel.asset_name, d / (rel.asset_name + ".part")
    if final.exists() and sha256_file(final) == want:    # уже скачан и цел
        return final
    h = hashlib.sha256()
    done = 0
    try:
        with opener(rel.asset_url) as r, open(part, "wb") as out:
            total = int(getattr(r, "length", None) or rel.asset_size or 0)
            while True:
                if cancelled():
                    raise UpdateError("загрузка отменена")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk); h.update(chunk); done += len(chunk)
                if progress:
                    progress(done, total)
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    except OSError as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"ошибка загрузки: {e}") from e
    if rel.asset_size and done != rel.asset_size:
        part.unlink(missing_ok=True)
        raise UpdateError(f"размер файла не совпал ({done} вместо {rel.asset_size} байт)")
    if h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise UpdateError("контрольная сумма SHA256 не совпала, файл удалён")
    os.replace(part, final)
    return final


def cleanup_old(keep: Path | None = None, dest_dir: Path | None = None):
    d = Path(dest_dir) if dest_dir else updates_dir()
    if not d.exists():
        return
    for f in d.iterdir():
        if f != keep and (f.suffix in (".exe", ".part")) and f.name.startswith("PulseFlow-Setup-"):
            try:
                f.unlink()
            except OSError:
                pass


def shell_execute(path: str, params: str) -> int:
    """ShellExecuteW с запросом прав администратора (UAC). Возвращает код: больше 32 это успех."""
    if sys.platform != "win32":
        return 0
    import ctypes
    ctypes.windll.shell32.ShellExecuteW.restype = ctypes.c_void_p
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", path, params, str(Path(path).parent), 1)
    return int(r or 0)


def launch_installer(path: Path, execute: Callable[[str, str], int] = shell_execute) -> bool:
    """Запуск проверенного установщика. True, только если Windows приняла запуск (код > 32)."""
    return execute(str(path), INSTALL_ARGS) > 32


def now() -> float:
    return time.time()
