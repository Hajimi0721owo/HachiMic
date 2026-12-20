import { $, $$, api, avatar, confirmDelete, dialog, escape, formatTime, icon, notify, session } from './ui.js'
import { asWav, Capture, decode, durationCheck, Preview, unlock } from './audio.js'
import { previewOption } from './preview.js'

const audition = new Preview()
window.addEventListener('pagehide', () => audition.stop())

function showLibrary() {
  const { voices, tts } = session.info
  $('#page').innerHTML = `
    <section class="hero shelf ${voices.length > 1 ? 'collection' : ''}">
      <h1>音色库</h1>
      <div class="library">
        ${voices.map(voice => `<article class="library-card">
          <button class="sample-image" title="试听音色" aria-label="试听${escape(voice.name)}">
            ${avatar(voice)}
            <span class="audition-icon">${icon(tts ? 'player-play' : 'settings', 18)}</span>
          </button>
          <div class="library-actions">
            <div class="voice-name"><h2 title="${escape(voice.name)}">${escape(voice.name)}</h2>
              ${voice.preset ? '' : '<span>自建</span>'}
            </div>
            ${voice.preset ? '' : `<button class="tool delete" aria-label="删除音色" title="删除音色">${icon('trash', 18)}</button>`}
            <button class="use quiet">${session.selected?.id === voice.id ? '去配音' : '选用'}${icon('arrow-right', 17)}</button>
          </div>
        </article>`).join('')}
        <article class="library-card create-card">
          <button id="new-voice" aria-label="新建音色" class="sample-image">
            <img class="avatar" src="/art/covers/mic.jpg" width="800" height="448" alt="">
            <span class="audition-icon">${icon('plus', 22)}</span>
          </button>
          <div class="library-actions">
            <h2>新建音色</h2>
            <button class="quiet" id="add">${icon('microphone', 17)}录制</button>
            <button class="quiet" id="add-file">${icon('upload', 17)}导入</button>
          </div>
        </article>
      </div>
      <p class="hint">${tts
        ? icon('lock', 15) + '你的录音与自建音色仅保存在这台设备上'
        : '试听和新建音色需要配音模型 <a href="/setup">查看安装方式</a>'}</p>
    </section>`
  previewOption($('.shelf .hint'), () => audition.stop())
  $('#new-voice').onclick = $('#add').onclick = () => newVoice()
  $('#add-file').onclick = () => newVoice(true)
  $$('.library-card:not(.create-card)').forEach((card, index) => {
    const voice = voices[index]
    $('.use', card).onclick = () => {
      session.select(voice.id)
      location.assign('/')
    }
    const preview = $('.sample-image', card)
    if (tts) preview.onclick = () => audition.play(preview, voice.id, session.info.greeting)
    else {
      preview.title = '安装配音模型后可试听'
      preview.setAttribute('aria-label', preview.title)
      preview.onclick = () => location.assign('/setup')
    }
    if (voice.preset) return
    $('.delete', card).onclick = () => {
      audition.stop()
      confirmDelete('删除「' + escape(voice.name) + '」？',
        '这会删除参考录音和音色特征。已生成的配音、导出文件与原始导入文件仍会保留。', async () => {
          await api('remove', { id: voice.id })
          if (session.selected?.id === voice.id) localStorage.removeItem('voiceId')
          await session.refresh()
          showLibrary()
          notify('已删除音色')
        })
    }
  })
}

export function newVoice(importFile = false, complete) {
  if (!session.info.tts) {
    dialog('先安装配音模型', `<p>新建音色时，需要用配音模型先合成一句话，听过效果再保存。请安装模型并重启工作室后再录音或导入。</p>
      <div class="actions end"><a class="primary" href="/setup">查看安装方式</a></div>`)
    return
  }
  audition.stop()
  const capture = new Capture()
  const preview = new Preview()
  let draft, fileURL, expiry
  const segmented = session.info.delivery === 'segment'
  if (segmented && !session.info.loaded) api('warmup', {}).catch(err => notify(err.message))
  let saved = false
  let waiting = false

  function discard() {
    clearTimeout(expiry)
    capture.abort()
    preview.stop()
    reference.pause()
    reference.removeAttribute('src')
    if (fileURL) URL.revokeObjectURL(fileURL)
    if (draft && !saved) api('remove', { id: draft.id }).catch(err => notify(err.message))
    draft = null
  }
  const modal = dialog('新建音色', `
    <div id="add-source">
      <div class="switch">
        <button id="from-mic" aria-pressed="true">${icon('microphone', 18)}录制声音</button>
        <button id="from-file" aria-pressed="false">${icon('upload', 18)}导入音频</button>
      </div>
      <div id="read">
        <p>在安静处读一遍，建议 8–15 秒</p>
        <blockquote>${escape(session.info.phrase)}</blockquote>
      </div>
      <div id="file" hidden>
        <p>选择一段 3–20 秒的清晰单人录音</p>
        <p>支持 WAV、MP3 和浏览器可解码的其他音频，建议去掉背景音乐。</p>
        <input type="file" accept="audio/*" id="source" hidden>
      </div>
      <label class="consent"><input type="checkbox" id="consent">
        <span>这是我本人的声音，或我已获授权进行声音复刻。</span>
      </label>
      <p class="muted">录音只在本地处理。未保存的录音会在取消或 5 分钟后清除。</p>
      <div id="meter-row" hidden><span class="red-dot"></span>
        <span id="time">00:00</span><meter min="0" max="1" value="0"></meter>
      </div>
      <button id="record" class="primary wide" disabled>${icon('microphone', 18)}开始录制</button>
      <button id="finish" class="primary wide" hidden>${icon('player-stop', 17)}结束录制</button>
    </div>
    <div id="review" hidden>
      <label>参考录音<audio controls id="reference" preload="metadata"></audio></label>
      <label>录音原文<textarea id="transcript" rows="3" maxlength="200" placeholder="请填入录音里说的原话"></textarea></label>
      <p class="muted">按实际读音核对文字，复刻时会一起使用。</p>
      <label>音色名称<input id="voice-name" maxlength="24" placeholder="给这个声音起个名字"></label>
      <div class="proof">
        <p>${escape(session.info.greeting)}</p>
        <button id="prove" class="light">${icon('volume', 17)}合成试听</button>
      </div>
      <p class="muted" id="save-note" role="status">听完这句合成语音后，可将录音和文字存入本地音色库。</p>
      <div class="actions end"><button id="again" class="light">重新选择</button>
        <button class="primary" id="save-voice" disabled>保存并使用</button></div>
    </div>
    <p id="voice-error" role="alert"></p>`, { className: 'enroll', onClose: discard })
  let fromFile = importFile
  const consent = $('#consent')
  const record = $('#record')
  const transcript = $('#transcript')
  const save = $('#save-voice')
  const reference = $('#reference')
  const error = $('#voice-error')
  const micTab = $('#from-mic')
  const fileTab = $('#from-file')
  const name = $('#voice-name')
  const note = $('#save-note')
  const unload = () => { if (modal.open) discard() }
  window.addEventListener('pagehide', unload)
  modal.addEventListener('close', () => window.removeEventListener('pagehide', unload), { once: true })

  function reset() {
    waiting = false
    $('#meter-row').hidden = $('#finish').hidden = true
    $('#read').hidden = fromFile
    $('#file').hidden = !fromFile
    record.hidden = false
    consent.disabled = micTab.disabled = fileTab.disabled = false
    record.disabled = !consent.checked
    micTab.setAttribute('aria-pressed', !fromFile)
    fileTab.setAttribute('aria-pressed', fromFile)
    record.innerHTML = fromFile ? `${icon('folder-open', 18)}选择文件` : `${icon('microphone', 18)}开始录制`
  }

  function busy() {
    waiting = true
    record.disabled = consent.disabled = micTab.disabled = fileTab.disabled = true
    $('#meter-row').hidden = $('#finish').hidden = true
    record.hidden = false
    record.textContent = '正在处理录音…'
    error.textContent = ''
  }

  async function process(blob) {
    busy()
    try {
      if (blob.size > 24 * 1024 * 1024) throw new Error('音频太大，请选择小于 24 MB 的片段。')
      const buffer = await decode(blob)
      durationCheck(buffer.duration, 3, 20)
      if (!modal.open) return
      draft = await api('draft', { consent: consent.checked, wav: await asWav(buffer) })
      if (!modal.open) return discard()
      expiry = setTimeout(() => {
        if (saved || !modal.open || !draft) return
        $('#again').click()
        error.textContent = '临时录音已过期并清除，请重新录制或导入。'
      }, (draft.expires_in ?? 300) * 1000)
      fileURL = URL.createObjectURL(blob)
      reference.src = fileURL
      $('#review').hidden = false
      $('#add-source').hidden = true
      transcript.value = draft.transcript || (fromFile ? '' : session.info.phrase)
      transcript.oninput()
      name.focus()
    } catch (err) {
      error.textContent = err.message
    } finally {
      if (modal.open) reset()
    }
  }

  micTab.onclick = () => { fromFile = false; reset(); error.textContent = '' }
  fileTab.onclick = () => { fromFile = true; reset(); error.textContent = '' }
  consent.onchange = reset
  $('#source').onchange = e => {
    const file = e.target.files[0]
    e.target.value = ''
    if (file && consent.checked) process(file)
  }
  record.onclick = async () => {
    if (!consent.checked || waiting) return
    unlock()
    if (fromFile) return $('#source').click()
    busy()
    record.textContent = '等待麦克风…'
    try {
      await capture.begin(20, (elapsed, volume) => {
        $('#time').textContent = formatTime(elapsed)
        $('meter', modal).value = volume
      }, process, () => {
        if (modal.open) reset()
      })
      if (!modal.open || capture.aborted) return
      record.hidden = true
      $('#finish').hidden = $('#meter-row').hidden = false
    } catch (err) {
      error.textContent = err.message
      reset()
    }
  }
  $('#finish').onclick = () => capture.stop()
  $('#again').onclick = () => {
    reference.pause()
    discard()
    $('#review').hidden = true
    $('#add-source').hidden = false
    error.textContent = ''
    reset()
  }
  transcript.oninput = () => {
    preview.stop()
    save.disabled = true
    $('#prove').disabled = !transcript.value.trim()
    note.textContent = segmented
      ? '首次合成可能需要一些时间。请核对原文，试听后再保存。'
      : '听完这句合成语音后，可将录音和文字存入本地音色库。'
  }
  reference.onplay = () => preview.stop()
  $('#prove').onclick = e => {
    reference.pause()
    if (preview.button && !preview.waitForClick) note.textContent = '已停止，可以重新试听。'
    preview.play(e.currentTarget, draft.id, session.info.greeting, {
      transcript: transcript.value,
      update(state, seconds) {
        if (seconds === undefined) note.textContent = state
        else if (segmented) {
          const message = `${state} · ${seconds} 秒，点右侧按钮可停止`
          if (note.textContent !== message) note.textContent = message
        }
      },
      finished() {
        save.disabled = false
        note.textContent = '试听完成。保存后可在音色库中删除。'
      },
    })
  }
  save.onclick = async () => {
    save.disabled = true
    try {
      const result = await api('save', { id: draft.id, name: name.value, transcript: transcript.value, consent: consent.checked })
      saved = true
      modal.close()
      if (complete) {
        await session.refresh()
        complete(result)
      } else {
        session.select(result.id)
        location.assign('/')
      }
    } catch (err) {
      if (saved) return notify('音色已保存，请刷新页面查看。')
      error.textContent = err.message
      save.disabled = false
    }
  }
  reset()
}

export function mount() {
  showLibrary()
  if (location.search === '?new') {
    history.replaceState(null, '', '/voices')
    newVoice()
  }
}
