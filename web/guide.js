import { $, cli, codeCopy, escape, icon, session, api } from './ui.js'

function command(parent, text) {
  const container = document.createElement('div')
  container.className = 'command'
  parent.appendChild(container)
  codeCopy(container, cli(text))
}

function help() {
  const windows = session.info.platform === 'windows'
  $('#page').innerHTML = `
    <div class="page-title"><h1>使用指南</h1><a class="light" href="/setup">${icon('settings', 18)}运行环境</a></div>
    <div class="paper help">
      <section>
        <h2>配好第一句</h2>
        <p>装好配音模型，选「预设音色1-哈基米」就能直接配音，无需录音。点标题里的紫色名字可换成自己的声音。</p>
        <p>在<a href="/">文字配音</a>页，有可用音色时，点图卡就能试听。用右下角的箭头把喜欢的文稿带入编辑区，手机上点「用这段」。还没配置音色时，直接点图卡填入文稿。试听不会写入历史。</p>
        <p>点击音色名称换声音，再点「生成配音」。点「候选」或调节图标可选 1–3 条候选，点 A、B 或 C 试听，选好后下载 WAV。</p>
        <p>按 ${windows ? 'Ctrl' : '⌘'} + 回车生成，焦点在文稿外时按空格播放或暂停，按 Esc 停止合成。首次生成需要加载模型，请稍候。</p>
      </section>
      <section>
        <h2>录一个自己的音色</h2>
        <p>到<a href="/voices?new">新建音色</a>，在安静的地方读一小段话，或导入 3–20 秒已获授权的单人录音。核对稿子，尤其是人名、数字和英文。试听满意，再保存。</p>
        <p>参考录音的语气也会影响结果。想要自然的声音，试试用聊天的口吻读，别刻意喊话。</p>
      </section>
      <section>
        <h2>给一段视频配音</h2>
        <p>先粘贴文字，再点「分句」。长稿可直接导入 TXT 或 JSON。TXT 按换行或句末标点拆分，超过 300 字的长句会进一步切开。点击候选即可选用并试听，点「重配」只改一句。</p>
        <p>点击「字幕」可单独改画面上的字。例如朗读「百分之三百」，字幕写「300%」。下载「音频与字幕」会得到分句 WAV、合并音频、逐句 SRT 和文稿清单。也可单独下载字幕。时间按所选音频和间隔计算。</p>
        <p>文稿和选段随当前标签页保留，关页前请导出。历史配音会保存在设备上。</p>
      </section>
      <section id="agent">
        <h2>给你的 AI 一个声音。</h2>
        ${windows ? '<p>Windows 默认按段播放。兼容的 CUDA 设备可在配音、音色库或对话页打开「流式试听」，让已保存音色在原速试听和对话时边合成边播放。选择仅在当前标签页保留。新音色核对和正式导出始终完整合成，实际声音可能与预览略有差别。</p>' : ''}
        <p>在<a href="/talk">AI 对话</a>点「接入我的 AI」，复制接入指令，粘贴到你信任的 Agent 对话框并发送。保持工作室页面打开，看到「AI 正在听」后，打字或录音，确认文字再发送。录音提问需要安装听写模型。首条消息发出后，在底部继续追问。点击「打断回答」或按 Esc 停播，点回复旁的扬声器重听。</p>
        <p>工作室负责听写、合成和播放。请让 Agent 在这台电脑上打开 HachiMic 项目目录。它需要能运行本地命令并等待新消息。如果 Agent 停止等待，把接入指令再发给它。对话只在当前页面保留，结束或关闭页面后接入码失效。</p>
        <p>转写文字由你选的 AI 处理，可能发往外部。停止播放不会撤回已发送的消息，也不会停止 AI 正在执行的其他任务。</p>
      </section>
      <section>
        <h2>隐私与删除</h2>
        <p>本地合成无需登录。请只使用本人或已获授权的声音，并让听众知道是合成语音。录音、文字和配音以未额外加密的文件保存在当前系统账户下。避免在多人共用的账户下录制私人声音。</p>
        <p>可在音色库删除自建音色的参考音和特征，在「文字配音」的「历史记录」删除配音。删除音色不会清理历史、导出文件、备份或原始导入文件。对话的临时语音不会写入历史。</p>
      </section>
      <section>
        <h2>使用哈基米预设</h2>
        <p>另三段口播与逐字稿在 examples/references 目录，可在音色库按需导入。</p>
        <p>欢迎用哈基米的声音创作并从作品中获得收入。也希望你能在作品简介里提一句 HachiMic 和原作者的 B 站账号，帮我们小小地宣传一下。</p>
        <p><strong>出售音色包、收费解锁该音色、提供付费合成或代配服务，须先取得我们的书面同意。</strong></p>
        <p>完整条款见项目中的 presets/LICENSE.md。已按旧版许可获得的授权不受影响。请按适用规定标明 AI 合成，避免冒充或误导。</p>
      </section>
      <section id="commands"><h2>给 Agent 的快捷命令</h2><p>在项目目录执行，更多用法见 docs/agents.md。</p></section>
    </div>`
  const verify = session.info.voices.some(voice => voice.id === 'kimi')
    ? 'verify --voice kimi --json'
    : 'verify --voice 音色ID --json'
  for (const item of ['help', 'plan --json', 'check --json', 'list --json', verify]) {
    command($('#commands'), item)
  }
  if (location.hash === '#agent') $('#agent').scrollIntoView()
}

function bytes(value) {
  if (!value) return '0 B'
  return value >= 1e9 ? (value / 1e9).toFixed(2) + ' GB' : (value / 1e6).toFixed(2) + ' MB'
}

function graphState(state) {
  return { active: '已启用', pending: '待首次合成', unsupported: '不适用', fallback: '已回退', off: '关闭' }[state] || '未知'
}

async function setup() {
  const plan = await api('plan', {})
  const { machine } = plan
  const active = session.info
  const windows = active.platform === 'windows'
  const model = active.profile?.endsWith('-06') ? '0.6B' : '1.7B'
  const engine = windows ? 'PyTorch · ' + (active.profile.startsWith('cuda') ? 'NVIDIA CUDA' : 'CPU') : 'MLX Audio'
  const hardware = [machine.chip || machine.arch, machine.memory_bytes ? Math.round(machine.memory_bytes / 2**30) + ' GB 内存' : '',
                    '可用空间 ' + bytes(plan.disk_free_bytes)].filter(Boolean)
  $('#page').innerHTML = `
    <div class="page-title"><h1>运行环境</h1><a class="light" href="/guide">${icon('help-circle', 17)}使用指南</a></div>
    <div class="paper help">
      <section><h2>${escape(hardware.join(' · '))}</h2>
        ${windows ? `<p>Windows 预览 · ${engine} · Qwen3-TTS ${model} · ${active.cuda_preview ? '可选流式试听' : '分段合成'}</p>` : ''}
        ${active.profile === 'cuda-06' && active.loaded ? `<p>CUDA Graph · 声码预测 ${graphState(active.cuda_graph)} · 主模型 ${graphState(active.main_graph)}</p>` : ''}
        <p>本地推理 · ${active.loaded ? '合成模型已载入' : '按需加载模型'} · ${active.tempo ? '支持变速' : '未安装 FFmpeg'}</p></section>
      <section>
        <h2>声音组件</h2>
        ${plan.components.map(item => `<div class="component">
          <div><b>${item.label}</b>
            <p>${bytes(item.total_bytes)} · ${item.optional ? '可选' : '基础'} · 新增下载 ${bytes(item.download_bytes)} · 新增占用 ${bytes(item.extra_disk_bytes)}</p>
          </div><span class="${item.ready ? '' : 'missing'}">${item.ready ? item.source === 'managed' ? '已安装' : '只读复用' : '未安装'}</span></div>`).join('')}
        ${active.voices.length
          ? '<p><a href="/voices">音色库</a> · 已有 ' + active.voices.length + ' 个本地音色</p>'
          : '<p>还没有音色。安装配音模型后，<a href="/voices?new">录制或导入已授权音色</a>。</p>'}
        <p>这里只统计模型文件。运行环境、配音和下载失败后的重试流量另计。安装或切换模型后请重启服务。</p>
      </section>
      <section id="local"><h2>安装与诊断</h2><p>在项目目录执行。先核对资源，按需选择安装配音或同时启用听写。</p>
        ${windows ? '<p>切换方案前请先保存工作、停止服务。check 只检查环境，选好音色后再用 verify 实测合成。</p>' : ''}</section>
      <section><h2>来源与许可</h2>
        <p><a href="https://huggingface.co/Qwen/Qwen3-TTS-12Hz-${model}-Base" rel="noreferrer" target="_blank">Qwen3-TTS ${model} Base</a> · Qwen 团队 · Apache 2.0</p>
        <p><a href="https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE" rel="noreferrer" target="_blank">SenseVoiceSmall</a> · Alibaba Group · FunASR 模型协议，sherpa-onnx 转换版本。请按原协议确认用途。</p>
        <p>HachiMic 哈基麦 0.2 · 本地服务 ${escape(active.version)} · 引擎 ${engine} · 图标 Tabler Icons</p>
      </section>
    </div>`
  const install = windows ? `install --profile ${active.profile}` : 'install'
  for (const item of ['doctor', 'check --json', 'stop', install, install + ' --with-asr', 'open']) {
    command($('#local'), item)
  }
}

export function mount() {
  return location.pathname === '/setup' ? setup() : help()
}
