import { $, $$, avatar, cli, escape, icon, session, tool } from './ui.js'

export function instructions(id) {
  const windows = session.info.platform === 'windows'
  const reply = windows ? '--text-file -' : "'你的口语回答'"
  const input = windows ? '请把口语回答作为 UTF-8 标准输入传给进程，不要把文字拼进命令行' : '请正确转义命令参数'
  return `请在 HachiMic 项目目录用 ${cli('listen')} ${id} --json 接收我的话。保留我们当前的上下文，每次用 ${cli('reply')} ${id} ${reply} --turn 轮次数字 --listen --json 回答并等待下一句，轮次用刚收到的 turn。${input}，回答不超过 300 字。听到我说结束或窗口已关闭就停止。不要自行读取我的录音或凭证。`
}

export const conversation = `
  <section class="hero chat" id="conversation">
    <h1>今天想和 AI 聊点什么？</h1>
    <div class="room-head" hidden>
      <span id="agent-state" role="status">等待 Agent 接入</span>
      <button class="quiet" id="show-code" aria-haspopup="dialog">${icon('link', 16)}接入指令</button>
      <button class="quiet" id="end">结束对话</button>
    </div>
    <section class="share" hidden>
      <div class="instructions">
        <div>
          <h2>把接入指令发给你的 Agent</h2>
          <p>请保持本页打开。Agent 需要能在本机运行命令并等待新消息。</p>
        </div>
        <button id="copy-code" class="primary">${icon('copy', 17)}复制接入指令</button>
      </div>
      <p class="agent-examples">可尝试 Codex、<span>Claude Code</span>、Antigravity、<span>DeepSeek Harness（dsh）</span>、WorkBuddy 或豆包工作。</p>
      <details><summary>查看指令</summary><code></code></details>
      <p>只把指令发给你信任的 Agent。它可能将消息发送给云端模型，沿用原有计费方式。</p>
    </section>
    <div id="timeline" hidden>
      <div id="messages" role="log" aria-label="本页对话" tabindex="0"></div>
    </div>
    <div id="dock" hidden>
      <button id="latest" hidden>${icon('arrow-down', 16)}<span>回到最新</span></button>
      <span id="thinking" role="status"></span>
      <div id="speech-status" hidden>
        <span id="stage" role="status"></span>
        <button id="interrupt" hidden>${icon('player-stop', 14)}打断回答</button>
      </div>
    </div>
    <div class="composer">
      <div id="question">
        <textarea id="message" rows="3" placeholder="输入想问的问题，或点录音说几句…" aria-label="消息" maxlength="2000"></textarea>
        ${tool('expand', 'expand', '展开输入框')}
      </div>
      <div id="recording" hidden>
        <span class="red-dot"></span><span id="duration">00:00</span>
        <meter min="0" max="1" aria-label="录音音量"></meter>
        <button id="discard" class="quiet">取消</button>
      </div>
      <div class="control-row">
        <div class="chat-tools">
          <button class="choose" id="switch" title="切换回答音色"></button>
          <button class="quiet" id="mic" title="录音" aria-label="录音">${icon('microphone', 18)}<span>录音</span></button>
        </div>
        <div class="chat-controls">
          <span id="receipt" role="status"></span>
          <button class="primary" id="connect">${icon('link', 18)}接入我的 AI</button>
          <button class="primary" id="send" disabled hidden>${icon('arrow-up', 19)}发送</button>
        </div>
      </div>
    </div>
    <p class="hint">${icon('lock',14)}录音在本地转写，确认后只发送文字<a href="/guide#agent">如何接入</a></p>
  </section>
  <section id="inspiration" aria-label="话题灵感"></section>`

function message(text, speaker, replay) {
  const element = document.createElement('article')
  element.className = speaker ? 'bubble' : 'bubble mine'
  element.setAttribute('aria-label', speaker ? 'AI 回答' : '我的提问')
  if (speaker) {
    element.innerHTML = `<div class="answer-name">${avatar(speaker)}
      <b>${escape(speaker.name)}</b><button class="tool" aria-label="重播" title="用当前音色重播">${icon('volume', 17)}</button></div>`
    $('button', element).onclick = () => replay(element)
  }
  const content = document.createElement('p')
  content.textContent = text
  element.append(content)
  return element
}

// Keep scroll ownership inside the transcript. Resizing or a new answer must not
// drag someone away from older turns they are reading.
export class Thread {
  constructor() {
    this.root = $('#conversation')
    this.messages = $('#messages')
    this.latest = $('#latest')
    this.following = true
    this.latest.onclick = () => this.bottom()
    this.height = 0
    this.messages.onscroll = () => {
      const { scrollHeight, scrollTop, clientHeight } = this.messages
      if (this.height !== clientHeight) return
      this.following = scrollHeight - scrollTop - clientHeight < 36
      this.latest.hidden = this.following
      if (this.following) $('span', this.latest).textContent = '回到最新'
    }
    this.resize = new ResizeObserver(() => {
      this.height = this.messages.clientHeight
      if (this.following) this.bottom()
      else this.messages.onscroll()
    })
    this.resize.observe(this.messages)
    const fit = () => {
      if (this.active && window.visualViewport?.scale === 1) {
        document.body.style.setProperty('--viewport', window.visualViewport.height + 'px')
      }
    }
    window.visualViewport?.addEventListener('resize', fit)
    this.fit = fit
  }

  start() {
    this.active = true
    this.root.classList.add('thread')
    $('h1', this.root).hidden = true
    $('#timeline').hidden = $('#dock').hidden = false
    $('#inspiration').hidden = $('.share').hidden = true
    $('#message').placeholder = $('#mic').hidden ? '继续追问…' : '继续聊，或录音追问…'
    $('#question').classList.remove('expanded')
    const expand = $('#expand')
    expand.innerHTML = icon('expand')
    expand.title = '展开输入框'
    expand.setAttribute('aria-label', expand.title)
    window.scrollTo(0, 0)
    this.fit()
  }

  bottom() {
    this.height = this.messages.clientHeight
    this.messages.scrollTop = this.messages.scrollHeight
    this.following = true
    this.latest.hidden = true
    $('span', this.latest).textContent = '回到最新'
  }

  ask(text) {
    if (!this.active) this.start()
    this.messages.append(message(text))
    this.bottom()
    this.awaiting = true
  }

  respond(text, speaker, replay) {
    this.awaiting = false
    const answer = message(text, speaker, replay)
    this.messages.append(answer)
    if (this.following) this.bottom()
    else {
      this.latest.hidden = false
      $('span', this.latest).textContent = '有新回复'
    }
    return answer
  }

  playing(element, state) {
    const button = $('button', element)
    const audible = ['playing', 'loading'].includes(state)
    button.classList.toggle('speaking', audible)
    button.setAttribute('aria-label', audible ? '打断当前回答' : '重播')
    button.title = audible ? '打断当前回答' : '用当前音色重播'
    button.innerHTML = audible ? icon('equalizer', 17) : icon('volume', 17)
  }

  protectDraft(active) {
    // Keep the live conversation in its tab, including any unsent transcription.
    for (const link of $$('#masthead a, .chat .hint a')) {
      if (link.pathname === '/talk') {
        link.onclick = event => { event.preventDefault(); $('#message').focus() }
      } else if (active) {
        link.target = '_blank'
        link.rel = 'noopener'
      } else {
        link.removeAttribute('target')
      }
    }
  }
}
