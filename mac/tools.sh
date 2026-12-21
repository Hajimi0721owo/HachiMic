# Sourced by voice. Never ask a macOS developer-tools stub to install Python.
is_legacy_voice_studio() (
    [ -d "$1" ] || exit 1
    for marker in "runtime/bin/python" "tools/python/bin/python3.12" \
        "tools/cli/Scripts/python.exe" "runtimes/cpu/Scripts/python.exe" \
        "runtimes/cu128/Scripts/python.exe" "preset.local.json"; do
        [ -f "$1/$marker" ] && exit 0
    done
    [ -d "$1/voices" ] && [ -d "$1/takes" ] && exit 0
    for entry in "$1/voices/"*.[vV][oO][iI][cC][eE]; do
        [ -f "$entry" ] && exit 0
    done
    for entry in "$1/takes/"*.[jJ][sS][oO][nN]; do
        [ -f "$entry" ] || continue
        stem=${entry%.*}
        if [ -f "$stem.wav" ] || [ -f "$stem.WAV" ]; then
            exit 0
        fi
    done
    settings_file="$1/settings.json"
    if [ -f "$settings_file" ] && [ ! -L "$settings_file" ]; then
        size=$(/usr/bin/stat -f %z "$settings_file" 2>/dev/null || echo 99999)
        if [ "$size" -le 65536 ]; then
            for key in tts tts06 asr kimi; do
                if xml=$(/usr/bin/plutil -extract "$key" xml1 -o - "$settings_file" 2>/dev/null); then
                    case "$xml" in
                        *"<string>"*"</string>"*)
                            raw=$(/usr/bin/plutil -extract "$key" raw -o - "$settings_file" 2>/dev/null || :)
                            if [ -n "$(printf '%s' "$raw" | /usr/bin/tr -d '[:space:]')" ]; then
                                exit 0
                            fi ;;
                    esac
                fi
            done
            if xml=$(/usr/bin/plutil -extract with_asr xml1 -o - "$settings_file" 2>/dev/null); then
                case "$xml" in *"<true/>"*|*"<false/>"*) exit 0 ;; esac
            fi
            if xml=$(/usr/bin/plutil -extract profile xml1 -o - "$settings_file" 2>/dev/null); then
                case "$xml" in
                    *"<string>cpu-06</string>"*|*"<string>cuda-06</string>"*|*"<string>cuda-17</string>"*)
                        exit 0 ;;
                esac
            fi
        fi
    fi
    exit 1
)

if [ -n "$(printf '%s' "${VOICE_HOME:-}" | /usr/bin/tr -d '[:space:]')" ]; then
    data=$VOICE_HOME
    case "$data" in
        "~") data=$HOME ;;
        "~/"*) data="$HOME/${data#\~/}" ;;
    esac
elif is_legacy_voice_studio "$HOME/Library/Application Support/Voice Studio"; then
    data="$HOME/Library/Application Support/Voice Studio"
else
    data="$HOME/Library/Application Support/HachiMic"
fi
export VOICE_HOME="$data"
tools="$data/tools"
export UV_PYTHON_DOWNLOADS=never
export PATH="$tools/bin:$PATH"

find_tools() {
    launcher=
    HACHIMIC_PY312=
    missing=
    for candidate in "$tools/python/bin/python3.12" "$(command -v python3.12 || :)" \
        "$HOME/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12" \
        "$(command -v python3 || :)"; do
        [ -x "$candidate" ] || continue
        if [ "$candidate" = /usr/bin/python3 ] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
            continue
        fi
        version=$("$candidate" -I -B -c 'import sys,platform
if sys.version_info >= (3, 9) and platform.machine() == "arm64":
    print("%d.%d" % sys.version_info[:2])' 2>/dev/null) || continue
        [ -n "$version" ] || continue
        launcher=$candidate
        if [ "$version" = 3.12 ]; then
            HACHIMIC_PY312=$candidate
            break
        fi
    done
    if [ -x "$data/runtime/bin/python" ]; then
        [ -n "$launcher" ] || launcher="$data/runtime/bin/python"
    elif [ -z "$HACHIMIC_PY312" ]; then
        missing=python
    fi
    if ! command -v uv >/dev/null; then
        missing=${missing:+$missing,}uv
    fi
    export HACHIMIC_PY312
}
