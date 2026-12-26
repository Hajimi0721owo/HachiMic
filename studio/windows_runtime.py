"""Windows hardware hints, isolated environments and a weight-free dependency probe."""
import ctypes
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys

from .settings import CATALOG, HOME, ROOT, StudioError, private_dir, runtime_path, save_json

PROFILES = CATALOG["profiles"]
LOCKS = ROOT / "windows"


def supported_windows(arch, build):
    return arch in {"AMD64", "X86_64"} and (build == 19045 or build >= 22000)


def windows_version():
    arch = os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine()
    return arch.upper(), sys.getwindowsversion().build


def require_windows():
    if not supported_windows(*windows_version()):
        raise StudioError("请使用 Windows 11 x64 或 Windows 10 22H2 x64（19045，实验兼容）。")


def machine_info():
    arch, build = windows_version()
    supported = supported_windows(arch, build)
    result = dict(platform="Windows", arch=arch, build=build,
                  supported=supported, experimental=supported and build == 19045,
                  recommended="cpu-06", gpu=None)
    # MEMORYSTATUSEX begins with two DWORDs followed by seven 64-bit counters.
    memory = (ctypes.c_uint64 * 8)()
    memory[0] = ctypes.sizeof(memory)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        result["memory_bytes"] = memory[1]
    executable = shutil.which("nvidia-smi.exe")
    if not executable:
        return result
    try:
        probe = subprocess.run(
            [executable, "--query-gpu=driver_version,memory.total,memory.free",
             "--format=csv,noheader,nounits", "--id=0"],
            capture_output=True, check=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        driver, total, free = probe.stdout.decode("ascii").strip().split(",")
        result["gpu"] = dict(driver=driver.strip(), total_mib=int(total), free_mib=int(free))
        if not result["experimental"]:
            result["recommended"] = "cuda-17" if int(total) >= 7500 else "cuda-06"
    except (OSError, subprocess.SubprocessError, ValueError):
        pass  # Unknown driver availability is not a CUDA test. Allow an explicit selection.
    return result


def selection(settings, requested, machine):
    profile = requested or settings.get("profile") or machine["recommended"]
    if profile not in PROFILES:
        raise StudioError("请选择 cpu-06、cuda-17 或 cuda-06。")
    return profile


def requirements(profile, asr):
    parts = ["common", PROFILES[profile]["backend"]]
    if asr:
        parts.append("asr")
    return [LOCKS / (part + ".txt") for part in parts]


def package_plan(profile, asr):
    executable = runtime_path(profile)
    marker = executable.parents[1] / "installed.json"
    installed = {}
    if executable.is_file() and marker.is_file():
        try:
            installed = json.loads(marker.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    if not isinstance(installed, dict):
        installed = {}
    signatures = {path.stem: hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in requirements(profile, asr)}
    missing = [key for key, value in signatures.items() if installed.get(key) != value]
    sizes = CATALOG["package_bytes"]
    # This is a compressed package budget. uv's shared cache may reduce the actual transfer.
    budget = sum(sizes[key] for key in missing)
    reserve = CATALOG["windows_runtime"]
    space = budget * reserve["package_multiplier"] + reserve["base_bytes"] if missing else 0
    return dict(ready=not missing, package_bytes=budget, signatures=signatures, reserve_bytes=space)


def check_device(profile, asr):
    executable = runtime_path(profile)
    if not executable.is_file():
        return dict(state="not_installed")
    command = [str(executable), "-I", "-B", "-X", "utf8", str(LOCKS / "probe.py"),
               PROFILES[profile]["device"]]
    if asr:
        command.append("--asr")
    try:
        completed = subprocess.run(command, cwd=HOME, capture_output=True, timeout=150)
        result = json.loads(completed.stdout)
        if completed.returncode or result.get("state") != "passed":
            raise StudioError(result.get("error", "运行环境自检失败。"))
        return result
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise StudioError("无法启动设备自检，请检查 Python 和 Microsoft Visual C++ x64 运行库。") from error


def prepare(profile, asr):
    """Prepare only the chosen backend. Keep the last active profile until all files verify."""
    from .models import reject_custom_wheel_sources
    reject_custom_wheel_sources()
    require_windows()
    private_dir(HOME)
    uv = HOME / "tools" / "uv.exe"
    if not uv.is_file():
        uv = shutil.which("uv.exe")
    if not uv:
        raise StudioError("请用 voice.cmd 安装，或先安装 uv。")
    executable = runtime_path(profile)
    plan = package_plan(profile, asr)
    command = [str(uv), "--no-config", "--cache-dir", str(HOME / "cache" / "uv")]

    def run(stage, arguments):
        try:
            result = subprocess.run([*command, *arguments], stdout=sys.stderr, cwd=HOME)
        except OSError as error:
            raise StudioError(f"无法启动 uv（{stage}，{type(error).__name__}）。请检查目录权限和系统策略。") from error
        if result.returncode:
            raise StudioError(f"运行环境安装失败（{stage}，uv 退出码 {result.returncode}）。"
                              "请检查网络、剩余空间和系统策略，然后按原方案重试。")

    if not executable.is_file():
        python = sys.executable if sys.version_info[:2] == (3, 12) else "3.12"
        run("create-runtime", ["venv", "--no-project", "--python", python, str(executable.parents[1])])
    if not plan["ready"]:
        args = ["pip", "install", "--python", str(executable), "--require-hashes", "--no-deps",
                "--torch-backend", PROFILES[profile]["backend"]]
        for lock in requirements(profile, asr):
            args.extend(["-r", str(lock)])
        run("install-packages", args)
    try:
        result = check_device(profile, asr)
        if result["state"] != "passed":
            raise StudioError("未找到可用的推理环境。")
    except StudioError:
        # Re-check dependencies on a subsequent explicit install.
        save_json(executable.parents[1] / "installed.json", {})
        raise
    save_json(executable.parents[1] / "installed.json", plan["signatures"])
    return result
