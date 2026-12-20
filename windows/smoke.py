"""Invoked only by check --install-runtime, inside a new temporary VOICE_HOME."""
import json
import sys
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio import client, windows_runtime
from studio.settings import CONFIG, HOME, URL, StudioError, save_json


def exercise(profile, asr):
    if (not HOME.samefile(Path.cwd()) or not HOME.name.startswith("Voice Studio check ")
            or any(HOME.iterdir())):
        raise StudioError("自检只能在新的临时目录执行。")
    device = windows_runtime.prepare(profile, asr)
    save_json(CONFIG, dict(profile=profile, diagnostic=True))
    info = client.start()
    try:
        if info["tts"] or info["asr"] or info["voices"] or info["loaded"]:
            raise StudioError("自检目录未隔离，已停止。")
        opener = build_opener(ProxyHandler({}), client.LocalOnly())
        for route, mime in [("/", "text/html"), ("/app.js", "text/javascript"), ("/voices?new", "text/html")]:
            with opener.open(URL + route, timeout=8) as response:
                if response.headers.get_content_type() != mime or not response.read():
                    raise StudioError("本地网页或模块类型检查失败。")
        try:
            client.request("render", {"text": "你好"})
        except StudioError as error:
            if "请先安装声音合成模型" not in str(error):
                raise StudioError("缺模型提示不正确。") from error
        else:
            raise StudioError("未安装模型时不应接受合成请求。")
    finally:
        client.stop()
    return dict(profile=profile, platform=sys.platform, device_probe=device, service="passed",
                pages="passed", no_model_message="passed", stopped=True, weights_downloaded=False,
                synthesis="not_tested", microphone="not_tested", speaker="not_tested")


if __name__ == "__main__":
    try:
        result = exercise(sys.argv[1], "--asr" in sys.argv)
    except StudioError as error:
        result = {"error": str(error)}
    except Exception as error:
        result = {"error": f"隔离检查失败（{type(error).__name__}），请检查机器环境。"}
    print(json.dumps(result))
    sys.exit(1 if "error" in result else 0)
