# Sourced by voice. Never ask a macOS developer-tools stub to install Python.
data=${VOICE_HOME:-"$HOME/Library/Application Support/Voice Studio"}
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
