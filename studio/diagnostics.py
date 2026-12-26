"""Opt-in checks. Keep paths, tokens, transcripts and voice identifiers out of reports."""
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time

from . import client, models
from .settings import CATALOG, HOME, ROOT, WINDOWS, StudioError, config


def smoke(profile, asr):
    """Use a new interpreter so even import-time paths point to the throwaway home."""
    if not WINDOWS or profile not in CATALOG["profiles"]:
        raise StudioError("Windows 运行环境自检需要明确选择 --profile。")
    from .windows_runtime import require_windows
    models.reject_custom_wheel_sources()
    require_windows()
    with tempfile.TemporaryDirectory(prefix="Voice Studio check ", ignore_cleanup_errors=True) as tmp:
        with socket.socket() as available:
            available.bind(("127.0.0.1", 0))
            port = available.getsockname()[1]
        env = dict(os.environ, VOICE_HOME=tmp, VOICE_PORT=str(port))
        env["PATH"] = os.pathsep.join((str(HOME / "tools"), env.get("PATH", "")))
        command = [sys.executable, "-IB", "-X", "utf8", str(ROOT / "windows" / "smoke.py"), profile]
        if asr:
            command.append("--asr")
        result = subprocess.run(command, env=env, cwd=tmp, capture_output=True)
        try:
            report = json.loads(result.stdout)
        except (ValueError, UnicodeError) as error:
            raise StudioError("隔离运行环境自检未能完成。请检查 Python、系统策略及可用空间。") from error
        if result.returncode:
            raise StudioError(report["error"])
        return report


def check(args):
    if args.install_runtime:
        if not args.yes or args.voice:
            raise StudioError("运行环境检查会安装依赖，请确认 --yes，不要同时指定音色。")
        return smoke(args.profile, args.with_asr)
    if args.yes:
        raise StudioError("--yes 仅用于确认 --install-runtime。")
    plan = models.plan(True, args.profile, args.with_asr)
    report = dict(platform=plan["machine"]["platform"], machine=plan["machine"],
                  profile=plan.get("profile", "mlx"), runtime=plan["runtime"],
                  model_files_verified=plan["components"][0]["verified"],
                  synthesis="not_tested", microphone="not_tested", speaker="not_tested")
    if not args.voice:
        return report
    if args.profile and config().get("profile") != args.profile:
        raise StudioError("请选择已安装并启用的方案，或去掉 --profile。")
    status = client.start()
    if not status["tts"]:
        raise StudioError("配音模型尚未就绪。")
    if not any(item["id"] == args.voice for item in status["voices"]):
        raise StudioError("请用 list 查看可用音色，指定预设或已获授权的自建音色 ID。")
    runs = []
    for _ in range(4):
        start = time.monotonic()
        measured = client.check(status, args.voice)
        runs.append(dict(elapsed_ms=round((time.monotonic() - start) * 1000),
                         audio_seconds=measured["seconds"], rms=measured["rms"],
                         infer_ms=measured["infer_ms"], playable_ms=measured["playable_ms"],
                         rtf=round(measured["infer_ms"] / (1000 * measured["seconds"]), 3)))
    report.update(synthesis="passed", already_loaded=status.get("loaded"),
                  delivery=status.get("delivery", "unknown"), runs=runs,
                  warm_median_ms=statistics.median(run["elapsed_ms"] for run in runs[1:]))
    return report
