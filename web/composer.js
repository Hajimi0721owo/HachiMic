import { $, $$, escape, icon, tool, picker, avatar, session, notify } from './ui.js'

export const editor = `
  <section class="hero" id="desk">
    <h1 id="title"></h1>
    <div class="composer">
      <div id="single">
        <textarea id="script" rows="3" aria-label="朗读文稿" spellcheck="false"
          placeholder="写下想听的话，或从下方挑一段灵感…" maxlength="24000"></textarea>
        <div class="doc-tools">
          ${tool('clear', 'eraser', '清空文稿')}
          ${tool('expand', 'expand', '展开输入框')}
        </div>
      </div>
      <div id="batch-head" hidden>
        <button class="quiet" id="single-mode">${icon('arrow-left', 17)}整段编辑</button>
        <span id="batch-count"></span>
      </div>
      <div id="lines" hidden></div>
      <div class="control-row">
        <div class="editor-tools">
          <div id="voice"></div>
          <div class="pop">
            <button id="rate" class="quiet" aria-expanded="false" aria-controls="tempo">
              ${icon('tempo', 18)}<span id="rate-value">1.0×</span>${icon('chevron-down', 14)}
            </button>
            <div class="menu" id="tempo" hidden>
              <div class="speed-row"><label for="speed">语速</label>
                <button id="speed-reset">恢复原速</button></div>
              <input type="range" min="0.7" max="1.5" step="0.05" value="1" id="speed">
              <div class="speed-row"><span>0.7×</span><output id="speed-output" for="speed"></output><span>1.5×</span></div>
              <a class="muted" href="/setup" id="no-tempo" hidden>变速需安装 FFmpeg</a>
            </div>
          </div>
          <button id="line-mode" class="quiet" title="按标点和换行分句">${icon('scissors', 18)}分句</button>
          <input type="file" id="document" accept=".txt,.json,text/plain,application/json" hidden>
          <button id="import" class="quiet" aria-label="导入文稿" title="导入 TXT 或 JSON">${icon('file-upload', 18)}<span>导入<i>文稿</i></span></button>
          <div class="pop">
            <button id="options" class="quiet" title="候选数量" aria-label="候选数量" aria-expanded="false" aria-controls="quantity">
              ${icon('adjustments-horizontal', 19)}<span class="quantity-label">候选</span><span id="amount" hidden></span>
            </button>
            <div class="menu" id="quantity" hidden>
              <b>每句生成几条？</b>
              <div class="switch">
                ${[1, 2, 3].map(n => `<button data-n="${n}" aria-label="${n} 条候选" aria-pressed="${n === 1}">${n} 条</button>`).join('')}
              </div>
              <p class="muted">多条候选可对比试听</p>
            </div>
          </div>
        </div>
        <div class="submit">
          <span id="count"></span>
          <button class="primary generate" id="generate" disabled></button>
        </div>
      </div>
    </div>
    <button id="audition" class="quiet" hidden><span class="audition-icon">${icon('player-play', 15)}</span><span class="sample-label">试听文稿</span></button>
    <p class="hint" id="hint"></p>
    <div id="result"></div>
    <section id="player" aria-label="配音播放器" hidden></section>
  </section>
  <section id="inspiration" aria-label="配音灵感"></section>`

export function voiceButton(voice) {
  const name = escape(voice?.name || '新建音色')
  return `${avatar(voice)}<span title="${name}">${name}</span>${icon('chevron-down', 14)}`
}

export function drawVoice({ change, play, stopPlayback, review }) {
  const { tts, greeting } = session.info
  const current = session.selected
  $('#desk').classList.toggle('has-preview', Boolean(current && session.info.cuda_preview))
  if (!current) {
    $('#voice').innerHTML = tts
      ? `<button id="switch-voice" class="choose">${icon('microphone', 17)}<span>新建音色</span></button>`
      : `<span class="choose muted">${icon('microphone', 17)}<span>未选音色</span></span>`
  } else {
    $('#voice').innerHTML = `<button id="switch-voice" aria-label="切换音色，当前${escape(current.name)}" class="choose">
      ${voiceButton(current)}</button>
      <button id="preview" class="tool" aria-label="试听音色" title="试听音色">
        <span class="audition-icon">${icon('volume', 17)}</span><span class="sample-label">试听</span></button>`
    $('#preview').onclick = event => play(event.currentTarget, greeting)
    $('#preview').hidden = !tts
  }
  const changeVoice = $('#switch-voice')
  if (changeVoice) {
    changeVoice.onclick = () => {
      stopPlayback()
      picker(change, { remember: !review })
    }
  }
  $('#hint').innerHTML = !tts
    ? `配音模型尚未安装 <a href="/setup">查看安装方式</a>`
    : !current
      ? '录制或导入一段有授权的声音，就能开始配音'
      : `${icon('lock', 14)}${session.info.delivery === 'segment' ? '本地分段合成，建议先试一句短稿' : '在本地合成，文稿和声音不会上传'}`
}

export function setHeading(multi) {
  const name = session.selected?.name
  const title = $('#title')
  if (!name) {
    title.textContent = multi ? '分句配音' : '今天想给什么配音？'
    return
  }
  const button = `<button id="title-voice" aria-haspopup="dialog" title="切换音色"
    aria-label="切换音色，当前${escape(name)}">${escape(name)}</button>`
  title.innerHTML = multi
    ? `<span>分句配音</span>${button}`
    : `<span>今天想让</span>${button}<span>说点什么？</span>`
  $('#title-voice').onclick = () => $('#switch-voice').click()
}

export function setupTools(update, changeTotal) {
  const speed = $('#speed')
  const expand = $('#expand')
  const script = $('#script')
  const menus = $$('.pop')
  function close() {
    menus.forEach(pop => {
      $('.menu', pop).hidden = true
      $('button', pop).setAttribute('aria-expanded', 'false')
    })
  }
  for (const pop of menus) {
    const trigger = $('button', pop)
    const menu = $('.menu', pop)
    trigger.onclick = () => {
      const opening = menu.hidden
      close()
      if (opening) {
        trigger.setAttribute('aria-expanded', 'true')
        menu.hidden = false
        menu.style.marginLeft = ''
        const box = trigger.getBoundingClientRect()
        const width = menu.offsetWidth
        const above = innerHeight - box.bottom < menu.offsetHeight + 14 && box.top > menu.offsetHeight + 14
        menu.classList.toggle('above', above)
        menu.classList.toggle('below', !above)
        const left = Math.max(12, Math.min(box.left, innerWidth - width - 12))
        menu.style.marginLeft = (left - box.left) + 'px'
      }
    }
  }
  document.addEventListener('click', event => {
    if (!event.target.closest('.pop')) close()
  })
  document.addEventListener('focusin', event => {
    if (!event.target.closest('.pop')) close()
  })
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return
    const opener = $('.pop [aria-expanded=true]')
    if (opener) {
      close()
      opener.focus()
    }
  })
  window.addEventListener('resize', close)
  $('#no-tempo').hidden = session.info.tempo
  speed.disabled = $('#speed-reset').disabled = !session.info.tempo
  function rate() {
    $('#speed-output').textContent = (+speed.value).toFixed(2) + '×'
    $('#rate-value').textContent = (+speed.value).toFixed(2).replace(/0$/, '') + '×'
    $('#rate').title = '语速 ' + $('#rate-value').textContent
    speed.style.setProperty('--ratio', ((+speed.value - 0.7) / 0.8 * 100) + '%')
    update()
  }
  speed.oninput = rate
  $('#speed-reset').onclick = () => { speed.value = 1; speed.dispatchEvent(new Event('input')) }
  expand.onclick = () => {
    const active = $('#single').classList.toggle('expanded')
    expand.innerHTML = icon(active ? 'shrink' : 'expand')
    expand.title = active ? '收起输入框' : '展开输入框'
    expand.setAttribute('aria-label', expand.title)
    script.focus()
  }
  function quantity(n) {
    $('#amount').textContent = n + ' 条'
    $('#amount').hidden = n === 1
    $$('[data-n]').forEach(btn => btn.setAttribute('aria-pressed', +btn.dataset.n === n))
    changeTotal(n)
  }
  $$('[data-n]').forEach(btn => {
    btn.onclick = () => {
      quantity(+btn.dataset.n)
      close()
      $('#options').focus()
    }
  })
  return { rate, quantity, close }
}

export function replaceText(field, next, changed) {
  const previous = field.value
  const fill = text => {
    field.value = text
    changed()
    field.focus({ preventScroll: true })
    field.setSelectionRange(text.length, text.length)
    field.scrollIntoView({ block: 'nearest' })
  }
  fill(next)
  if (previous && previous !== next) {
    const label = field.id === 'message' ? '问题' : '文稿'
    notify((next ? '已填入' : '已清空') + label, {
      name: '撤销',
      run: () => {
        if (field.value === next) fill(previous)
        else notify('已保留当前内容。')
      },
    })
  }
}
