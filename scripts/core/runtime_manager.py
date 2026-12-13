"""In-app runtime & component manager for Steam Showcase Studio.

Enables the ultra-slim Lite Windows executable (< 40 MB) — and any source installation —
to download and hot-load optional/heavy runtime components directly inside the app with
automatic Chinese mirror acceleration (Aliyun -> Tsinghua -> Official PyPI / HF-Mirror)
and SHA256/MD5 verification:

  - `ffmpeg`      (~39 MB): extracts `ffmpeg.exe` into `~/.steam-showcase/bin/`
  - `playwright`  (~35 MB): installs `playwright` (+ `greenlet` / `pyee`) into `~/.steam-showcase/runtime/pyXY/`
  - `onnxruntime` (~16 MB): installs `onnxruntime` (+ pure-Python deps) into `~/.steam-showcase/runtime/pyXY/`
  - `ai_cutout`  (~176 MB): downloads `isnet-anime.onnx` into `~/.steam-showcase/models/`
  - `ai_upscale`  (~2.4 MB): downloads `realesr-animevideov3.onnx` into `~/.steam-showcase/models/`
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urldefrag

PYPI_MIRRORS: List[Tuple[str, str]] = [
    ("aliyun", "https://mirrors.aliyun.com/pypi/simple/"),
    ("tsinghua", "https://pypi.tuna.tsinghua.edu.cn/simple/"),
    ("pypi", "https://pypi.org/simple/"),
]

COMPONENT_IDS = ("ffmpeg", "playwright", "onnxruntime", "ai_cutout", "ai_upscale")

_DLL_HANDLES: List[Any] = []
_RUNTIME_LOCK = threading.Lock()


def get_shared_root() -> Path:
    """Return user-shared cache root `~/.steam-showcase` (honors USERPROFILE/HOME overrides)."""
    return Path.home() / ".steam-showcase"


def get_bin_dir() -> Path:
    return get_shared_root() / "bin"


def get_runtime_dir() -> Path:
    py_tag = f"py{sys.version_info.major}{sys.version_info.minor}"
    return get_shared_root() / "runtime" / py_tag


def _app_root() -> Path:
    return (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[2]
    )


def get_bundled_edition() -> str:
    """Return the edition of the running binary (`full` or `lite`), unaffected by runtime downloads."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and (Path(meipass) / "onnxruntime").exists():
            return "full"
        exe_low = Path(sys.executable).name.lower()
        if "lite" in exe_low:
            return "lite"
        return "lite"
    from .ai_cutout import is_onnxruntime_available

    return "full" if is_onnxruntime_available() else "lite"


def ensure_runtime_paths() -> Path:
    """Add `~/.steam-showcase/runtime/pyXY` to `sys.path` and register Windows DLL dirs if present."""
    rt_dir = get_runtime_dir()
    with _RUNTIME_LOCK:
        if rt_dir.exists():
            rt_str = str(rt_dir)
            if rt_str not in sys.path:
                sys.path.insert(0, rt_str)
                importlib.invalidate_caches()
            if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
                capi_dir = rt_dir / "onnxruntime" / "capi"
                if capi_dir.is_dir():
                    try:
                        _DLL_HANDLES.append(os.add_dll_directory(str(capi_dir)))
                    except OSError:
                        pass
    return rt_dir


def find_downloaded_ffmpeg() -> Optional[Path]:
    """Locate ffmpeg in `<app>/bin/` or `~/.steam-showcase/bin/`."""
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for cand in (_app_root() / "bin" / exe_name, get_bin_dir() / exe_name):
        if cand.is_file() and cand.stat().st_size > 1_000_000:
            return cand
    return None


def _is_inside_runtime(module_name: str) -> bool:
    try:
        spec = importlib.util.find_spec(module_name)
        if not spec or not spec.origin:
            return False
        origin = Path(spec.origin).resolve()
        rt_dir = get_runtime_dir().resolve()
        return origin == rt_dir or rt_dir in origin.parents
    except Exception:
        return False


def is_playwright_available() -> bool:
    """Return True if `playwright.sync_api` and its Node driver executable are ready."""
    ensure_runtime_paths()
    try:
        spec = importlib.util.find_spec("playwright")
        if not spec or not spec.origin:
            return False
        if importlib.util.find_spec("greenlet") is None:
            return False
        pw_root = Path(spec.origin).resolve().parent
        node_name = "node.exe" if sys.platform == "win32" else "node"
        if os.getenv("PLAYWRIGHT_NODEJS_PATH"):
            return True
        return (pw_root / "driver" / node_name).is_file()
    except Exception:
        return False


def get_component_status(comp_id: str) -> Dict[str, Any]:
    """Return live installation status for one component."""
    ensure_runtime_paths()
    if comp_id == "ffmpeg":
        dl = find_downloaded_ffmpeg()
        if dl:
            return {
                "id": "ffmpeg",
                "installed": True,
                "source": "downloaded",
                "path": str(dl),
                "download_mb": 39,
                "required_for": "video_gif",
            }
        on_path = shutil.which("ffmpeg")
        if on_path:
            return {
                "id": "ffmpeg",
                "installed": True,
                "source": "system",
                "path": on_path,
                "download_mb": 39,
                "required_for": "video_gif",
            }
        try:
            import imageio_ffmpeg  # type: ignore

            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).is_file():
                return {
                    "id": "ffmpeg",
                    "installed": True,
                    "source": "bundled",
                    "path": exe,
                    "download_mb": 39,
                    "required_for": "video_gif",
                }
        except Exception:
            pass
        return {
            "id": "ffmpeg",
            "installed": False,
            "source": "missing",
            "path": None,
            "download_mb": 39,
            "required_for": "video_gif",
        }

    if comp_id == "playwright":
        ok = is_playwright_available()
        src = "missing"
        path_str = None
        if ok:
            spec = importlib.util.find_spec("playwright")
            path_str = str(Path(spec.origin).parent) if (spec and spec.origin) else None
            src = "downloaded" if _is_inside_runtime("playwright") else "bundled"
        return {
            "id": "playwright",
            "installed": ok,
            "source": src,
            "path": path_str,
            "download_mb": 36,
            "required_for": "steam_upload",
        }

    if comp_id == "onnxruntime":
        from .ai_cutout import is_onnxruntime_available

        ok = is_onnxruntime_available()
        src = "missing"
        path_str = None
        if ok:
            spec = importlib.util.find_spec("onnxruntime")
            path_str = str(Path(spec.origin).parent) if (spec and spec.origin) else None
            src = "downloaded" if _is_inside_runtime("onnxruntime") else "bundled"
        return {
            "id": "onnxruntime",
            "installed": ok,
            "source": src,
            "path": path_str,
            "download_mb": 16,
            "required_for": "ai_engine",
        }

    if comp_id == "ai_cutout":
        from .ai_cutout import find_existing_model

        p = find_existing_model()
        return {
            "id": "ai_cutout",
            "installed": p is not None,
            "source": "downloaded" if p is not None else "missing",
            "path": str(p) if p else None,
            "download_mb": 176,
            "required_for": "ai_cutout",
        }

    if comp_id == "ai_upscale":
        from .upscaler import find_existing_sr_model

        p = find_existing_sr_model()
        return {
            "id": "ai_upscale",
            "installed": p is not None,
            "source": "downloaded" if p is not None else "missing",
            "path": str(p) if p else None,
            "download_mb": 2.4,
            "required_for": "ai_upscale",
        }

    raise ValueError(f"Unknown component id: {comp_id}")


def get_all_components_status() -> List[Dict[str, Any]]:
    return [get_component_status(cid) for cid in COMPONENT_IDS]


def _ordered_pypi_mirrors(mirror: str = "auto") -> List[Tuple[str, str]]:
    m = (mirror or "auto").strip().lower()
    if m == "auto":
        return list(PYPI_MIRRORS)
    exact = [item for item in PYPI_MIRRORS if item[0] == m]
    rest = [item for item in PYPI_MIRRORS if item[0] != m]
    return exact + rest


class _SimpleLinkParser(HTMLParser):
    """PEP 503 Simple Repository HTML link extractor (skips data-yanked links)."""

    def __init__(self) -> None:
        super().__init__()
        self.links: List[Tuple[str, str]] = []
        self._href: Optional[str] = None
        self._yanked: bool = False
        self._buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag.lower() != "a":
            return
        attr_map = {k.lower(): v for k, v in attrs}
        self._href = attr_map.get("href")
        self._yanked = "data-yanked" in attr_map
        self._buf = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._href is not None:
            text = "".join(self._buf).strip()
            if not self._yanked and text:
                self.links.append((self._href, text))
            self._href = None
            self._yanked = False
            self._buf = []


_PRE_RE = re.compile(r"(a|b|rc|alpha|beta|dev)\d*", re.IGNORECASE)


def _parse_stable_version(ver_str: str) -> Optional[Tuple[int, ...]]:
    """Parse stable numeric PEP 440 version tuple; return None for pre-releases (a/b/rc/dev)."""
    v = ver_str.strip()
    if _PRE_RE.search(v):
        return None
    # Strip optional `.postN` cleanly into an extra numeric component
    post_num = 0
    post_m = re.search(r"\.post(\d+)$", v, re.IGNORECASE)
    if post_m:
        post_num = int(post_m.group(1))
        v = v[: post_m.start()]
    parts = v.split(".")
    if not parts or not all(p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    while len(nums) < 4:
        nums.append(0)
    nums.append(post_num)
    return tuple(nums)


def _platform_wheel_tags() -> List[str]:
    """Return acceptable wheel platform tags for the current OS & CPU architecture."""
    mach = platform.machine().lower()
    if sys.platform == "win32":
        if "arm" in mach or "aarch64" in mach:
            return ["win_arm64", "any"]
        return ["win_amd64", "any"] if sys.maxsize > 2**32 else ["win32", "any"]
    if sys.platform == "darwin":
        return ["arm64", "universal2", "any"] if "arm" in mach else ["x86_64", "universal2", "any"]
    return ["manylinux", "linux_x86_64", "any"]


def _wheel_compatibility_score(filename: str, py_major: int, py_minor: int) -> Optional[int]:
    """Return positive compatibility score if wheel matches current Python & OS, else None."""
    if not filename.endswith(".whl"):
        return None
    stem = filename[:-4]
    parts = stem.split("-")
    if len(parts) < 5:
        return None
    py_tag, abi_tag, plat_tag = parts[-3], parts[-2], parts[-1]
    cp_exact = f"cp{py_major}{py_minor}"

    # Check platform tag
    plat_ok = False
    plat_score = 0
    for idx, want in enumerate(_platform_wheel_tags()):
        if plat_tag == want or (want == "manylinux" and want in plat_tag) or (
            sys.platform == "darwin" and want in plat_tag
        ):
            plat_ok = True
            plat_score = 10 - idx
            break
    if not plat_ok:
        return None

    # Check Python + ABI tags (wheel tags may be dot-separated, e.g. py2.py3)
    py_tokens = py_tag.split(".")
    abi_tokens = abi_tag.split(".")

    if cp_exact in py_tokens and cp_exact in abi_tokens:
        return 100 + plat_score
    if "abi3" in abi_tokens:
        # Ensure abi3 wheel is built for <= current Python minor version
        for tok in py_tokens:
            m = re.fullmatch(r"cp(\d)(\d+)", tok)
            if m and int(m.group(1)) == py_major and int(m.group(2)) <= py_minor:
                return 80 + plat_score
    if ("py3" in py_tokens or cp_exact in py_tokens) and "none" in abi_tokens:
        return 60 + plat_score
    return None


def _select_best_wheel(
    links: List[Tuple[str, str]],
    base_url: str,
    py_major: Optional[int] = None,
    py_minor: Optional[int] = None,
    version_constraint: Optional[Callable[[Tuple[int, ...]], bool]] = None,
) -> Optional[Tuple[str, str, Optional[str]]]:
    """Pick the highest stable compatible wheel: returns `(download_url, filename, sha256_or_none)`."""
    maj = sys.version_info.major if py_major is None else py_major
    mn = sys.version_info.minor if py_minor is None else py_minor
    best_key: Optional[Tuple[Tuple[int, ...], int]] = None
    best_val: Optional[Tuple[str, str, Optional[str]]] = None

    for href, filename in links:
        score = _wheel_compatibility_score(filename, maj, mn)
        if score is None:
            continue
        parts = filename[:-4].split("-")
        ver = _parse_stable_version(parts[1])
        if ver is None:
            continue
        if version_constraint and not version_constraint(ver):
            continue
        key = (ver, score)
        if best_key is None or key > best_key:
            full_url = urljoin(base_url, href)
            clean_url, frag = urldefrag(full_url)
            sha256 = None
            if frag.lower().startswith("sha256="):
                cand = frag.split("=", 1)[1].strip().lower()
                if re.fullmatch(r"[0-9a-f]{64}", cand):
                    sha256 = cand
            best_key = key
            best_val = (clean_url, filename, sha256)
    return best_val


def _parse_version_constraint(spec_str: str) -> Optional[Callable[[Tuple[int, ...]], bool]]:
    """Parse simple PEP 440 comparator clauses like `>=3.1.1,<4.0.0`."""
    clauses = [c.strip() for c in spec_str.split(",") if c.strip()]
    checks: List[Tuple[str, Tuple[int, ...]]] = []
    for cl in clauses:
        m = re.fullmatch(r"(>=|<=|==|!=|>|<)\s*([0-9]+(?:\.[0-9]+)*)", cl)
        if not m:
            continue
        op, raw_v = m.group(1), m.group(2)
        vt = _parse_stable_version(raw_v)
        if vt is not None:
            checks.append((op, vt))
    if not checks:
        return None

    def _ok(ver: Tuple[int, ...]) -> bool:
        for op, target in checks:
            if op == ">=" and not (ver >= target):
                return False
            if op == "<=" and not (ver <= target):
                return False
            if op == ">" and not (ver > target):
                return False
            if op == "<" and not (ver < target):
                return False
            if op == "==" and not (ver == target):
                return False
            if op == "!=" and not (ver != target):
                return False
        return True

    return _ok


def _download_wheel(
    pkg_name: str,
    dst_dir: Path,
    mirror: str = "auto",
    proxy: Optional[str] = None,
    version_constraint: Optional[Callable[[Tuple[int, ...]], bool]] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_range: Tuple[int, int] = (5, 85),
) -> Path:
    """Resolve and download the best matching wheel for `pkg_name` with mirror fallback + SHA256 check."""
    import requests  # type: ignore

    from .media import requests_proxies

    norm_pkg = re.sub(r"[-_.]+", "-", pkg_name).lower()
    proxies = requests_proxies(proxy)
    headers = {"User-Agent": "steam-showcase-studio"}
    errors: List[str] = []
    p_start, p_end = pct_range

    for m_name, m_root in _ordered_pypi_mirrors(mirror):
        index_url = urljoin(m_root, f"{norm_pkg}/")
        if progress_cb:
            progress_cb(p_start, f"[{m_name}] 正在查询 {pkg_name} 适配版本…")
        try:
            r = requests.get(index_url, headers=headers, proxies=proxies, timeout=15)
            r.raise_for_status()
            parser = _SimpleLinkParser()
            parser.feed(r.text)
            picked = _select_best_wheel(parser.links, r.url, version_constraint=version_constraint)
            if not picked:
                errors.append(f"{m_name}: 未找到匹配当前 Python/系统的 {pkg_name} wheel")
                continue

            whl_url, whl_name, expected_sha = picked
            whl_path = dst_dir / whl_name
            part_path = dst_dir / (whl_name + ".part")

            if progress_cb:
                progress_cb(p_start + 3, f"[{m_name}] 正在下载 {whl_name}…")

            hasher = hashlib.sha256()
            with requests.get(whl_url, headers=headers, proxies=proxies, stream=True, timeout=(15, 60)) as dl:
                dl.raise_for_status()
                total = int(dl.headers.get("Content-Length") or 0)
                done = 0
                last_pct = p_start + 3
                with open(part_path, "wb") as fh:
                    for chunk in dl.iter_content(chunk_size=131072):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        hasher.update(chunk)
                        done += len(chunk)
                        if total > 0 and progress_cb:
                            cur = p_start + 3 + int((p_end - p_start - 3) * min(1.0, done / total))
                            if cur >= last_pct + 2:
                                last_pct = cur
                                mb_done = done / 1048576
                                mb_tot = total / 1048576
                                progress_cb(cur, f"[{m_name}] 下载 {pkg_name} {mb_done:.1f} / {mb_tot:.1f} MB")

            if expected_sha and hasher.hexdigest().lower() != expected_sha:
                part_path.unlink(missing_ok=True)
                errors.append(f"{m_name}: {whl_name} SHA256 校验失败")
                continue

            part_path.replace(whl_path)
            if progress_cb:
                progress_cb(p_end, f"[{m_name}] {whl_name} 校验通过")
            return whl_path
        except Exception as exc:
            errors.append(f"{m_name}: {exc}")

    raise RuntimeError(f"下载组件 {pkg_name} 失败，所有镜像源均不可用：\n  - " + "\n  - ".join(errors))


def _extract_wheel_safe(whl_path: Path, target_dir: Path) -> List[str]:
    """Extract a `.whl` archive safely into `target_dir` (blocks Zip-Slip path traversal) and return Requires-Dist."""
    target_dir.mkdir(parents=True, exist_ok=True)
    target_resolved = target_dir.resolve()
    requires_dist: List[str] = []

    with zipfile.ZipFile(whl_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = Path(info.filename)
            if rel.is_absolute() or ".." in rel.parts:
                raise RuntimeError(f"不安全的压缩包路径: {info.filename}")
            # Read METADATA for transitive pure-Python / runtime requirements
            if len(rel.parts) == 2 and rel.parts[0].endswith(".dist-info") and rel.parts[1] == "METADATA":
                meta_text = zf.read(info).decode("utf-8", errors="replace")
                for line in meta_text.splitlines():
                    if line.startswith("Requires-Dist:"):
                        requires_dist.append(line.split(":", 1)[1].strip())
            # Skip *.data/scripts or dist-info bloat? Keep dist-info so importlib.metadata works cleanly!
            dest = (target_resolved / rel).resolve()
            if dest != target_resolved and target_resolved not in dest.parents:
                raise RuntimeError(f"压缩包路径越界: {info.filename}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
    return requires_dist


def _eval_python_version_marker(marker: str) -> bool:
    """Evaluate simple `python_version <op> "X.Y"` environment markers; return True if satisfied or absent."""
    cur = (sys.version_info.major, sys.version_info.minor)
    for op, raw in re.findall(r'python_version\s*(>=|<=|==|!=|>|<)\s*["\']([0-9]+(?:\.[0-9]+)*)["\']', marker):
        parts = [int(x) for x in raw.split(".")[:2]]
        while len(parts) < 2:
            parts.append(0)
        target = (parts[0], parts[1])
        if op == ">=" and not (cur >= target):
            return False
        if op == "<=" and not (cur <= target):
            return False
        if op == ">" and not (cur > target):
            return False
        if op == "<" and not (cur < target):
            return False
        if op == "==" and not (cur == target):
            return False
        if op == "!=" and not (cur != target):
            return False
    return True


def _parse_required_deps(requires_dist: List[str], skip: set[str]) -> List[Tuple[str, Optional[Callable[[Tuple[int, ...]], bool]]]]:
    """Extract non-extra runtime dependencies from wheel Requires-Dist lines."""
    deps: List[Tuple[str, Optional[Callable[[Tuple[int, ...]], bool]]]] = []
    seen = set(skip)
    for raw in requires_dist:
        # Split environment marker
        if ";" in raw:
            req_part, marker = raw.split(";", 1)
            if "extra" in marker.lower():
                continue
            if not _eval_python_version_marker(marker):
                continue
            if "sys_platform" in marker and sys.platform not in marker:
                continue
            if "platform_system" in marker:
                if "windows" in marker.lower() and sys.platform != "win32":
                    continue
                if "linux" in marker.lower() and sys.platform != "linux":
                    continue
                if "darwin" in marker.lower() and sys.platform != "darwin":
                    continue
        else:
            req_part = raw
        m = re.match(r"^\s*([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*(?:\(([^)]+)\)|(.*))?$", req_part.strip())
        if not m:
            continue
        name = re.sub(r"[-_.]+", "-", m.group(1)).lower()
        if name in seen:
            continue
        seen.add(name)
        spec_str = (m.group(2) or m.group(3) or "").strip()
        deps.append((name, _parse_version_constraint(spec_str) if spec_str else None))
    return deps


def _install_ffmpeg(
    mirror: str = "auto",
    proxy: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    bin_dir = get_bin_dir()
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / exe_name

    with tempfile.TemporaryDirectory(prefix="sss_ffmpeg_") as tmp:
        whl = _download_wheel("imageio-ffmpeg", Path(tmp), mirror=mirror, proxy=proxy, progress_cb=progress_cb, pct_range=(5, 82))
        if progress_cb:
            progress_cb(86, "正在解压 FFmpeg 可执行文件…")
        extracted = False
        tmp_exe = bin_dir / (exe_name + ".part")
        with zipfile.ZipFile(whl, "r") as zf:
            for info in zf.infolist():
                low = info.filename.lower()
                if "imageio_ffmpeg/binaries/ffmpeg" in low and (low.endswith(".exe") or sys.platform != "win32"):
                    with zf.open(info, "r") as src, open(tmp_exe, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    extracted = True
                    break
        if not extracted or not tmp_exe.is_file() or tmp_exe.stat().st_size < 1_000_000:
            tmp_exe.unlink(missing_ok=True)
            raise RuntimeError("未在 imageio-ffmpeg 安装包中找到可用的 FFmpeg 二进制文件")
        if sys.platform != "win32":
            tmp_exe.chmod(0o755)
        tmp_exe.replace(target)

    if progress_cb:
        progress_cb(94, "正在校验 FFmpeg 运行状态…")
    proc = subprocess.run([str(target), "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg 校验失败: {proc.stderr[:240]}")
    if progress_cb:
        progress_cb(100, "FFmpeg 安装完成")
    return get_component_status("ffmpeg")


def _install_runtime_pkg(
    comp_id: str,
    root_pkg: str,
    verify_fn: Callable[[], None],
    mirror: str = "auto",
    proxy: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    rt_dir = get_runtime_dir()
    rt_dir.mkdir(parents=True, exist_ok=True)
    already_bundled = {"numpy", "pillow", "requests", "urllib3", "certifi", "charset-normalizer", "idna"}

    with tempfile.TemporaryDirectory(prefix=f"sss_{comp_id}_") as tmp:
        tmp_p = Path(tmp)
        whl = _download_wheel(root_pkg, tmp_p, mirror=mirror, proxy=proxy, progress_cb=progress_cb, pct_range=(5, 65))
        if progress_cb:
            progress_cb(68, f"正在解压 {root_pkg}…")
        reqs = _extract_wheel_safe(whl, rt_dir)
        visited = set(already_bundled) | {root_pkg}
        queue = _parse_required_deps(reqs, skip=visited)
        installed_count = 0
        max_deps = 12
        while queue and installed_count < max_deps:
            dep_name, dep_ver_fn = queue.pop(0)
            if dep_name in visited:
                continue
            visited.add(dep_name)
            mod_name = dep_name.replace("-", "_")
            if importlib.util.find_spec(mod_name) is not None:
                continue
            p0 = min(88, 70 + installed_count * 4)
            p1 = min(92, p0 + 4)
            dep_whl = _download_wheel(
                dep_name,
                tmp_p,
                mirror=mirror,
                proxy=proxy,
                version_constraint=dep_ver_fn,
                progress_cb=progress_cb,
                pct_range=(p0, p1),
            )
            sub_reqs = _extract_wheel_safe(dep_whl, rt_dir)
            installed_count += 1
            for sub_dep in _parse_required_deps(sub_reqs, skip=visited):
                queue.append(sub_dep)

    ensure_runtime_paths()
    importlib.invalidate_caches()
    if progress_cb:
        progress_cb(94, f"正在验证 {root_pkg} 加载…")
    verify_fn()
    if progress_cb:
        progress_cb(100, f"{root_pkg} 安装完成")
    return get_component_status(comp_id)


def install_component(
    comp_id: str,
    mirror: str = "auto",
    proxy: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Download, verify, install, and hot-load a runtime or AI model component inside the app."""
    cid = (comp_id or "").strip().lower()
    if cid not in COMPONENT_IDS:
        raise ValueError(f"不支持的组件: {comp_id}（可选: {', '.join(COMPONENT_IDS)}）")

    if cid == "ffmpeg":
        return _install_ffmpeg(mirror=mirror, proxy=proxy, progress_cb=progress_cb)

    if cid == "playwright":
        def _verify_pw() -> None:
            from playwright.sync_api import sync_playwright  # type: ignore  # noqa: F401
            if not is_playwright_available():
                raise RuntimeError("Playwright 驱动节点缺失，请重试安装")

        return _install_runtime_pkg(
            "playwright",
            "playwright",
            _verify_pw,
            mirror=mirror,
            proxy=proxy,
            progress_cb=progress_cb,
        )

    if cid == "onnxruntime":
        def _verify_ort() -> None:
            import onnxruntime as ort  # type: ignore

            if not hasattr(ort, "InferenceSession"):
                raise RuntimeError("ONNX Runtime 加载不完整")

        return _install_runtime_pkg(
            "onnxruntime",
            "onnxruntime",
            _verify_ort,
            mirror=mirror,
            proxy=proxy,
            progress_cb=progress_cb,
        )

    if cid == "ai_cutout":
        from .ai_cutout import ensure_model, is_onnxruntime_available

        if not is_onnxruntime_available():
            if progress_cb:
                progress_cb(2, "先自动安装 AI 推理引擎（ONNX Runtime ~16 MB）…")
            install_component(
                "onnxruntime",
                mirror=mirror,
                proxy=proxy,
                progress_cb=(lambda p, m: progress_cb(int(p * 0.3), m)) if progress_cb else None,
            )
        if progress_cb:
            progress_cb(35, "正在下载 AI 动漫抠图模型 isnet-anime.onnx (~176 MB)…")
        ensure_model(allow_download=True, mirror="auto", proxy=proxy)
        if progress_cb:
            progress_cb(100, "AI 动漫抠图模型安装完成")
        return get_component_status("ai_cutout")

    if cid == "ai_upscale":
        from .ai_cutout import is_onnxruntime_available
        from .upscaler import ensure_sr_model

        if not is_onnxruntime_available():
            if progress_cb:
                progress_cb(2, "先自动安装 AI 推理引擎（ONNX Runtime ~16 MB）…")
            install_component(
                "onnxruntime",
                mirror=mirror,
                proxy=proxy,
                progress_cb=(lambda p, m: progress_cb(int(p * 0.65), m)) if progress_cb else None,
            )
        if progress_cb:
            progress_cb(70, "正在下载 2× AI 动漫超分模型 (~2.4 MB)…")
        ensure_sr_model(allow_download=True, mirror="auto", proxy=proxy)
        if progress_cb:
            progress_cb(100, "2× AI 动漫超分模型安装完成")
        return get_component_status("ai_upscale")

    raise ValueError(f"Unsupported component: {comp_id}")
