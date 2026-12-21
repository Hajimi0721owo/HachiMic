# Apple Silicon bootstrap. All read-only operations use tools included with macOS.
json_mode=no

fail() {
    if [ "$json_mode" = yes ]; then
        printf '{"error":"%s"}\n' "$1"
    else
        echo "HachiMic · $1" >&2
    fi
    exit 1
}

catalog() {
    /usr/bin/plutil -extract "mac.tools.$1" raw "$root/studio/catalog.json"
}

model_field() {
    /usr/bin/plutil -extract "models.$1" raw "$root/studio/catalog.json"
}

field() {
    printf '%s' "$1" | /usr/bin/plutil -extract "$2" raw -
}

normalize_abs() {
    printf '%s\n' "$1" | /usr/bin/awk -F/ '
    {
        n = 0
        for (i = 1; i <= NF; i++) {
            if ($i == "" || $i == ".") continue
            if ($i == "..") { if (n > 0) n-- }
            else parts[++n] = $i
        }
        out = ""
        for (i = 1; i <= n; i++) out = out "/" parts[i]
        print (out == "" ? "/" : out)
    }'
}

resolve_voice_home() {
    case "$data" in
        /*) ;;
        *) fail "请把 VOICE_HOME 设为源码外的绝对路径。" ;;
    esac
    case "$data/" in
        */../*|*/./*) fail "请把 VOICE_HOME 设为源码外的独立目录。" ;;
    esac
    target=$(normalize_abs "$data")
    hops=0
    while :; do
        cur=$target
        tail=
        symlink_hit=no
        while [ "$cur" != "/" ]; do
            if [ -L "$cur" ]; then
                hops=$((hops + 1))
                [ "$hops" -le 40 ] || fail "VOICE_HOME 符号链接层级异常。"
                link=$(/usr/bin/readlink "$cur") || fail "无法解析 VOICE_HOME 符号链接。"
                case "$link" in
                    /*) next="$link${tail:+/$tail}" ;;
                    *) next="$(/usr/bin/dirname "$cur")/$link${tail:+/$tail}" ;;
                esac
                target=$(normalize_abs "$next")
                symlink_hit=yes
                break
            fi
            if [ -d "$cur" ]; then
                break
            fi
            if [ -e "$cur" ]; then
                fail "VOICE_HOME 不能指向普通文件。"
            fi
            base=$(/usr/bin/basename "$cur")
            tail="$base${tail:+/$tail}"
            cur=$(/usr/bin/dirname "$cur")
        done
        [ "$symlink_hit" = yes ] && continue
        anc=$cur
        while :; do
            if [ "$anc" -ef "$root" ]; then
                fail "请把 VOICE_HOME 设在源码目录之外。"
            fi
            [ "$anc" = "/" ] && break
            next_anc=$(/usr/bin/dirname "$anc")
            [ "$next_anc" = "$anc" ] && break
            anc=$next_anc
        done
        phys=$(cd -P -- "$cur" 2>/dev/null && pwd) || fail "无法核对 VOICE_HOME 所在目录。"
        resolved_home="${phys%/}${tail:+/$tail}"
        [ -n "$resolved_home" ] || resolved_home="/"
        break
    done
    real_root=$(cd -P -- "$root" 2>/dev/null && pwd) || fail "无法核对项目目录。"
    case "$resolved_home/" in
        "$real_root/"*) fail "请把 VOICE_HOME 设在源码目录之外。" ;;
    esac
}

detect_custom_sources() {
    custom_wheel_vars=
    custom_model_vars=
    custom_all_vars=
    custom_json_vars=
    for var in UV_INDEX UV_DEFAULT_INDEX UV_INDEX_URL UV_EXTRA_INDEX_URL UV_FIND_LINKS \
        UV_PYTHON_INSTALL_MIRROR UV_PYPI_INDEX_URL UV_CONFIG_FILE \
        PIP_INDEX_URL PIP_EXTRA_INDEX_URL PIP_FIND_LINKS PIP_CONFIG_FILE; do
        eval "val=\${$var:-}"
        if [ -n "$val" ]; then
            custom_wheel_vars="${custom_wheel_vars:+$custom_wheel_vars, }$var"
            custom_all_vars="${custom_all_vars:+$custom_all_vars, }$var"
            custom_json_vars="${custom_json_vars:+$custom_json_vars,}\"$var\""
        fi
    done
    for var in HF_ENDPOINT MODELSCOPE_DOMAIN; do
        eval "val=\${$var:-}"
        if [ -n "$val" ]; then
            custom_model_vars="${custom_model_vars:+$custom_model_vars, }$var"
            custom_all_vars="${custom_all_vars:+$custom_all_vars, }$var"
            custom_json_vars="${custom_json_vars:+$custom_json_vars,}\"$var\""
        fi
    done
}

check_mac() {
    [ "$(/usr/bin/uname -m)" = arm64 ] || fail "请使用 Apple 芯片 Mac 的原生终端。"
    /usr/bin/plutil -extract mac.tools.uv.size raw "$root/studio/catalog.json" >/dev/null 2>&1 ||
        fail "无法读取工具清单。请核对 macOS 版本及完整源码，详见 docs/deployment.md。"
    resolve_voice_home
}

cold_plan() {
    option=speech
    json=no
    for arg in "$@"; do
        [ "$arg" = --json ] && json_mode=yes
    done
    check_mac
    for arg in "$@"; do
        case "$arg" in
            --json) json=yes ;;
            --with-asr) option=speech_and_dictation ;;
            *) fail "无 Python 时预检只接受 --json 和 --with-asr。" ;;
        esac
    done
    file="$root/docs/install-plan.json"
    s_model=$(/usr/bin/plutil -extract profiles.apple-silicon.speech.model_bytes raw "$file")
    s_pkg=$(/usr/bin/plutil -extract profiles.apple-silicon.speech.estimated_package_bytes raw "$file")
    s_base=$(/usr/bin/plutil -extract profiles.apple-silicon.speech.estimated_download_bytes raw "$file")
    s_space=$(/usr/bin/plutil -extract profiles.apple-silicon.speech.recommended_free_bytes raw "$file")
    f_model=$(/usr/bin/plutil -extract profiles.apple-silicon.speech_and_dictation.model_bytes raw "$file")
    f_pkg=$(/usr/bin/plutil -extract profiles.apple-silicon.speech_and_dictation.estimated_package_bytes raw "$file")
    f_base=$(/usr/bin/plutil -extract profiles.apple-silicon.speech_and_dictation.estimated_download_bytes raw "$file")
    f_space=$(/usr/bin/plutil -extract profiles.apple-silicon.speech_and_dictation.recommended_free_bytes raw "$file")
    rt_res=$(/usr/bin/plutil -extract mac.runtime_reserve_bytes raw "$root/studio/catalog.json")
    bytes=0
    t_res=0
    names=
    tools_json=
    for tool in python uv; do
        case ",$missing," in
            *,"$tool",*)
                t_size=$(catalog "$tool.size")
                t_ver=$(catalog "$tool.version")
                bytes=$((bytes + t_size))
                t_res=$((t_res + $(catalog "$tool.reserve_bytes")))
                names=${names:+$names,}\"$tool\"
                if [ "$tool" = python ]; then
                    t_prov="Astral python-build-standalone (GitHub Releases)"
                else
                    t_prov="PyPI"
                fi
                t_entry=$(printf '{"id":"%s","version":"%s","provider":"%s","size_bytes":%s,"sha256_pinned":true,"included_in_estimate":true}' \
                    "$tool" "$t_ver" "$t_prov" "$t_size")
                tools_json=${tools_json:+$tools_json,}$t_entry ;;
        esac
    done
    s_dl=$((s_base + bytes))
    s_rec=$((s_space + t_res))
    f_dl=$((f_base + bytes))
    f_rec=$((f_space + t_res))
    if [ "$option" = speech_and_dictation ]; then
        act_model=$f_model; act_pkg=$f_pkg; act_dl=$f_dl; act_rec=$f_rec
    else
        act_model=$s_model; act_pkg=$s_pkg; act_dl=$s_dl; act_rec=$s_rec
    fi
    disk=$data
    while [ ! -d "$disk" ]; do disk=$(/usr/bin/dirname "$disk"); done
    free=$(/bin/df -kP "$disk" | /usr/bin/awk 'NR==2 {printf "%.0f", $4*1024}')
    [ -n "$free" ] || fail "无法核对磁盘空间。"
    preset=unknown
    if [ -f "$data/settings.json" ]; then
        if /usr/bin/plutil -extract kimi json -o - "$data/settings.json" >/dev/null 2>&1; then
            preset=external
        fi
    fi
    detect_custom_sources
    custom_bool=false; [ -n "$custom_all_vars" ] && custom_bool=true
    wheel_bool=false; pkg_prov='["PyPI"]'; pkg_stat="official_default"
    if [ -n "$custom_wheel_vars" ]; then
        wheel_bool=true; pkg_prov='[]'; pkg_stat="custom_review_required"
    fi
    model_bool=false; mod_prov='["Hugging Face"]'; mod_stat="official_default"
    if [ -n "$custom_model_vars" ]; then
        model_bool=true; mod_prov='[]'; mod_stat="custom_review_required"
    fi
    tts_repo=$(model_field tts.repo); tts_rev=$(model_field tts.revision)
    asr_repo=$(model_field asr.repo); asr_rev=$(model_field asr.revision)
    opt_speech=$(printf '{"with_asr":false,"models":["tts"],"runtime_ready":false,"package_bytes":%s,"runtime_reserve_bytes":%s,"tool_download_bytes":%s,"model_download_bytes":%s,"model_disk_bytes":%s,"estimated_download_bytes":%s,"recommended_free_bytes":%s}' \
        "$s_pkg" "$rt_res" "$bytes" "$s_model" "$s_model" "$s_dl" "$s_rec")
    opt_full=$(printf '{"with_asr":true,"models":["tts","asr"],"runtime_ready":false,"package_bytes":%s,"runtime_reserve_bytes":%s,"tool_download_bytes":%s,"model_download_bytes":%s,"model_disk_bytes":%s,"estimated_download_bytes":%s,"recommended_free_bytes":%s}' \
        "$f_pkg" "$rt_res" "$bytes" "$f_model" "$f_model" "$f_dl" "$f_rec")
    src_json=$(printf '{"custom_detected":%s,"review_required":%s,"custom_env_vars":[%s],"tools":[%s],"packages":{"providers":%s,"default_providers":["PyPI"],"files":["requirements.txt","constraints-mac.txt"],"status":"%s","review_required":%s},"models":{"providers":%s,"default_provider":"Hugging Face","optional_tts_provider":"ModelScope","asr_provider":"Hugging Face","sha256_pinned":true,"status":"%s","review_required":%s,"items":[{"id":"tts","repo":"%s","revision":"%s","optional":false},{"id":"asr","repo":"%s","revision":"%s","optional":true}]}}' \
        "$custom_bool" "$custom_bool" "$custom_json_vars" "$tools_json" \
        "$pkg_prov" "$pkg_stat" "$wheel_bool" \
        "$mod_prov" "$mod_stat" "$model_bool" \
        "$tts_repo" "$tts_rev" "$asr_repo" "$asr_rev")
    if [ "$json" = yes ]; then
        printf '{"machine":{"platform":"Darwin","arch":"arm64","supported":true},"bootstrap_required":true,"runtime":false,"cache_verified":false,"preset_source":"%s","missing_tools":[%s],"tool_download_bytes":%s,"model_download_bytes":%s,"model_disk_bytes":%s,"package_bytes":%s,"runtime_reserve_bytes":%s,"estimated_download_bytes":%s,"recommended_free_bytes":%s,"disk_free_bytes":%s,"options":{"speech":%s,"speech_and_dictation":%s},"sources":%s}\n' \
            "$preset" "$names" "$bytes" "$act_model" "$act_model" "$act_pkg" "$rt_res" \
            "$act_dl" "$act_rec" "$free" "$opt_speech" "$opt_full" "$src_json"
    else
        describe_tools
        echo "缺少可用的 Python，未核验缓存。以下按无缓存估算。"
        budget "文字配音与声音复刻" "$s_dl" "$s_rec"
        budget "配音加听写（--with-asr）" "$f_dl" "$f_rec"
        echo "用 ./voice setup 选择方案并确认。"
    fi
}

describe_tools() {
    detect_custom_sources
    echo "HachiMic 哈基麦 · 在本机给文字配音"
    echo "数据目录：$(normalize_abs "$data")"
    echo "只删程序文件不会卸载模型和运行环境。清理前请先备份音色和历史，详见 docs/deployment.md。"
    case "$missing" in
        *python*) echo "需 Python $(catalog python.version) 运行工作室 · Astral 官方 GitHub · 约 22.89 MB" ;;
        *) echo "复用已有 Python 环境" ;;
    esac
    case "$missing" in
        *uv*) echo "需 uv $(catalog uv.version) 管理依赖 · PyPI · 约 22.95 MB" ;;
        *) echo "复用已有 uv" ;;
    esac
    if [ -n "$missing" ]; then
        echo "所缺工具仅放在 ${tools}，按大小与 SHA-256 核验。"
    fi
    if [ -n "$custom_all_vars" ]; then
        echo "检测到自定义下载源环境变量（${custom_all_vars}），未视为默认源，请先核对来源。"
    else
        echo "依赖来自 PyPI，模型来自 Hugging Face。详见 docs/deployment.md。"
    fi
    echo "以下合计含缺少的工具，未计重试。录音留在本机，AI 对话需要自己的 Agent。"
}

budget() {
    /usr/bin/awk -v label="$1" -v net="$2" -v disk="$3" \
        'BEGIN {printf "%s · 下载约 %.2f GB，建议留 %.2f GB\n", label, net/1e9, disk/1e9}'
}

fetch_tool() {
    tool=$1
    url=$(catalog "$tool.url")
    size=$(catalog "$tool.size")
    digest=$(catalog "$tool.sha256")
    case "$url" in
        https://github.com/astral-sh/python-build-standalone/releases/download/*|https://files.pythonhosted.org/packages/*) ;;
        *) fail "未知下载来源，已停止。" ;;
    esac
    echo "正在准备 ${tool}，下载后先核验…" >&2
    /usr/bin/curl -q --proto '=https' --proto-redir '=https' --location --fail --show-error \
        --progress-bar --max-filesize "$size" --output "$stage/package" "$url" ||
        fail "${tool} 下载中断，请检查网络，确认来源后重试。"
    [ "$(/usr/bin/stat -f %z "$stage/package")" = "$size" ] || fail "${tool} 文件大小不符。"
    actual=$(/usr/bin/shasum -a 256 < "$stage/package")
    [ "${actual%% *}" = "$digest" ] || fail "${tool} 摘要不符，未启用。"
    if [ "$tool" = python ]; then
        /usr/bin/tar -xzf "$stage/package" -C "$stage"
        [ -x "$stage/python/bin/python3.12" ] || fail "Python 文件不完整。"
        /bin/mv -n "$stage/python" "$tools/python"
    else
        /usr/bin/unzip -p "$stage/package" "uv-$(catalog uv.version).data/scripts/uv" > "$stage/uv"
        [ -s "$stage/uv" ] || fail "uv 文件不完整。"
        /bin/chmod 700 "$stage/uv"
        /bin/mv -n "$stage/uv" "$tools/bin/uv"
    fi
}

prepare_tools() (
    [ -n "$missing" ] || exit 0
    [ ! -L "$data" ] && [ ! -L "$tools" ] && [ ! -L "$tools/bin" ] ||
        fail "数据或工具目录是链接，请先核对位置。"
    /bin/mkdir -p "$tools/bin"
    physical=$(cd -P "$tools" && pwd)
    if [ "$physical" -ef "$root" ]; then
        fail "不能将工具写入源码目录。"
    fi
    anc_p=$physical
    while [ "$anc_p" != "/" ]; do
        anc_p=$(/usr/bin/dirname "$anc_p")
        [ "$anc_p" -ef "$root" ] && fail "不能将工具写入源码目录。"
    done
    stage=$(/usr/bin/mktemp -d "$tools/.setup.XXXXXXXX")
    trap '/bin/rm -rf "$stage"' EXIT
    case "$missing" in
        *python*)
            [ ! -e "$tools/python" ] && [ ! -L "$tools/python" ] || fail "已有 Python 目录，未覆盖。"
            fetch_tool python ;;
    esac
    case "$missing" in
        *uv*)
            [ ! -e "$tools/bin/uv" ] && [ ! -L "$tools/bin/uv" ] || fail "已有 uv 文件，未覆盖。"
            fetch_tool uv ;;
    esac
)

doctor() {
    if [ -n "$launcher" ]; then
        "$launcher" -I -B "$root/launcher.py" doctor --json "$@"
    else
        cold_plan --json "$@"
    fi
}

setup() {
    for arg in "$@"; do
        [ "$arg" = --json ] && json_mode=yes
    done
    check_mac
    yes=no
    approved=
    asr=
    json=
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --yes) yes=yes ;;
            --tools) shift; approved=${1:?请列明已确认的工具} ;;
            --with-asr) asr=--with-asr ;;
            --json) json=--json ;;
            *) fail "请查看 docs/deployment.md 核对 setup 选项。" ;;
        esac
        shift
    done
    [ ! -e "$data/control" ] || fail "已有工作室运行标记，请先核对原服务。异常退出时见 docs/deployment.md。"
    detect_custom_sources
    if [ -n "$custom_wheel_vars" ]; then
        fail "检测到自定义下载源（${custom_wheel_vars}），请先核对来源。未下载或修改设置。"
    fi
    had_missing=$missing
    if [ "$yes" = yes ]; then
        [ "$approved" = "$missing" ] || fail "工具需求与授权不符，请重新运行 ./voice doctor --json 核对。"
        selected=$(doctor $asr)
        sel_supported=$(field "$selected" machine.supported)
        budget_bytes=$(field "$selected" estimated_download_bytes)
        req_space=$(field "$selected" recommended_free_bytes)
        free_space=$(field "$selected" disk_free_bytes)
        tools_bytes=$(field "$selected" tool_download_bytes)
    else
        [ -z "$json" ] && [ -t 0 ] || fail "请先查看 doctor --json，明确确认后再执行 setup。"
        describe_tools
        [ -n "$launcher" ] || echo "当前无法核验缓存，先按无缓存估算，补齐工具后复查。"
        report=$(doctor)
        s_dl=$(field "$report" options.speech.estimated_download_bytes)
        s_rec=$(field "$report" options.speech.recommended_free_bytes)
        f_dl=$(field "$report" options.speech_and_dictation.estimated_download_bytes)
        f_rec=$(field "$report" options.speech_and_dictation.recommended_free_bytes)
        free_space=$(field "$report" disk_free_bytes)
        sel_supported=$(field "$report" machine.supported)
        preset_src=$(field "$report" preset_source)
        tools_bytes=$(field "$report" tool_download_bytes)
        budget "1  文字配音与声音复刻" "$s_dl" "$s_rec"
        budget "2  加听写，自动填原文、支持语音提问" "$f_dl" "$f_rec"
        /usr/bin/awk -v free="$free_space" 'BEGIN {printf "当前可用 %.2f GB\n", free/1e9}'
        printf '选 1 或 2，其他键取消。选择后还会请你确认 '
        read -r choice
        case "$choice" in
            1) budget_bytes=$s_dl; req_space=$s_rec; asr= ;;
            2) budget_bytes=$f_dl; req_space=$f_rec; asr=--with-asr ;;
            *) fail "已取消。" ;;
        esac
    fi
    [ "$sel_supported" = true ] || fail "此设备不受支持。"
    [ "$req_space" -le "$free_space" ] || fail "磁盘空间不足。"
    if [ "$yes" != yes ]; then
        if [ "$preset_src" = external ]; then
            echo "检测到旧绑定，打开工作室将读取原参考音。请确认有权使用再继续。"
        fi
        printf '确认安装所选方案及上述缺少的工具？[y/N] '
        read -r answer
        case "$answer" in y|Y) ;; *) fail "已取消。" ;; esac
    fi
    prepare_tools
    find_tools
    [ -z "$missing" ] && [ -n "$launcher" ] || fail "工具未就绪，已停止。"
    if [ -n "$had_missing" ]; then
        checked=$(doctor $asr)
        [ "$(field "$checked" estimated_download_bytes)" -le "$((budget_bytes - tools_bytes))" ] ||
            fail "下载预算增加，请重新核对用量并确认。"
    fi
    exec "$launcher" -I -B "$root/launcher.py" install --yes $asr $json
}
