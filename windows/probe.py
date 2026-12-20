"""One clean interpreter, no weights, no voice data and no paths in the result."""
import contextlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio.settings import StudioError


def probe(device, asr):
    from studio.torch_engine import runtime
    torch, _, dtype = runtime(device)
    if asr:
        import sherpa_onnx
        if not hasattr(sherpa_onnx.OfflineRecognizer, "from_sense_voice"):
            raise StudioError("本机听写运行库不兼容。")
    return dict(state="passed", torch=str(torch.__version__), device=device,
                dtype=str(dtype), asr_import=asr, synthesis="not_tested")


if __name__ == "__main__":
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = probe(sys.argv[1], "--asr" in sys.argv)
    except StudioError as error:
        result = dict(state="failed", error=str(error))
    except Exception:
        result = dict(state="failed", error="语音依赖无法载入，请检查 Python、驱动与 DLL。")
    print(json.dumps(result))
    sys.exit(0 if result["state"] == "passed" else 1)
