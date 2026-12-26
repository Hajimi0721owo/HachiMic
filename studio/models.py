"""Read-only model discovery and per-file reuse across Qwen Base variants."""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

from .settings import (CATALOG, CONFIG, HOME, LOCAL_PRESET, ROOT, WINDOWS, StudioError,
                       config, private_dir, runtime_path, save_json, validate_home)

MANIFEST = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
MODELS = CATALOG["models"]
APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"
CUSTOM_WHEEL_VARS = (
    "UV_INDEX", "UV_DEFAULT_INDEX", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL",
    "UV_FIND_LINKS", "UV_PYTHON_INSTALL_MIRROR", "UV_PYPI_INDEX_URL", "UV_CONFIG_FILE",
    "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS", "PIP_CONFIG_FILE",
)
CUSTOM_MODEL_VARS = ("HF_ENDPOINT", "MODELSCOPE_DOMAIN")


def active_env_vars(names):
    """Return only fixed variable names so custom URLs, tokens or paths never leak."""
    return [name for name in names if os.environ.get(name, "").strip()]


def reject_custom_wheel_sources():
    active = active_env_vars(CUSTOM_WHEEL_VARS)
    if active:
        raise StudioError(
            f"检测到自定义下载源（{', '.join(active)}），请先核对来源。未下载或修改设置。"
        )


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def compatible(path, spec, verify=False):
    return (path.is_file() and path.stat().st_size == spec["size"]
            and (not verify or digest(path) == spec["sha256"]))


def snapshot_dirs(snapshots_root, revision=None):
    if revision:
        pinned = snapshots_root / revision
        if pinned.is_dir():
            yield pinned
    yield from sorted(snapshots_root.glob("*"), reverse=True)


def modelscope_candidates(repo, revision=None):
    dashed = repo.replace("/", "--")
    escaped = repo.replace(".", "___")
    names = list(dict.fromkeys((escaped, repo)))
    raw = os.environ.get("MODELSCOPE_CACHE", "").strip()
    if raw:
        base = Path(raw).expanduser()
        snap_roots = (
            base / "models" / dashed / "snapshots",
            base / "hub" / "models" / dashed / "snapshots",
        )
        prefixes = (base / "models", base, base / "hub" / "models", base / "hub")
    else:
        ms_root = Path.home() / ".cache/modelscope"
        hub = ms_root / "hub"
        snap_roots = (
            ms_root / "models" / dashed / "snapshots",
            hub / "models" / dashed / "snapshots",
        )
        prefixes = (hub / "models", hub, ms_root / "models")
    for snap_root in snap_roots:
        yield from snapshot_dirs(snap_root, revision)
    for prefix in prefixes:
        for name in names:
            yield prefix / name


def candidates(kind, settings):
    preferred = settings.get(kind)
    if preferred:
        yield Path(preferred)
    override = os.environ.get("VOICE_ASR_DIR" if kind == "asr" else "VOICE_TTS_DIR", "").strip()
    if override:
        yield Path(override).expanduser()
    yield HOME / "models" / kind
    repo = MODELS[kind]["repo"]
    revision = MODELS[kind].get("revision")
    hf_raw = os.environ.get("HF_HOME", "").strip()
    hf = Path(hf_raw).expanduser() if hf_raw else Path.home() / ".cache/huggingface"
    hub_raw = os.environ.get("HF_HUB_CACHE", "").strip()
    hub = Path(hub_raw).expanduser() if hub_raw else hf / "hub"
    snapshots = hub / ("models--" + repo.replace("/", "--")) / "snapshots"
    yield from snapshot_dirs(snapshots, revision)
    yield from modelscope_candidates(repo, revision)


def locate(kind, settings, verify=False):
    for folder in dict.fromkeys(candidates(kind, settings)):
        if all(compatible(folder / name, spec, verify) for name, spec in MANIFEST[kind].items()):
            return folder
    return None


PRESET_SAMPLE = ROOT / "presets" / "基米-miao.wav"
PRESET_NAME = "预设音色1-哈基米"
SAMPLE_SHA256 = "18a702323eeaa94480efdf67c53ba2e4ee90afe6f30a14a64b2e31280b200aaf"
TRANSCRIPT_SHA256 = "e5b9c38b7bfb7ef277656dc6c9c843fc0d36e53b4453adbb4a11f438b22a02b3"


def preset(settings):
    """Never silently replace an explicitly configured voice with another one."""
    if settings.get("diagnostic") is True:
        return None
    sample = PRESET_SAMPLE
    if "kimi" in settings:
        if LOCAL_PRESET.exists():
            return external_preset(settings)
        # Older installations bound this exact sample before descriptors existed.
        path = settings["kimi"]
        if not isinstance(path, str) or not Path(path).is_absolute():
            return None
        sample = Path(path)
    transcript = PRESET_SAMPLE.with_suffix(".txt")
    try:
        if not sample.is_file() or sample.stat().st_size != 192044:
            return None
        if not transcript.is_file() or transcript.stat().st_size != 49:
            return None
        raw = sample.read_bytes()
        text = transcript.read_bytes()
        if (hashlib.sha256(raw).hexdigest() == SAMPLE_SHA256
                and hashlib.sha256(text).hexdigest() == TRANSCRIPT_SHA256):
            return PRESET_NAME, text.decode("utf-8").strip(), raw
    except (OSError, ValueError):
        pass
    return None


def external_preset(settings):
    """Validate a private binding against its own consent and content metadata."""
    path = settings.get("kimi")
    if not path or not isinstance(path, str):
        return None
    try:
        spec = json.loads(LOCAL_PRESET.read_text(encoding="utf-8"))
        if not isinstance(spec, dict) or spec.get("consent") is not True:
            return None
        name, text = spec["name"], spec["text"]
        if not isinstance(name, str) or not name.isprintable() or not name.strip() or len(name) > 24:
            return None
        if not isinstance(text, str) or not text.strip() or len(text) > 200:
            return None
        sample = Path(path)
        if not sample.is_absolute() or not sample.is_file():
            return None
        if not 0 < spec["size"] <= 24 * 1024 * 1024 or sample.stat().st_size != spec["size"]:
            return None
        raw = sample.read_bytes()
        if hashlib.sha256(raw).hexdigest() == spec["sha256"]:
            return name, text, raw
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return None


def inventory(kind, settings, verify):
    """Prefer a whole directory. Otherwise find reusable files, including the shared codec."""
    managed = HOME / "models" / kind
    folders = list(dict.fromkeys(candidates(kind, settings)))
    related = []
    if kind in {"tts", "tts06"}:
        other = "tts" if kind == "tts06" else "tts06"
        related = list(candidates(other, settings))
    matches = {}
    copies = {}
    folder = None
    for root in dict.fromkeys([*folders, *related]):
        good = {}
        for name, spec in MANIFEST[kind].items():
            path = root / name
            if compatible(path, spec, verify):
                good[name] = path
        if len(good) == len(MANIFEST[kind]):
            folder = root
            break
        # Managed files are already in place and take precedence over external fragments.
        for name, path in good.items():
            if name not in matches or root == managed:
                matches[name] = path
    size = sum(spec["size"] for spec in MANIFEST[kind].values())
    missing = copied = replaced = 0
    if not folder:
        for name, spec in MANIFEST[kind].items():
            target = managed / name
            if matches.get(name) == target:
                continue
            if name in matches:
                copies[name] = matches[name]
                copied += spec["size"]
            else:
                part = target.with_suffix(target.suffix + ".part")
                offset = part.stat().st_size if part.is_file() else 0
                missing += spec["size"] - (offset if offset < spec["size"] else 0)
            if target.is_file():
                replaced += target.stat().st_size
    source = "managed" if folder == managed else "external" if folder else "missing"
    model = MODELS[kind]
    info = dict(id=kind, label=model["label"], optional=kind == "asr",
                ready=folder is not None, verified=bool(folder and verify),
                source=source, total_bytes=size, download_bytes=missing, copy_bytes=copied,
                extra_disk_bytes=missing + copied, replaced_bytes=replaced,
                repo=model["repo"], revision=model["revision"])
    return info, folder, copies


def machine_info():
    if WINDOWS:
        from .windows_runtime import machine_info as windows_info
        return windows_info()
    info = dict(platform=platform.system(), arch=platform.machine(), supported=APPLE)
    if APPLE:
        for key, field in [("hw.memsize", "memory_bytes"), ("machdep.cpu.brand_string", "chip")]:
            value = subprocess.run(["/usr/sbin/sysctl", "-n", key], capture_output=True, text=True)
            if not value.returncode:
                info[field] = int(value.stdout) if key == "hw.memsize" else value.stdout.strip()
    return info


def mac_packages():
    """Estimate cold transfers unless every pinned distribution is already present."""
    runtime = runtime_path()
    site = runtime.parents[1] / "lib/python3.12/site-packages"
    ready = runtime.is_file()
    for filename in ("requirements.txt", "constraints-mac.txt"):
        for line in (ROOT / filename).read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            name, version = line.split("==")
            metadata = site / f"{name.replace('-', '_')}-{version}.dist-info" / "METADATA"
            if not metadata.is_file():
                ready = False
    return dict(ready=ready,
                package_bytes=0 if ready else CATALOG["mac"]["package_estimate_bytes"],
                reserve_bytes=0 if ready else CATALOG["mac"]["runtime_reserve_bytes"])


def option_budget(chosen, packages, tool_download=0, tool_reserve=0, *, with_asr):
    model_download = sum(item["download_bytes"] for item in chosen)
    model_disk = sum(item["extra_disk_bytes"] for item in chosen)
    return dict(
        with_asr=with_asr,
        models=[item["id"] for item in chosen],
        runtime_ready=packages["ready"],
        package_bytes=packages["package_bytes"],
        runtime_reserve_bytes=packages["reserve_bytes"],
        tool_download_bytes=tool_download,
        model_download_bytes=model_download,
        model_disk_bytes=model_disk,
        estimated_download_bytes=model_download + packages["package_bytes"] + tool_download,
        recommended_free_bytes=(
            model_disk + packages["reserve_bytes"] + CATALOG["disk_margin_bytes"] + tool_reserve
        ),
    )


def source_summary(components, missing_tools, packages_ready, profile=None):
    wheel_vars = active_env_vars(CUSTOM_WHEEL_VARS)
    model_vars = active_env_vars(CUSTOM_MODEL_VARS)
    custom_vars = [*wheel_vars, *model_vars]
    tools_meta = []
    if WINDOWS:
        uv_ready = (HOME / "tools" / "uv.exe").is_file() or bool(
            shutil.which("uv.exe") or shutil.which("uv")
        )
        if not uv_ready:
            uv_spec = CATALOG["uv"]
            tools_meta.append(dict(
                id="uv", version=uv_spec["version"], provider="PyPI",
                size_bytes=uv_spec["size"], sha256_pinned=True, included_in_estimate=False,
            ))
        if sys.version_info[:2] != (3, 12) and not packages_ready:
            tools_meta.append(dict(
                id="python", version="3.12", provider="Astral python-build-standalone",
                size_bytes=None, sha256_pinned=False, included_in_estimate=False,
            ))
        backend = CATALOG["profiles"][profile]["backend"]
        dep_files = [
            "windows/common.txt", f"windows/{backend}.txt", "windows/asr.txt",
        ]
        default_pkg = ["PyPI", "PyTorch"]
    else:
        mac_tools = CATALOG["mac"]["tools"]
        providers = {
            "python": "Astral python-build-standalone (GitHub Releases)",
            "uv": "PyPI",
        }
        for key in missing_tools:
            spec = mac_tools[key]
            tools_meta.append(dict(
                id=key, version=spec["version"], provider=providers[key],
                size_bytes=spec["size"], sha256_pinned=True, included_in_estimate=True,
            ))
        dep_files = ["requirements.txt", "constraints-mac.txt"]
        default_pkg = ["PyPI"]
    return dict(
        custom_detected=bool(custom_vars),
        review_required=bool(custom_vars),
        custom_env_vars=custom_vars,
        tools=tools_meta,
        packages=dict(
            providers=[] if wheel_vars else default_pkg,
            default_providers=default_pkg,
            files=dep_files,
            status="custom_review_required" if wheel_vars else (
                "ready" if packages_ready else "official_default"
            ),
            review_required=bool(wheel_vars),
        ),
        models=dict(
            providers=[] if model_vars else ["Hugging Face"],
            default_provider="Hugging Face",
            optional_tts_provider="ModelScope",
            asr_provider="Hugging Face",
            sha256_pinned=True,
            status="custom_review_required" if model_vars else "official_default",
            review_required=bool(model_vars),
            items=[
                dict(id=item["id"], repo=item["repo"], revision=item["revision"],
                     optional=item["optional"])
                for item in components
            ],
        ),
    )


def plan(verify=False, profile=None, with_asr=False):
    validate_home(HOME)
    settings = config()
    machine = machine_info()
    disk = HOME
    while not disk.exists():
        disk = disk.parent
    tts = "tts"
    missing = []
    tool_download = 0
    tool_reserve = 0
    if WINDOWS:
        from .windows_runtime import selection, package_plan
        profile = selection(settings, profile, machine)
        tts = CATALOG["profiles"][profile]["model"]
        speech_packages = package_plan(profile, False)
        full_packages = package_plan(profile, True)
    else:
        if profile:
            raise StudioError("仅 Windows 可指定 --profile，Mac 自动使用 MLX。")
        speech_packages = full_packages = mac_packages()
        uv_available = bool(shutil.which("uv"))
        if not runtime_path().is_file() and not os.getenv("HACHIMIC_PY312"):
            missing.append("python")
        if not uv_available:
            missing.append("uv")
        tools = CATALOG["mac"]["tools"]
        tool_download = sum(tools[key]["size"] for key in missing)
        tool_reserve = sum(tools[key]["reserve_bytes"] for key in missing)
    components = [inventory(kind, settings, verify)[0] for kind in (tts, "asr")]
    for item in components:
        item["selected"] = not item["optional"] or with_asr
    options = dict(
        speech=option_budget([components[0]], speech_packages, tool_download, tool_reserve,
                             with_asr=False),
        speech_and_dictation=option_budget(components, full_packages, tool_download, tool_reserve,
                                           with_asr=True),
    )
    active = options["speech_and_dictation" if with_asr else "speech"]
    # A size estimate must never open an external voice recording.
    external = "kimi" in settings
    bundled = not external and bool(preset(settings))
    result = dict(
        machine=machine, disk_free_bytes=shutil.disk_usage(disk).free,
        cache_verified=bool(verify), runtime=active["runtime_ready"],
        tempo=bool(shutil.which("ffmpeg")), components=components,
        kimi=bundled if not external else None,
        preset_source="external" if external else "bundled" if bundled else "missing",
        package_bytes=active["package_bytes"],
        runtime_reserve_bytes=active["runtime_reserve_bytes"],
        model_download_bytes=active["model_download_bytes"],
        model_disk_bytes=active["model_disk_bytes"],
        estimated_download_bytes=active["estimated_download_bytes"],
        recommended_free_bytes=active["recommended_free_bytes"],
        options=options,
        sources=source_summary(components, missing, active["runtime_ready"], profile),
    )
    if WINDOWS:
        result.update(profile=profile, profiles=list(CATALOG["profiles"]), preview=True)
    else:
        result.update(uv_available=uv_available, missing_tools=missing,
                      tool_download_bytes=tool_download)
    return result


def bind(kind, path):
    validate_home(HOME)
    settings = config()
    folder = Path(path).expanduser().resolve(strict=True)
    if kind == "kimi":
        if not external_preset({"kimi": str(folder)}):
            raise StudioError("请核对本地预设配置与参考音。新音色请在网页授权导入。")
    else:
        if WINDOWS and kind == "tts" and compatible(folder / "model.safetensors",
                                                    MANIFEST["tts06"]["model.safetensors"]):
            kind = "tts06"
        for name, spec in MANIFEST[kind].items():
            if not compatible(folder / name, spec, verify=True):
                raise StudioError(f"{name} 不完整或版本不匹配。没有改动源文件。")
    settings[kind] = str(folder)
    if kind == "asr" and not WINDOWS:
        settings["with_asr"] = True
    save_json(CONFIG, settings)


def download(kind, name, spec, source):
    target = HOME / "models" / kind / name
    if compatible(target, spec, True):
        return
    private_dir(target.parent)
    part = target.with_suffix(target.suffix + ".part")
    if target.is_symlink() or part.is_symlink():
        raise StudioError("模型库中的下载目标不能是符号链接。")
    offset = part.stat().st_size if part.exists() else 0
    if offset >= spec["size"]:
        offset = 0
    repo = MODELS[kind]["repo"]
    revision = MODELS[kind]["revision"]
    address = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
    if source == "modelscope" and kind in {"tts", "tts06"}:
        address = f"https://www.modelscope.cn/models/{repo}/resolve/master/{name}"
    request = Request(address, headers={"Range": f"bytes={offset}-"} if offset else {})
    with urlopen(request, timeout=90) as response:
        append = offset and response.status == 206
        if append and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
            raise StudioError("下载位置不符，请稍后重试。")
        with part.open("ab" if append else "wb") as out:
            last_percent = -1
            while block := response.read(1024 * 1024):
                if out.tell() + len(block) > spec["size"]:
                    raise StudioError(f"{name} 大小异常。")
                out.write(block)
                percent = out.tell() * 100 // spec["size"]
                if percent != last_percent:
                    print(f"\r{kind} / {name}  {percent}%  {out.tell() / 1e6:.1f} / "
                          f"{spec['size'] / 1e6:.1f} MB", file=sys.stderr, end="", flush=True)
                    last_percent = percent
    print(file=sys.stderr)
    if not compatible(part, spec, True):
        if part.stat().st_size == spec["size"]:
            part.unlink()
        raise StudioError(f"{name} 校验失败，未启用，请重新下载。")
    part.replace(target)


def install_component(kind, settings, source):
    info, folder, copies = inventory(kind, settings, verify=True)
    if folder:
        return folder
    if info["extra_disk_bytes"] + CATALOG["disk_margin_bytes"] > shutil.disk_usage(HOME).free:
        raise StudioError(f"{kind} 磁盘空间不足。")
    managed = HOME / "models" / kind
    for name, spec in MANIFEST[kind].items():
        if name not in copies:
            try:
                download(kind, name, spec, source)
            except (OSError, StudioError) as error:
                alternate = ""
                if kind != "asr" and source == "huggingface":
                    alternate = " 如需改用 ModelScope，请先确认来源，再加 --source modelscope。"
                raise StudioError(f"{kind} / {name} 下载或校验失败。检查网络与空间后重跑原命令，"
                                  f"已校验的文件会复用，未完成的文件会尝试续传。{alternate}") from error
            continue
        target = managed / name
        private_dir(target.parent)
        # A read-only cache may live on a different volume, or have symlinks disabled.
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            staged = Path(temp.name)
        try:
            shutil.copyfile(copies[name], staged)
            if not compatible(staged, spec, verify=True):
                raise StudioError(f"{name} 在复制时发生变化，请重新核验。")
            staged.replace(target)
        finally:
            staged.unlink(missing_ok=True)
    return managed


def install(chosen, source="huggingface"):
    validate_home(HOME)
    if not chosen["machine"]["supported"]:
        raise StudioError("请使用 Apple 芯片 Mac 或 Windows 11 x64，另实验支持 Windows 10 22H2 x64（19045）。")
    if (HOME / "control").exists():
        raise StudioError("工作室可能仍在运行。请先核对任务，异常退出时见 docs/deployment.md。")
    reject_custom_wheel_sources()
    if chosen["recommended_free_bytes"] > chosen["disk_free_bytes"]:
        raise StudioError("磁盘空间不足，请先检查下载计划和可复用的缓存。")
    private_dir(HOME)
    settings = config()
    fresh = not CONFIG.exists()
    selected = [item["id"] for item in chosen["components"] if item["selected"]]
    if WINDOWS:
        from .windows_runtime import prepare
        profile = chosen["profile"]
        prepare(profile, "asr" in selected)
        settings.update(profile=profile, with_asr="asr" in selected)
    else:
        if chosen["missing_tools"]:
            raise StudioError("缺少安装工具。请用 ./voice setup 查看用量，确认后再准备。")
        runtime = runtime_path()
        if not runtime.exists():
            subprocess.run(["uv", "--no-config", "venv", "--no-project", "--python",
                            os.environ["HACHIMIC_PY312"], str(runtime.parents[1])], check=True)
        subprocess.run(["uv", "--no-config", "pip", "install", "--python", str(runtime),
                        "--only-binary", ":all:", "-r", str(ROOT / "requirements.txt"),
                        "-c", str(ROOT / "constraints-mac.txt")], check=True)
        if fresh or "asr" in selected:
            settings["with_asr"] = "asr" in selected

    tts = next(kind for kind in selected if kind != "asr")
    settings[tts] = str(install_component(tts, settings, source).absolute())
    if "asr" in selected:
        try:
            settings["asr"] = str(install_component("asr", settings, source).absolute())
        except (OSError, StudioError) as error:
            # Only commit a partial selection on first setup, never replace an existing profile.
            if fresh and not CONFIG.exists():
                settings["with_asr"] = False
                save_json(CONFIG, settings)
                message = "已保存基础配音配置，可先打开工作室试用。"
            else:
                message = "保留了原配置，已校验的配音文件可复用。"
            raise StudioError(f"听写模型未就绪。{message}重跑原安装命令可继续准备听写。") from error
    if settings != config():
        save_json(CONFIG, settings)
