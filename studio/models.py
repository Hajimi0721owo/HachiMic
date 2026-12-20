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
                       config, private_dir, runtime_path, save_json)

MANIFEST = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
MODELS = CATALOG["models"]
APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def compatible(path, spec, verify=False):
    return (path.is_file() and path.stat().st_size == spec["size"]
            and (not verify or digest(path) == spec["sha256"]))


def candidates(kind, settings):
    preferred = settings.get(kind)
    if preferred:
        yield Path(preferred)
    if kind == "asr":
        override = os.getenv("VOICE_ASR_DIR")
    else:
        override = os.getenv("VOICE_TTS_DIR")
    if override:
        yield Path(override).expanduser()
    yield HOME / "models" / kind
    repo = MODELS[kind]["repo"]
    hf = Path(os.getenv("HF_HOME", Path.home() / ".cache/huggingface"))
    hub = Path(os.getenv("HF_HUB_CACHE", hf / "hub"))
    snapshots = hub / ("models--" + repo.replace("/", "--")) / "snapshots"
    yield from sorted(snapshots.glob("*"), reverse=True)
    yield Path.home() / ".cache/modelscope/hub/models" / repo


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


def plan(verify=False, profile=None, with_asr=False):
    settings = config()
    machine = machine_info()
    disk = HOME
    while not disk.exists():
        disk = disk.parent
    tts = "tts"
    packages = dict(ready=runtime_path().is_file()) if not WINDOWS else {}
    if WINDOWS:
        from .windows_runtime import selection, package_plan
        profile = selection(settings, profile, machine)
        tts = CATALOG["profiles"][profile]["model"]
        packages = package_plan(profile, with_asr)
    elif profile:
        raise StudioError("仅 Windows 可指定 --profile，Mac 自动使用 MLX。")
    components = [inventory(kind, settings, verify)[0] for kind in (tts, "asr")]
    for item in components:
        item["selected"] = not item["optional"] or with_asr
    selected = [item for item in components if item["selected"]]
    result = dict(machine=machine, disk_free_bytes=shutil.disk_usage(disk).free,
                  runtime=packages["ready"], tempo=bool(shutil.which("ffmpeg")),
                  components=components, kimi=bool(preset(settings)),
                  model_download_bytes=sum(c["download_bytes"] for c in selected),
                  model_disk_bytes=sum(c["extra_disk_bytes"] for c in selected))
    if WINDOWS:
        result.update(profile=profile, profiles=list(CATALOG["profiles"]), preview=True,
                      package_bytes=packages["package_bytes"], runtime_reserve_bytes=packages["reserve_bytes"])
    return result


def bind(kind, path):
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
            while block := response.read(1024 * 1024):
                if out.tell() + len(block) > spec["size"]:
                    raise StudioError(f"{name} 大小异常。")
                out.write(block)
                print(f"\r{kind} / {name}  {out.tell() / spec['size']:.0%}", file=sys.stderr, end="")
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
    if info["extra_disk_bytes"] + 256_000_000 > shutil.disk_usage(HOME).free:
        raise StudioError(f"{kind} 磁盘空间不足。")
    managed = HOME / "models" / kind
    for name, spec in MANIFEST[kind].items():
        if name not in copies:
            download(kind, name, spec, source)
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
    if not chosen["machine"]["supported"]:
        raise StudioError("请使用 Apple 芯片 Mac 或 Windows 11 x64。")
    private_dir(HOME)
    settings = config()
    selected = [item["id"] for item in chosen["components"] if item["selected"]]
    if WINDOWS:
        from .windows_runtime import prepare
        if (HOME / "control").exists():
            raise StudioError("本地工作室可能仍在运行。请核对任务，停止服务后再安装。")
        if chosen["model_disk_bytes"] + chosen["runtime_reserve_bytes"] > shutil.disk_usage(HOME).free:
            raise StudioError("磁盘空间不足，请释放空间或选择已缓存的较小方案。")
        profile = chosen["profile"]
        prepare(profile, "asr" in selected)
        settings.update(profile=profile, with_asr="asr" in selected)
    else:
        if not shutil.which("uv"):
            raise StudioError("请先安装 uv，再执行安装命令。")
        runtime = runtime_path()
        if not runtime.exists():
            subprocess.run(["uv", "venv", "--python", "3.12", str(runtime.parents[1])], check=True)
        subprocess.run(["uv", "pip", "install", "--python", str(runtime), "-r",
                        str(ROOT / "requirements.txt")], check=True)
    for kind in selected:
        folder = install_component(kind, settings, source)
        if WINDOWS or folder == HOME / "models" / kind:
            settings[kind] = str(folder.resolve())
    # An unsuccessful download or device check must leave the old selection intact.
    if settings != config():
        save_json(CONFIG, settings)
