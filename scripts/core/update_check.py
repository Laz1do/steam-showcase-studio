"""GitHub Releases update checker & verified in-app self-updater for Steam Showcase Studio.

Supports both Lite (`SteamShowcaseStudio-win64-lite.exe`) and Full (`SteamShowcaseStudio-win64.exe`):
  - Queries official GitHub Releases metadata (assets, sizes, release notes, SHA256SUMS.txt).
  - Lets users choose whether to update, which edition (`lite` or `full`) to download, and which mirror to use.
  - Downloads via Chinese mirror acceleration (`gh-proxy` -> `ghfast` -> `github`), strictly verifies SHA256
    against `SHA256SUMS.txt` plus Windows PE (`MZ`) header, and atomically replaces + relaunches the `.exe`
    via a UTF-8-BOM PowerShell helper script (safe for Chinese/Unicode paths).
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from . import __version__
from .media import refresh_system_ca_bundle, requests_proxies
from .runtime_manager import get_bundled_edition, get_shared_root

GITHUB_LATEST_RELEASE_API = "https://api.github.com/repos/Laz1do/steam-showcase-studio/releases/latest"
GITHUB_RELEASES_PAGE = "https://github.com/Laz1do/steam-showcase-studio/releases/latest"
ALLOWED_DOWNLOAD_PREFIX = "https://github.com/Laz1do/steam-showcase-studio/releases/download/"

ASSET_NAMES = {
    "lite": "SteamShowcaseStudio-win64-lite.exe",
    "full": "SteamShowcaseStudio-win64.exe",
}
CHECKSUMS_ASSET_NAME = "SHA256SUMS.txt"
MIN_EXE_BYTES = 5_000_000

DOWNLOAD_MIRRORS: List[Tuple[str, str]] = [
    ("gh-proxy", "https://gh-proxy.com/"),
    ("ghfast", "https://ghfast.top/"),
    ("github", ""),
]

_CACHE_LOCK = threading.Lock()
_CACHE_DATA: Optional[Dict[str, Any]] = None
_CACHE_TS: float = 0.0
_CACHE_TTL_SEC = 1800.0


def get_updates_dir() -> Path:
    return get_shared_root() / "updates"


def can_self_update_exe() -> bool:
    """Return True when running as a frozen Windows standalone `.exe`."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def parse_semver(tag: str) -> Optional[Tuple[int, int, int]]:
    """Parse strict `vX.Y.Z` / `X.Y.Z` release version; ignore prereleases like `-beta` or `-rc1`."""
    s = (tag or "").strip()
    if s.lower().startswith("v"):
        s = s[1:]
    if "-" in s or "+" in s:
        return None
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", s)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_newer_version(latest_tag: str, current_version: str) -> bool:
    """Return True iff `latest_tag` is a strictly higher stable semver than `current_version`."""
    latest = parse_semver(latest_tag)
    current = parse_semver(current_version)
    if latest is None or current is None:
        return False
    return latest > current


def _extract_release_assets(raw_assets: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    assets: Dict[str, Dict[str, Any]] = {}
    checksums_url: Optional[str] = None
    for item in raw_assets or []:
        name = str(item.get("name") or "").strip()
        url = str(item.get("browser_download_url") or "").strip()
        size = int(item.get("size") or 0)
        if not name or not url.startswith(ALLOWED_DOWNLOAD_PREFIX):
            continue
        if name == CHECKSUMS_ASSET_NAME:
            checksums_url = url
            continue
        for ed, expected_name in ASSET_NAMES.items():
            if name == expected_name:
                assets[ed] = {
                    "edition": ed,
                    "name": name,
                    "size_bytes": size,
                    "size_mb": round(size / 1048576, 2) if size > 0 else None,
                    "download_url": url,
                }
    return assets, checksums_url


def check_for_update(
    current_version: str = __version__,
    proxy: Optional[str] = None,
    timeout: float = 4.5,
    force: bool = False,
) -> Dict[str, Any]:
    """Query GitHub Releases latest tag with short timeout & memory cache; silently returns no-update on error."""
    global _CACHE_DATA, _CACHE_TS

    bundled_ed = get_bundled_edition()
    is_frozen = bool(getattr(sys, "frozen", False))
    can_self = can_self_update_exe()

    disabled = os.environ.get("STEAM_SHOWCASE_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes")
    if disabled and not force:
        return {
            "checked": False,
            "available": False,
            "current_version": current_version,
            "latest_version": current_version,
            "bundled_edition": bundled_ed,
            "is_frozen": is_frozen,
            "can_self_update": can_self,
            "release_url": GITHUB_RELEASES_PAGE,
            "assets": {},
            "checksums_url": None,
            "notes": "",
        }

    with _CACHE_LOCK:
        if not force and _CACHE_DATA is not None and (time.time() - _CACHE_TS) < _CACHE_TTL_SEC:
            cached = dict(_CACHE_DATA)
            cached["bundled_edition"] = bundled_ed
            cached["is_frozen"] = is_frozen
            cached["can_self_update"] = can_self
            return cached

    result: Dict[str, Any] = {
        "checked": False,
        "available": False,
        "current_version": current_version,
        "latest_version": current_version,
        "bundled_edition": bundled_ed,
        "is_frozen": is_frozen,
        "can_self_update": can_self,
        "release_url": GITHUB_RELEASES_PAGE,
        "release_name": "",
        "published_at": "",
        "notes": "",
        "assets": {},
        "checksums_url": None,
    }
    try:
        proxies = requests_proxies(proxy)
        req_headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"steam-showcase-studio/{current_version}",
        }
        try:
            resp = requests.get(
                GITHUB_LATEST_RELEASE_API,
                headers=req_headers,
                proxies=proxies,
                timeout=timeout,
            )
        except requests.exceptions.SSLError:
            if not refresh_system_ca_bundle():
                raise
            resp = requests.get(
                GITHUB_LATEST_RELEASE_API,
                headers=req_headers,
                proxies=proxies,
                timeout=timeout,
            )
        if resp.status_code == 200:
            data = resp.json()
            if not data.get("draft") and not data.get("prerelease"):
                tag = str(data.get("tag_name") or "").strip()
                url = str(data.get("html_url") or GITHUB_RELEASES_PAGE).strip()
                name = str(data.get("name") or tag).strip()
                body = str(data.get("body") or "").strip()
                if len(body) > 2200:
                    body = body[:2200].rstrip() + "\n..."
                assets, checksums_url = _extract_release_assets(data.get("assets") or [])
                newer = is_newer_version(tag, current_version)
                result = {
                    "checked": True,
                    "available": newer,
                    "current_version": current_version,
                    "latest_version": tag.lstrip("vV") or current_version,
                    "latest_tag": tag,
                    "bundled_edition": bundled_ed,
                    "is_frozen": is_frozen,
                    "can_self_update": can_self,
                    "release_url": url,
                    "release_name": name,
                    "published_at": str(data.get("published_at") or ""),
                    "notes": body,
                    "assets": assets,
                    "checksums_url": checksums_url,
                }
    except Exception:
        # Completely silent on offline, timeout, or GitHub rate limit
        pass

    with _CACHE_LOCK:
        _CACHE_DATA = dict(result)
        _CACHE_TS = time.time()
    return result


def parse_sha256sums(text: str) -> Dict[str, str]:
    """Parse standard `<64-hex>  <filename>` SHA256SUMS.txt into `{filename: sha256_lower}`."""
    out: Dict[str, str] = {}
    for line in (text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", s)
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
    return out


def _ordered_mirrors(mirror: str = "auto") -> List[Tuple[str, str]]:
    m = (mirror or "auto").strip().lower()
    if m == "auto":
        return list(DOWNLOAD_MIRRORS)
    exact = [item for item in DOWNLOAD_MIRRORS if item[0] == m]
    rest = [item for item in DOWNLOAD_MIRRORS if item[0] != m]
    return exact + rest


def _mirror_url(raw_github_url: str, prefix: str) -> str:
    if not raw_github_url.startswith(ALLOWED_DOWNLOAD_PREFIX):
        raise ValueError(f"拒绝下载非官方 Release 地址: {raw_github_url}")
    return f"{prefix}{raw_github_url}" if prefix else raw_github_url


def _fetch_expected_sha256(
    checksums_url: str,
    asset_name: str,
    mirror: str = "auto",
    proxy: Optional[str] = None,
) -> str:
    proxies = requests_proxies(proxy)
    headers = {"User-Agent": f"steam-showcase-studio/{__version__}"}
    errors: List[str] = []
    refreshed_ca = False
    for m_name, prefix in _ordered_mirrors(mirror):
        try:
            url = _mirror_url(checksums_url, prefix)
            try:
                r = requests.get(url, headers=headers, proxies=proxies, timeout=15)
            except requests.exceptions.SSLError:
                if refreshed_ca or not refresh_system_ca_bundle():
                    raise
                refreshed_ca = True
                r = requests.get(url, headers=headers, proxies=proxies, timeout=15)
            r.raise_for_status()
            sums = parse_sha256sums(r.text)
            if asset_name in sums:
                return sums[asset_name]
            errors.append(f"{m_name}: SHA256SUMS.txt 未包含 {asset_name}")
        except Exception as exc:
            errors.append(f"{m_name}: {exc}")
    raise RuntimeError("无法获取官方 SHA256SUMS.txt 校验清单：\n  - " + "\n  - ".join(errors))


def _check_dir_writable(directory: Path) -> bool:
    try:
        probe = directory / f".sss_write_test_{uuid.uuid4().hex[:8]}"
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def download_release_update(
    edition: str = "lite",
    mirror: str = "auto",
    proxy: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    release_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Download the chosen edition (`lite` or `full`) from the latest Release and verify SHA256 + PE header."""
    ed = (edition or "").strip().lower()
    if ed not in ASSET_NAMES:
        raise ValueError(f"不支持的更新版本类型: {edition}（可选: lite, full）")

    if progress_cb:
        progress_cb(3, "正在获取最新 Release 清单…")
    info = release_info if (release_info and release_info.get("assets")) else check_for_update(
        current_version=__version__, proxy=proxy, timeout=10.0, force=True
    )
    if not info.get("checked"):
        raise RuntimeError("无法连接 GitHub 获取最新版本信息，请检查网络或代理设置后重试。")

    assets = info.get("assets") or {}
    asset = assets.get(ed)
    if not asset or not asset.get("download_url"):
        raise RuntimeError(f"最新版本 {info.get('latest_tag') or ''} 中未找到 {ASSET_NAMES[ed]} 安装包。")

    asset_name = str(asset["name"])
    raw_url = str(asset["download_url"])
    checksums_url = info.get("checksums_url")
    if not checksums_url:
        raise RuntimeError("该 Release 缺少 SHA256SUMS.txt，为保证安全已中止自动下载。")

    if progress_cb:
        progress_cb(6, "正在拉取官方 SHA256 校验值…")
    expected_sha = _fetch_expected_sha256(checksums_url, asset_name, mirror=mirror, proxy=proxy)

    tag_safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(info.get("latest_tag") or info.get("latest_version") or "latest"))
    out_dir = get_updates_dir() / tag_safe
    out_dir.mkdir(parents=True, exist_ok=True)
    final_path = out_dir / asset_name
    part_path = out_dir / (asset_name + ".part")

    # Reuse already-downloaded file if SHA256 matches
    if final_path.is_file() and final_path.stat().st_size >= MIN_EXE_BYTES:
        h_exist = hashlib.sha256()
        with open(final_path, "rb") as fh:
            for blk in iter(lambda: fh.read(1048576), b""):
                h_exist.update(blk)
        if h_exist.hexdigest().lower() == expected_sha:
            if progress_cb:
                progress_cb(100, f"{asset_name} 已在本地缓存且 SHA256 校验通过")
            return _build_download_result(final_path, info, ed, expected_sha)

    proxies = requests_proxies(proxy)
    headers = {"User-Agent": f"steam-showcase-studio/{__version__}"}
    errors: List[str] = []
    refreshed_ca = False

    for m_name, prefix in _ordered_mirrors(mirror):
        dl_url = _mirror_url(raw_url, prefix)
        if progress_cb:
            progress_cb(9, f"[{m_name}] 正在下载 {asset_name}…")
        dl_ok = False
        hasher = hashlib.sha256()
        first_bytes = b""
        done = 0
        for attempt in (1, 2):
            try:
                hasher = hashlib.sha256()
                first_bytes = b""
                done = 0
                with requests.get(dl_url, headers=headers, proxies=proxies, stream=True, timeout=(10, 25)) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("Content-Length") or asset.get("size_bytes") or 0)
                    last_pct = 9
                    with open(part_path, "wb") as fh:
                        for chunk in r.iter_content(chunk_size=262144):
                            if not chunk:
                                continue
                            if len(first_bytes) < 2:
                                first_bytes += chunk[: 2 - len(first_bytes)]
                            fh.write(chunk)
                            hasher.update(chunk)
                            done += len(chunk)
                            if total > 0 and progress_cb:
                                cur = 9 + int(85 * min(1.0, done / total))
                                if cur >= last_pct + 2:
                                    last_pct = cur
                                    progress_cb(
                                        cur,
                                        f"[{m_name}] 下载 {asset_name} {done / 1048576:.1f} / {total / 1048576:.1f} MB",
                                    )
                dl_ok = True
                break
            except requests.exceptions.SSLError as ssl_exc:
                part_path.unlink(missing_ok=True)
                if attempt == 1 and not refreshed_ca and refresh_system_ca_bundle():
                    refreshed_ca = True
                    continue
                errors.append(f"{m_name}: {ssl_exc}")
                break
            except Exception as exc:
                part_path.unlink(missing_ok=True)
                errors.append(f"{m_name}: {exc}")
                break

        if not dl_ok:
            continue

        try:
            if first_bytes != b"MZ" or done < MIN_EXE_BYTES:
                part_path.unlink(missing_ok=True)
                errors.append(f"{m_name}: 返回文件不是有效的 Windows .exe（可能被镜像拦截）")
                continue

            got_sha = hasher.hexdigest().lower()
            if got_sha != expected_sha:
                part_path.unlink(missing_ok=True)
                errors.append(f"{m_name}: SHA256 校验不匹配（期望 {expected_sha[:12]}…，实际 {got_sha[:12]}…）")
                continue

            part_path.replace(final_path)
            if progress_cb:
                progress_cb(100, f"[{m_name}] {asset_name} 下载完成且 SHA256 校验通过")
            return _build_download_result(final_path, info, ed, expected_sha)
        except Exception as exc:
            part_path.unlink(missing_ok=True)
            errors.append(f"{m_name}: {exc}")

    raise RuntimeError("下载新版本失败，所有下载源均不可用：\n  - " + "\n  - ".join(errors))


def _build_download_result(final_path: Path, info: Dict[str, Any], edition: str, sha256: str) -> Dict[str, Any]:
    bundled = get_bundled_edition()
    same_ed = edition == bundled
    can_replace = False
    target_path: Optional[str] = None
    if can_self_update_exe():
        cur_exe = Path(sys.executable).resolve()
        dst = cur_exe if same_ed else (cur_exe.parent / final_path.name)
        target_path = str(dst)
        can_replace = _check_dir_writable(cur_exe.parent)

    return {
        "ok": True,
        "path": str(final_path),
        "dir": str(final_path.parent),
        "asset_name": final_path.name,
        "version": str(info.get("latest_version") or ""),
        "tag": str(info.get("latest_tag") or ""),
        "edition": edition,
        "same_edition": same_ed,
        "sha256": sha256,
        "size_mb": round(final_path.stat().st_size / 1048576, 2),
        "can_self_update": can_self_update_exe(),
        "can_replace": can_replace,
        "target_path": target_path,
    }


def _ps_quote(value: str) -> str:
    """Single-quote a string safely for PowerShell scripts."""
    return "'" + value.replace("'", "''") + "'"


def _clean_pyinstaller_env(base_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Strip PyInstaller --onefile internal env vars and `_MEI*` PATH entries before spawning the updater.

    Without stripping `_PYI_*` / `_MEIPASS2`, the newly relaunched PyInstaller `.exe` thinks it is a child
    of the dead old bootloader (whose `_MEIxxxxx` folder was just deleted) and immediately fails/hangs!
    """
    src = dict(os.environ if base_env is None else base_env)
    cleaned: Dict[str, str] = {}
    for k, v in src.items():
        ku = k.upper()
        if ku.startswith("_PYI_") or ku.startswith("_MEIPASS") or ku in ("TCL_LIBRARY", "TK_LIBRARY", "PYTHONHOME", "PYTHONPATH"):
            continue
        if ku == "PATH":
            parts = [p for p in v.split(os.pathsep) if p and "_MEI" not in Path(p).name.upper()]
            cleaned[k] = os.pathsep.join(parts)
        else:
            cleaned[k] = v
    return cleaned


def _windows_powershell_exe() -> str:
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    cand = Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(cand) if cand.is_file() else "powershell.exe"


def _build_windows_updater_ps1(
    old_pid: int,
    new_exe: Path,
    target_exe: Path,
    work_dir: Path,
    parent_pid: int = 0,
    log_path: Optional[Path] = None,
    relaunch_args: Optional[List[str]] = None,
    current_exe: Optional[Path] = None,
) -> str:
    """Generate a UTF-8 PowerShell script that waits for BOTH child + PyInstaller parent bootloader exit,
    atomically swaps the exe (with `.old.bak` rollback), clears `_PYI_*` env, and relaunches cleanly."""
    args_list = relaunch_args if relaunch_args is not None else ["--wait-port", "--no-browser"]
    ps_args = ", ".join(_ps_quote(a) for a in args_list)
    log_file = log_path if log_path is not None else (get_updates_dir() / "last_update.log")
    cur_exe_val = current_exe if current_exe is not None else target_exe
    return (
        "$ErrorActionPreference = 'Stop'\n"
        f"$oldPid = {int(old_pid)}\n"
        f"$parentPid = {int(parent_pid)}\n"
        f"$curExe = {_ps_quote(str(cur_exe_val))}\n"
        f"$newExe = {_ps_quote(str(new_exe))}\n"
        f"$targetExe = {_ps_quote(str(target_exe))}\n"
        f"$workDir = {_ps_quote(str(work_dir))}\n"
        f"$logFile = {_ps_quote(str(log_file))}\n"
        "$bakExe = $targetExe + '.old.bak'\n"
        "$stagedExe = $targetExe + '.new.tmp'\n"
        "function Write-UpdLog([string]$msg) {\n"
        "  try { Add-Content -LiteralPath $logFile -Value ((Get-Date -Format 'HH:mm:ss') + ' ' + $msg) -Encoding UTF8 } catch {}\n"
        "}\n"
        "Write-UpdLog ('Updater started: oldPid=' + $oldPid + ' parentPid=' + $parentPid + ' target=' + $targetExe)\n"
        "# Scrub any inherited PyInstaller bootloader environment variables so the new exe unpacks fresh\n"
        "Get-ChildItem Env: | Where-Object { $_.Name -like '_PYI_*' -or $_.Name -like '_MEIPASS*' } | ForEach-Object {\n"
        "  Remove-Item ('Env:' + $_.Name) -ErrorAction SilentlyContinue\n"
        "}\n"
        "if ($env:PATH) {\n"
        "  $env:PATH = (($env:PATH -split ';') | Where-Object { $_ -and ($_ -notmatch '\\\\_MEI[^\\\\]*$') }) -join ';'\n"
        "}\n"
        "# Wait for child Python process AND parent PyInstaller bootloader process to release the exe handle\n"
        "foreach ($waitId in @($oldPid, $parentPid)) {\n"
        "  if ($waitId -gt 0) {\n"
        "    try {\n"
        "      $proc = Get-Process -Id $waitId -ErrorAction SilentlyContinue\n"
        "      if ($proc) {\n"
        "        $pPath = ''\n"
        "        try { $pPath = $proc.Path } catch {}\n"
        "        if ($waitId -eq $oldPid -or ($pPath -and ($pPath -ieq $curExe -or $pPath -ieq $targetExe))) {\n"
        "          Write-UpdLog ('Waiting for PID ' + $waitId)\n"
        "          Wait-Process -Id $waitId -Timeout 30 -ErrorAction SilentlyContinue\n"
        "        }\n"
        "      }\n"
        "    } catch {}\n"
        "  }\n"
        "}\n"
        "Start-Sleep -Milliseconds 400\n"
        "# Stage copy into target folder first so final swap is an instantaneous same-volume rename\n"
        "$copyOk = $false\n"
        "try {\n"
        "  if (Test-Path -LiteralPath $stagedExe) { Remove-Item -LiteralPath $stagedExe -Force -ErrorAction SilentlyContinue }\n"
        "  Copy-Item -LiteralPath $newExe -Destination $stagedExe -Force\n"
        "  $copyOk = $true\n"
        "  Write-UpdLog 'Staged new exe into target directory'\n"
        "} catch {\n"
        "  Write-UpdLog ('Stage copy failed: ' + $_.Exception.Message)\n"
        "}\n"
        "$replaced = $false\n"
        "if ($copyOk) {\n"
        "  for ($i = 0; $i -lt 40; $i++) {\n"
        "    try {\n"
        "      if (Test-Path -LiteralPath $bakExe) { Remove-Item -LiteralPath $bakExe -Force -ErrorAction SilentlyContinue }\n"
        "      if (Test-Path -LiteralPath $targetExe) { Move-Item -LiteralPath $targetExe -Destination $bakExe -Force }\n"
        "      Move-Item -LiteralPath $stagedExe -Destination $targetExe -Force\n"
        "      if (Test-Path -LiteralPath $bakExe) { Remove-Item -LiteralPath $bakExe -Force -ErrorAction SilentlyContinue }\n"
        "      $replaced = $true\n"
        "      Write-UpdLog ('Swap succeeded on attempt ' + ($i + 1))\n"
        "      break\n"
        "    } catch {\n"
        "      Write-UpdLog ('Swap retry ' + ($i + 1) + ': ' + $_.Exception.Message)\n"
        "      if ((-not (Test-Path -LiteralPath $targetExe)) -and (Test-Path -LiteralPath $bakExe)) {\n"
        "        Move-Item -LiteralPath $bakExe -Destination $targetExe -Force -ErrorAction SilentlyContinue\n"
        "      }\n"
        "      Start-Sleep -Milliseconds 500\n"
        "    }\n"
        "  }\n"
        "}\n"
        "if ($replaced -and (Test-Path -LiteralPath $targetExe)) {\n"
        "  Write-UpdLog 'Launching updated executable'\n"
        "  try {\n"
        f"    Start-Process -FilePath $targetExe -ArgumentList @({ps_args}) -WorkingDirectory $workDir\n"
        "  } catch {\n"
        "    Write-UpdLog ('Launch failed: ' + $_.Exception.Message)\n"
        "  }\n"
        "} else {\n"
        "  Write-UpdLog 'Update swap failed; cleaning staged temp'\n"
        "  if (Test-Path -LiteralPath $stagedExe) { Remove-Item -LiteralPath $stagedExe -Force -ErrorAction SilentlyContinue }\n"
        "}\n"
        "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue\n"
    )


def launch_windows_self_update(new_exe_path: Path, target_edition: str) -> Dict[str, Any]:
    """Spawn a clean, detached PowerShell updater to swap the running `.exe` once this process exits and relaunch."""
    if not can_self_update_exe():
        raise RuntimeError("当前为源码运行模式，不支持直接替换 .exe（请使用已下载的新版 .exe 或执行 pip install -U steam-showcase-studio）。")

    src = Path(new_exe_path).resolve()
    updates_root = get_updates_dir().resolve()
    if updates_root not in src.parents or not src.is_file():
        raise RuntimeError("拒绝应用不在官方更新缓存目录内的可执行文件。")

    with open(src, "rb") as fh:
        if fh.read(2) != b"MZ":
            raise RuntimeError("新版本文件头校验失败，已中止替换。")

    cur_exe = Path(sys.executable).resolve()
    same_ed = (target_edition or "").strip().lower() == get_bundled_edition()
    target_exe = cur_exe if same_ed else (cur_exe.parent / src.name)
    if not _check_dir_writable(cur_exe.parent):
        raise RuntimeError(
            f"当前程序所在目录无写入权限（{cur_exe.parent}）。新版本已下载校验完毕，请点击「打开文件夹」手动替换。"
        )

    updates_root.mkdir(parents=True, exist_ok=True)
    log_path = updates_root / "last_update.log"
    ps1_path = Path(tempfile.gettempdir()) / f"sss_apply_update_{uuid.uuid4().hex[:10]}.ps1"
    parent_pid = os.getppid() if hasattr(os, "getppid") else 0
    ps1_text = _build_windows_updater_ps1(
        old_pid=os.getpid(),
        new_exe=src,
        target_exe=target_exe,
        work_dir=cur_exe.parent,
        parent_pid=parent_pid,
        log_path=log_path,
        current_exe=cur_exe,
    )
    # Write with UTF-8 BOM so Windows PowerShell 5.1 parses Chinese / Unicode paths losslessly
    ps1_path.write_bytes(b"\xef\xbb\xbf" + ps1_text.encode("utf-8"))

    # Use CREATE_NO_WINDOW (NOT DETACHED_PROCESS!) + DEVNULL stdio + scrubbed PyInstaller env
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [
            _windows_powershell_exe(),
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps1_path),
        ],
        cwd=str(tempfile.gettempdir()),
        env=_clean_pyinstaller_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creationflags,
    )
    return {
        "ok": True,
        "restarting": True,
        "target_exe": str(target_exe),
        "same_edition": same_ed,
        "log_path": str(log_path),
    }
