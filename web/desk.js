import { $, $$, escape, notify, session, icon } from './ui.js'
import { Preview, Render, unlock } from './audio.js'
import { Player } from './player.js'
import { Script } from './lines.js'
import { history } from './history.js'
import { drawVoice, editor, replaceText, setHeading, setupTools } from './composer.js'
import { inspiration } from './inspiration.js'
import { previewOption } from './preview.js'

export async function mount() {
  const { greeting, tempo, tts } = session.info
  $('#page').innerHTML = editor
  const field = $('#script')
  const speed = $('#speed')
  const player = new Player($('#player'))
  const play = (...args) => player.load(...args)
  const preview = new Preview()
  player.onplay = () => preview.stop()
  const gen = $('#generate')
  const key = navigator.platform.includes('Mac') ? '⌘' : 'Ctrl'
  const review = new URLSearchParams(location.search).get('review')
  const storageKey = review ? 'review-' + review : 'draft'
  const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null')
  let multi = false
  let total = saved?.total ?? 1
  let active
  let busy = false
  let stop = false
  let takes = saved?.takes || []
  let chosen = saved?.chosen ?? 0
  let ready = false
  let previewsEnabled
  const lines = new Script($('#lines'), play, create, sync)
  player.onmissing = id => {
    if (!id) return
    takes = takes.filter(item => item.id !== id)
    chosen = 0
    if (!multi) showTakes()
    lines.forget(id)
    preserve()
  }
  const tools = setupTools(preserve, value => { total = value; preserve() })
  const syncPreview = previewOption($('#hint'), () => preview.stop(), speed)
  const audition = $('#audition')
  const previewRow = $('.preview-option')
  previewRow?.append(audition)
  audition.onclick = () => sample(audition, field.value.trim())

  function preserve() {
    if (!ready || (review && !lines.rows.length)) return
    const draft = {
      text: field.value, rows: lines.rows, multi, gap: lines.gap, speed: speed.value, total, takes, chosen,
      reviewVoice: review ? session.selected?.id : null,
    }
    sessionStorage.setItem(storageKey, JSON.stringify(draft))
  }

  function sync() {
    const length = field.value.length
    syncPreview?.()
    audition.hidden = !session.info.cuda_preview || multi || !session.selected
    audition.disabled = !field.value.trim() || length > 300
    $('#count').textContent = length + ' / 300'
    $('#count').hidden = multi
    $('#count').classList.toggle('over', length > 300)
    $('#clear').disabled = !length
    const duration = lines.complete ? ' · ' + lines.duration.toFixed(1) + ' 秒' : ''
    $('#batch-count').textContent = `共 ${lines.rows.length} 句${duration}`
    preserve()
    if (busy) return
    const missing = multi && !lines.complete && lines.rows.some(row => lines.valid(row))
    let label = missing ? '补齐配音' : multi && lines.complete ? '全部重配' : '生成配音'
    if (!tts) label = '安装模型'
    else if (!session.selected) label = '新建音色'
    else if (!multi && length > 300) label = '转为分句'
    gen.innerHTML = `${icon('equalizer', 19)}${label}`
    gen.title = `${label}（${key} + 回车）`
    gen.disabled = tts && Boolean(session.selected) && !multi && !field.value.trim()
  }

  function stopPlayback() {
    preview.stop()
    player.audio.pause()
  }

  function sample(button, text) {
    player.audio.pause()
    if (text === undefined) return preview.playVoice(button, session.selected, +speed.value)
    preview.play(button, session.selected.id, text, { speed: +speed.value })
  }

  function voice() {
    preview.stop()
    drawVoice({ change: voice, play: sample, stopPlayback, review })
    const canPreview = tts && Boolean(session.selected)
    if (canPreview !== previewsEnabled) {
      previewsEnabled = canPreview
      inspiration({
        use: text => {
          stopPlayback()
          replaceText(field, text, sync)
        },
        play: canPreview ? sample : null,
        stop: () => preview.stop(),
      })
    }
    setHeading(multi)
    sync()
  }

  function setMode(next, parse = true) {
    preview.stop()
    if (next && parse && (!lines.rows.length || field.value !== lines.text)) lines.fromText(field.value)
    else if (multi && !next) field.value = lines.text
    if (multi !== next) player.clear()
    multi = next
    $('#desk').classList.toggle('multi', multi)
    $('#single').hidden = multi
    $('#line-mode').hidden = multi
    $('#lines').hidden = !multi
    $('#batch-head').hidden = !multi
    $('#inspiration').hidden = multi
    $('#hint').hidden = multi && session.selected && tts
    setHeading(multi)
    if (multi) {
      lines.draw()
      $('#result').replaceChildren()
    } else {
      showTakes()
      if (takes[chosen]) play(takes[chosen])
    }
    sync()
  }

  function showTakes() {
    const note = takes[chosen]?.warnings.join(' · ')
    if (takes.length < 2 && !note) return $('#result').replaceChildren()
    $('#result').innerHTML = `${takes.length > 1 ? `<div class="take-list">
      ${takes.map((take, i) => `<button class="small" aria-pressed="${chosen === i}">
        ${icon('player-play', 13)}候选 ${String.fromCharCode(65 + i)} · ${take.duration.toFixed(1)}s</button>`).join('')}</div>` : ''}
      ${note ? `<span class="warning">${icon('alert-circle', 16)}${escape(note)}</span>` : ''}`
    $$('#result button').forEach((button, index) => {
      button.onclick = () => {
        chosen = index
        preserve()
        showTakes()
        play(takes[chosen], true)
      }
    })
  }

  function lock(value) {
    busy = value
    if (previewRow) previewRow.inert = value
    tools.close()
    for (const selector of ['#title', '#single', '#batch-head', '#lines', '.editor-tools', '#history', '#inspiration', '#result']) {
      $(selector).inert = value
    }
    gen.classList.toggle('running', value)
    if (!value) sync()
  }

  async function create(rows, singleRow = false) {
    if (busy) return
    if (rows.some(row => !row.text.trim() || row.text.length > 300)) {
      return notify('每句需要 1 至 300 个字符，请调整文稿。')
    }
    if (!tts) return location.assign('/setup')
    if (!session.selected) return $('#switch-voice').click()
    const voiceId = session.selected.id
    unlock()
    stopPlayback()
    lock(true)
    stop = false
    let n = 0
    const count = rows.length * total
    const update = state => {
      gen.title = '停止合成（Esc）'
      gen.innerHTML = `${icon('player-stop', 14)}停止 <small>${escape(state)} ${count > 1 ? n + '/' + count : ''}</small>`
    }
    try {
      for (const row of rows) {
        for (let i = 0; i < total; i++) {
          if (stop) throw new Error('已停止合成')
          n++
          update('准备中')
          active = new Render()
          const take = await active.run({ voice: voiceId, text: row.text, speed: +speed.value }, update)
          if (stop) throw new Error('已停止合成')
          if (i === 0) {
            row.takes = []
            row.selected = 0
          }
          row.takes.push(take)
          if (take.warnings.length < row.takes[row.selected].warnings.length) row.selected = i
          if (multi) lines.sync()
          else {
            takes = row.takes
            chosen = row.selected
            showTakes()
          }
          preserve()
        }
      }
      if (multi && !singleRow && lines.complete) await lines.listen()
      else await play(rows[0].takes[rows[0].selected], true)
      if (count > 1) notify(`已生成 ${count} 条配音`)
    } catch (error) {
      notify(error.message)
    } finally {
      active = null
      lock(false)
    }
  }

  gen.onclick = () => {
    if (busy) {
      stop = true
      active?.cancel()
      return
    }
    if (!tts) return location.assign('/setup')
    if (!session.selected) return $('#switch-voice').click()
    if (!multi && field.value.length > 300) return $('#line-mode').click()
    let rows = [{ text: field.value }]
    if (multi) rows = lines.complete ? lines.rows : lines.rows.filter(row => !lines.valid(row))
    create(rows)
  }
  field.oninput = () => { preview.stop(); sync() }
  $('#clear').onclick = () => { preview.stop(); replaceText(field, '', sync) }
  $('#line-mode').onclick = () => {
    try {
      setMode(true)
    } catch (error) {
      notify(error.message)
    }
  }
  $('#single-mode').onclick = () => setMode(false)
  $('#import').onclick = () => $('#document').click()
  $('#document').onchange = async event => {
    const file = event.target.files[0]
    event.target.value = ''
    if (!file) return
    if (file.size > 512000) return notify('文稿太大，请先分成较短的文件。')
    try {
      const text = (await file.text()).trim()
      if (!text || busy) return notify(busy ? '正在配音，请稍后再导入。' : '文稿为空。')
      if (/\.json$/i.test(file.name)) {
        lines.fromDocument(JSON.parse(text))
        setMode(true, false)
      } else if (multi || text.length > 300) {
        if (text.length > 24000) throw new Error('每次最多导入 80 句，每句 300 字。')
        lines.fromText(text)
        setMode(true, false)
      } else {
        preview.stop()
        replaceText(field, text, sync)
      }
    } catch (error) {
      notify(error instanceof SyntaxError ? 'JSON 文稿格式不正确' : error.message)
    }
  }
  $('#history').onclick = () => {
    stopPlayback()
    history({
      play: (record, autoplay) => play(record, autoplay),
      reuse(record) {
        takes = [record]
        chosen = 0
        setMode(false)
        field.value = record.text
        if (session.info.voices.find(v => v.id === record.voice)) session.select(record.voice, !review)
        else notify('原音色已移除，请选择其他音色。')
        speed.value = tempo ? record.speed : 1
        tools.rate()
        voice()
        return true
      },
      remove(id) {
        if (player.id === id) player.clear()
        const selected = takes[chosen]
        takes = takes.filter(t => t.id !== id)
        chosen = Math.max(0, takes.indexOf(selected))
        if (!multi) showTakes()
        lines.forget(id)
        preserve()
      },
    })
  }
  document.addEventListener('keydown', event => {
    if ($('#modal').open || event.isComposing) return
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey) && !busy) {
      event.preventDefault()
      gen.click()
    } else if (event.key === 'Escape') {
      if (busy) gen.click()
      else preview.stop()
    } else if (event.code === 'Space' && event.target === document.body) {
      event.preventDefault()
      player.toggle()
    }
  })
  window.addEventListener('pagehide', () => {
    stopPlayback()
    if (busy) gen.click()
  })
  field.value = saved?.text ?? greeting
  speed.value = tempo ? saved?.speed ?? 1 : 1
  lines.rows = saved?.rows || []
  lines.gap = saved?.gap ?? 240
  let showBatch = Boolean(saved?.multi)
  if (review && saved?.reviewVoice) session.select(saved.reviewVoice, false)
  if (review && !saved) {
    try {
      const first = await lines.review(review)
      session.select(first.voice, false)
      speed.value = tempo ? first.speed : 1
      showBatch = true
    } catch (error) {
      notify(error.message)
    }
  }
  setMode(showBatch, false)
  tools.rate()
  tools.quantity(total)
  ready = true
  voice()
  if (multi && lines.complete) {
    const first = lines.rows[0]
    await play(first.takes[first.selected])
  }
}
