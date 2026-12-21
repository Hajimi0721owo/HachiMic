"""Build the offline reading guide without importing or running HachiMic."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    catalog = json.loads((ROOT / "studio/catalog.json").read_text(encoding="utf-8"))
    models = json.loads((ROOT / "studio/models.json").read_text(encoding="utf-8"))
    sizes = catalog["package_bytes"]
    mac = catalog["mac"]
    profiles = {}
    for key, profile in {"apple-silicon": {"model": "tts"}, **catalog["profiles"]}.items():
        windows = key != "apple-silicon"
        if windows:
            backend = profile["backend"]
            requirements = ["windows/common.txt", f"windows/{backend}.txt"]
            packages = sizes["common"] + sizes[backend]
        else:
            requirements = ["requirements.txt", "constraints-mac.txt"]
            packages = mac["package_estimate_bytes"]
        options = {}
        for option in ("speech", "speech_and_dictation"):
            asr = option == "speech_and_dictation"
            kinds = [profile["model"]] + (["asr"] if asr else [])
            files = requirements + (["windows/asr.txt"] if windows and asr else [])
            model_bytes = sum(spec["size"] for k in kinds for spec in models[k].values())
            package_bytes = packages + (sizes["asr"] if windows and asr else 0)
            if windows:
                reserve = catalog["windows_runtime"]
                runtime_bytes = package_bytes * reserve["package_multiplier"] + reserve["base_bytes"]
            else:
                runtime_bytes = mac["runtime_reserve_bytes"]
            count = sum(
                "==" in line
                for path in files
                for line in (ROOT / path).read_text(encoding="utf-8").splitlines()
            )
            options[option] = dict(
                models=kinds, model_bytes=model_bytes,
                dependency_files=files, pinned_versions=count,
                estimated_package_bytes=package_bytes,
                estimated_download_bytes=model_bytes + package_bytes,
                recommended_free_bytes=model_bytes + runtime_bytes + catalog["disk_margin_bytes"],
            )
        profiles[key] = options

    return {
        "scope": "Cold estimates, before package caches. Excludes source, uv, Python and retries.",
        "guide": "docs/deployment.md",
        "catalog": "studio/catalog.json",
        "model_files_sizes_and_sha256": "studio/models.json",
        "profiles": profiles,
        "sources": {
            "mac_tools_if_missing": mac["tools"],
            "python": "https://github.com/astral-sh/python-build-standalone",
            "uv_windows_if_missing": catalog["uv"],
            "python_packages": "https://pypi.org/simple/",
            "windows_torch": "https://download.pytorch.org/whl/",
            "models": "https://huggingface.co/{repo}/resolve/{revision}/{file}",
            "optional_tts_only": "https://www.modelscope.cn/models/{repo}/resolve/master/{file}"
        },
        "data": {
            "override": "VOICE_HOME",
            "mac": "~/Library/Application Support/HachiMic",
            "windows": r"%LOCALAPPDATA%\HachiMic",
            "legacy": "Reuse an existing Voice Studio installation in the same parent unless VOICE_HOME is set.",
            "keep": ["settings.json", "preset.local.json", "voices/", "takes/"],
            "read_only_models": ["VOICE_TTS_DIR", "VOICE_ASR_DIR", "Hugging Face", "ModelScope"],
            "listen": "127.0.0.1:8794 (VOICE_PORT)"
        },
        "installation": {
            "needs_user_confirmation": True,
            "requires_admin": False,
            "requires_microphone": False,
            "requires_github_account": False,
            "uploads_voice": False,
            "remove": "Stop service. Preserve user data and external caches. See docs/deployment.md."
        }
    }


if __name__ == "__main__":
    target = ROOT / "docs/install-plan.json"
    target.write_bytes((json.dumps(build(), ensure_ascii=False, indent=2) + "\n").encode())
