import { $, api, dialog, escape, formatTime, icon, notify, picker, session, wait } from './ui.js'
import { asWav, Capture, decode, durationCheck, unlock } from './audio.js'
import { SpeechStream } from './stream.js'
import { SafariSpeech } from './safari.js'
import { isSafari, previewOption, streaming } from './preview.js'
import { conversation, instructions, Thread } from './conversation.js'
import { inspiration } from './inspiration.js'
import { voiceButton, replaceText } from './composer.js'

export function mount() {
  $('#page').innerHTML = conversation
  const safari = isSafari()
  const Playback = safari ? SafariSpeech : SpeechStream
  const replay = {}
  const capture = new Capture()
  const thread = new Thread()
  let room, speaker, last, recording, busy, pending, paired, sending
  let receipt = Promise.resolve()
  let retry = 0
  let protect
  const field = $('#message')
  const talk = $('#conversation')
  const send = $('#send')
  const status = $('#agent-state')
  const stage = $('#stage')
  const mic = $('#mic')
  const interrupt = $('#interrupt')
  const connect = $('#connect')
  const share = $('.share')
  const asr = session.info.asr
  const tts = session.info.tts
  previewOption($('.hint', talk), () => speaker?.stop())
  if (!asr) {
    mic.hidden = true
    field.placeholder = '输入想问的问题…'
    $('.hint', talk).innerHTML = tts
      ? '可用文字提问 <a href="/setup">安装语音听写</a><a href="/guide#agent">如何接入</a>'
      : '配音模型尚未安装 <a href="/setup">查看安装方式</a>'
  }

  function current() {
    speaker?.stop()
    $('#switch').hidden = !tts
    $('#switch').innerHTML = voiceButton(session.selected)
    $('#switch').setAttribute('aria-label', '回答音色，' + (session.selected?.name || '新建音色'))
    if (!tts) connect.textContent = '安装配音模型'
    else if (!session.selected) connect.textContent = '先添加音色'
    else if (!room) connect.innerHTML = icon('link', 18) + '接入我的 AI'
  }
  current()
  $('#switch').onclick = () => {
    speaker?.stop()
    picker(current)
  }
  interrupt.onclick = () => speaker?.stop()

  function update() {
    send.disabled = !paired || pending || busy || recording || !field.value.trim()
    field.disabled = busy || recording
    $('#switch').disabled = busy || recording
    connect.disabled = busy || recording
    mic.disabled = busy || !asr
    if (mic.classList.contains('recording') !== Boolean(recording)) {
      mic.title = recording ? '结束录音' : '录音'
      mic.setAttribute('aria-label', mic.title)
      mic.innerHTML = icon(recording ? 'player-stop' : 'microphone', 18) + `<span>${mic.title}</span>`
      mic.classList.toggle('recording', !!recording)
    }
    $('#recording').hidden = !recording
    $('#question').hidden = !!recording
    const progress = busy ? '处理中…' : pending ? '等待 AI 接收' : thread.awaiting ? '等待 AI 回复…' : ''
    $('#receipt').textContent = thread.active ? '' : progress
    const thinking = thread.active ? progress : ''
    if ($('#thinking').textContent !== thinking) $('#thinking').textContent = thinking
    const keep = Boolean(room || field.value || recording || thread.active)
    if (protect !== keep) {
      protect = keep
      thread.protectDraft(keep)
    }
    $('#connect').hidden = !!room
    if (!room && thread.active) connect.textContent = '重新接入'
    send.hidden = !room
  }
  update()

  function speak(text, element) {
    const pause = Boolean($('.speaking', element))
    speaker?.stop()
    if (pause) return
    const id = room
    speaker = new Playback((state, ms) => {
      thread.playing(element, state)
      if (id !== room) return
      const labels = {
        ready: '已合成，点消息旁的扬声器播放',
        loading: safari ? '正在合成整段，完成后播放…'
          : session.info.delivery === 'segment' && !streaming() ? '分段合成中，完成后播放…' : '正在合成…',
        playing: '正在说话', finished: '回答完毕',
        stopped: '已打断', failed: '播放失败',
      }
      stage.textContent = labels[state]
      interrupt.hidden = !['playing', 'loading'].includes(state)
      $('#speech-status').hidden = state === 'finished'
      if (id && !['loading', 'ready'].includes(state)) {
        receipt = receipt.then(() => id === room && api('playback', { session: id, state, played_ms: ms }))
          .catch(error => { if (room === id) notify(error.message) })
      }
    }, replay)
    speaker.speak(text, session.selected.id, { preview: streaming(), answer: element })
  }

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(instructions(room))
      notify('已复制，请粘贴到 Agent 的对话框并发送')
    } catch {
      $('details', share).open = true
      notify('未获剪贴板权限，请手动复制指令。')
    }
  }

  function showCode() {
    const modal = dialog('接入指令', `<div class="pairing">
      <p>请把指令发给你信任的 Agent。它需要能在本机运行命令并等待新消息，消息可能发往云端模型。</p>
      <code>${escape(instructions(room))}</code>
      <button class="primary" id="recopy">${icon('copy', 17)}复制接入指令</button>
    </div>`)
    $('#recopy', modal).onclick = copyCode
  }
  $('#show-code').onclick = showCode
  $('#copy-code').onclick = copyCode

  async function poll(id) {
    while (id === room) {
      try {
        const data = await api('poll', { session: id })
        if (id !== room) return
        retry = 0
        if (!sending) pending = data.pending
        const wasPaired = paired
        paired = data.paired
        const online = data.waiting ? 'AI 正在听' : paired ? 'Agent 已接入' : '等待 Agent 接入'
        if (status.textContent !== online) status.textContent = online
        status.classList.toggle('paired', paired)
        if (!wasPaired && paired) {
          share.hidden = true
          if ($('#modal .pairing')) $('#modal').close()
          if (!thread.active) {
            $('h1', talk).hidden = false
            $('#inspiration').hidden = false
          }
        }
        $('#show-code').hidden = !paired && !thread.active
        if (!sending && data.reply && last !== data.reply.id) {
          last = data.reply.id
          const text = data.reply.text
          const answer = thread.respond(text, session.selected, el => speak(text, el))
          if (recording || busy || document.hidden || $('#modal').open) {
            stage.textContent = '点消息旁的扬声器播放'
            $('#speech-status').hidden = false
          } else speak(text, answer)
        }
        update()
      } catch (error) {
        if (id !== room) return
        if (++retry < 3) {
          status.textContent = '正在重试…'
          await wait(800)
          continue
        }
        notify(error.message)
        end()
        status.textContent = '会话已断开，请重新接入'
        status.classList.remove('paired')
        $('#show-code').hidden = true
        share.hidden = true
        if ($('#modal .pairing')) $('#modal').close()
        update()
      }
      await wait(400)
    }
  }

  connect.onclick = async () => {
    if (!tts) return location.assign('/setup')
    if (!session.selected) return picker(current)
    if (!safari) unlock()
    busy = true
    update()
    try {
      room = (await api('room', {})).session
      talk.classList.add('started')
      $('.room-head').hidden = false
      $('h1', talk).hidden = true
      $('#show-code').hidden = true
      $('#inspiration').hidden = true
      status.textContent = '等待 Agent 接入'
      $('code', share).textContent = instructions(room)
      if (thread.active) showCode()
      else share.hidden = false
      poll(room)
    } finally {
      busy = false
      update()
    }
  }
  field.oninput = update
  field.onkeydown = event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && paired) {
      event.preventDefault()
      send.click()
    }
  }
  send.onclick = async () => {
    const text = field.value.trim()
    if (!text || send.disabled) return
    unlock()
    const id = room
    speaker?.stop()
    busy = sending = true
    update()
    try {
      await receipt
      if (id !== room) return
      await api('send', { session: id, text })
      if (id !== room) return
      pending = true
      thread.ask(text)
      field.value = ''
      $('#speech-status').hidden = true
    } finally {
      busy = sending = false
      update()
      field.focus()
    }
  }

  async function transcribe(blob) {
    recording = false
    busy = true
    update()
    try {
      const buffer = await decode(blob)
      durationCheck(buffer.duration, 0.35, 25)
      const { text } = await api('transcribe', { wav: await asWav(buffer) })
      if (!text) notify('没有听清，请再说一次。')
      else if (field.value.length + text.length > 2000) notify('消息最多 2000 字，请先缩短文字再录音。')
      else field.value += text
    } finally {
      busy = false
      update()
      field.focus()
    }
  }

  mic.onclick = async () => {
    if (recording) return capture.stop()
    speaker?.stop()
    busy = true
    update()
    try {
      $('#duration').textContent = '00:00'
      await capture.begin(25, (elapsed, rms) => {
        $('#duration').textContent = formatTime(elapsed)
        $('meter').value = rms
      }, transcribe, () => {
        recording = false
        update()
      })
      recording = !capture.aborted
    } finally {
      busy = false
      update()
    }
  }
  $('#discard').onclick = () => capture.abort()
  $('#expand').onclick = event => {
    const expanded = $('#question').classList.toggle('expanded')
    const button = event.currentTarget
    button.innerHTML = icon(expanded ? 'shrink' : 'expand')
    button.title = expanded ? '收起输入框' : '展开输入框'
    button.setAttribute('aria-label', button.title)
    field.focus()
  }
  inspiration({
    talk: true,
    use(text) {
      if (!busy && !recording) replaceText(field, text, update)
    },
  })
  function end() {
    capture.abort()
    speaker?.stop()
    if (room) api('end', { session: room }).catch(err => notify(err.message))
    room = null
    paired = pending = thread.awaiting = false
  }
  $('#end').onclick = () => {
    if (!thread.active && !field.value) {
      end()
      location.reload()
      return
    }
    const modal = dialog('结束本次对话？', `<p>本页的消息和未发送的文字会一起清除，接入指令也会失效。</p>
      <div class="actions end"><button class="light" id="stay">继续聊</button>
      <button class="primary" id="leave">结束对话</button></div>`)
    $('#stay').onclick = () => modal.close()
    $('#leave').onclick = () => { end(); location.reload() }
  }
  window.addEventListener('pagehide', end)
  document.addEventListener('visibilitychange', () => { if (document.hidden) speaker?.stop() })
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !$('#modal').open) speaker?.stop()
  })
}
