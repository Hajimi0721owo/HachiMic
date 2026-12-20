import { $, $$, escape, icon, api, download, notify } from './ui.js'

function createLine(text, sub = '') {
  return { text, sub, takes: [], selected: 0 }
}

function parseText(text) {
  const sentences = text.split(/(?:\r?\n)+|(?<=[。！？!?])(?![。！？!?])/u)
  const parts = []
  for (const sentence of sentences) {
    let tail = sentence.trim()
    while (tail.length > 300) {
      const head = tail.slice(0, 300)
      const stop = head.search(/[，、；,;\s][^，、；,;\s]*$/u)
      let split = stop > 80 ? stop + 1 : 300
      if (/[\uD800-\uDBFF]/.test(tail[split - 1])) split--
      parts.push(tail.slice(0, split).trim())
      tail = tail.slice(split).trim()
    }
    if (tail) parts.push(tail)
  }
  return parts
}

export class Script {
  constructor(root, play, create, changed) {
    this.root = root
    this.play = play
    this.create = create
    this.changed = changed
    this.rows = []
    this.gap = 240
  }

  fromText(text) {
    const previous = [...this.rows]
    const parts = parseText(text)
    if (parts.length > 80) throw new Error('每次最多生成 80 句，请分批导入。')
    this.rows = parts.map(part => {
      const match = previous.findIndex(row => row.text === part)
      if (match !== -1) return previous.splice(match, 1)[0]
      return createLine(part)
    })
    if (!this.rows.length) this.rows.push(createLine(''))
  }

  fromDocument(doc) {
    if (!Array.isArray(doc?.lines) || !doc.lines.length || doc.lines.length > 80) {
      throw new Error('文稿应有 1 到 80 条 lines。')
    }
    this.rows = doc.lines.map(line => {
      if (!line || typeof line.tts !== 'string' || line.tts.length > 300 ||
          typeof (line.sub ?? '') !== 'string' || line.sub?.length > 500) {
        throw new Error('文稿中的朗读文字或字幕不符合要求。')
      }
      return { ...createLine(line.tts, line.sub || ''), source: line.id }
    })
    if (Number.isInteger(doc.gap_ms) && doc.gap_ms >= 0 && doc.gap_ms <= 3000) this.gap = doc.gap_ms
  }

  async review(key) {
    const { groups } = await api('review', { id: key })
    const first = groups[0][0]
    this.gap = first.batch.gap_ms
    this.rows = groups.map(takes => {
      const best = Math.min(...takes.map(take => take.warnings.length))
      return {
        text: takes[0].text,
        sub: takes[0].batch.sub,
        source: takes[0].batch.source,
        takes,
        selected: takes.findIndex(take => take.warnings.length === best),
      }
    })
    if (this.rows.length < first.batch.length) {
      notify('这批配音尚未完成或有片段被删除，只展示已有的句子。')
    }
    return first
  }

  get text() {
    return this.rows.map(row => row.text).join('\n')
  }

  get duration() {
    const seconds = this.rows.reduce((sum, row) => sum + row.takes[row.selected].duration, 0)
    return seconds + (this.rows.length - 1) * this.gap / 1000
  }

  get complete() {
    return this.rows.length && this.rows.every(row => this.valid(row))
  }

  valid(row) {
    const take = row.takes[row.selected]
    return take && take.text === row.text.trim()
  }

  selections() {
    return this.rows.map(row => ({ id: row.takes[row.selected].id, sub: row.sub, source: row.source }))
  }

  async export(format) {
    if (!this.complete) throw new Error('请先生成每一句的配音。')
    const payload = { format, gap_ms: this.gap, lines: this.selections() }
    return await api('export', payload, true)
  }

  async listen() {
    const data = await this.export('wav')
    await this.play({ text: `整段试听 · ${this.rows.length} 句` }, true, data)
  }

  forget(id) {
    this.rows.forEach(row => {
      const chosen = row.takes[row.selected]
      row.takes = row.takes.filter(take => take.id !== id)
      row.selected = Math.max(row.takes.indexOf(chosen), 0)
    })
    if (this.rows.length) this.draw()
  }

  draw() {
    this.root.innerHTML = `<div class="line-stack">${this.rows.map((row, i) => `
      <div class="line-item" data-line="${i}">
        <div class="line-main">
          <span class="line-no">${String(i + 1).padStart(2, '0')}</span>
          <textarea rows="1" aria-label="第 ${i + 1} 句朗读稿" maxlength="300" placeholder="输入台词…">${escape(row.text)}</textarea>
          <button class="small redo" title="只生成这一句">${icon(row.takes.length ? 'refresh' : 'wave-sine', 16)}
          ${row.takes.length ? '重配' : '生成'}</button>
          <button class="tool drop" aria-label="删除第 ${i + 1} 句">${icon('x', 16)}</button>
        </div>
        <div class="line-meta">
          <button class="small caption">${icon('text-caption', 15)}字幕</button>
          <div class="take-list"></div>
        </div>
        <input class="subtitle" aria-label="第 ${i + 1} 句字幕" maxlength="500" placeholder="留空则与朗读稿相同" value="${escape(row.sub)}" ${row.sub ? '' : 'hidden'}>
      </div>`).join('')}</div>
      <div class="line-tools">
        <button class="quiet" id="extra-line">${icon('plus', 17)}加一句</button>
        <label>间隔 <input id="gap" type="number" min="0" max="3000" step="20" value="${this.gap}" aria-label="间隔毫秒"> ms</label>
      </div>
      <div class="line-export">
        <button class="light" id="listen-all">${icon('player-play', 15)}整段试听</button>
        <button class="light" id="srt">${icon('text-caption',17)}下载字幕</button>
        <button class="light" id="zip">${icon('file-zip', 17)}音频与字幕</button>
      </div>`
    $$('.line-item', this.root).forEach((el, index) => {
      const row = this.rows[index]
      const text = $('textarea', el)
      const resize = () => {
        text.style.height = 'auto'
        text.style.height = Math.max(32, text.scrollHeight) + 'px'
      }
      text.oninput = () => {
        row.text = text.value
        this.sync()
        resize()
      }
      resize()
      $('.drop', el).onclick = () => {
        this.rows.splice(index, 1)
        if (!this.rows.length) this.rows.push(createLine(''))
        this.draw()
      }
      $('.redo', el).onclick = () => this.create([row], true)
      const caption = $('.subtitle', el)
      $('.caption', el).setAttribute('aria-expanded', !caption.hidden)
      $('.caption', el).onclick = () => {
        caption.hidden = !caption.hidden
        $('.caption', el).setAttribute('aria-expanded', !caption.hidden)
        if (!caption.hidden) caption.focus()
      }
      caption.oninput = () => { row.sub = caption.value; this.changed() }
    })
    $('#gap').onchange = event => {
      this.gap = Math.min(3000, Math.max(0, Math.round(+event.target.value)))
      event.target.value = this.gap
      this.changed()
    }
    $('#extra-line').onclick = () => {
      if (this.rows.length >= 80) return notify('每次最多生成 80 句。')
      this.rows.push(createLine(''))
      this.draw()
      $$('.line-item textarea', this.root).at(-1).focus()
    }
    $('#listen-all').onclick = () => this.listen()
    $('#srt').onclick = async () => download(await this.export('srt'), 'HachiMic.srt')
    $('#zip').onclick = async () => download(await this.export('zip'), 'HachiMic.zip')
    this.sync()
  }

  sync() {
    $$('.line-item', this.root).forEach((el, index) => {
      const row = this.rows[index]
      const list = $('.take-list', el)
      $('.redo', el).innerHTML = row.takes.length ? `${icon('refresh', 16)}重配` : `${icon('wave-sine', 16)}生成`
      if (row.takes.length && !this.valid(row)) {
        list.textContent = '朗读稿已修改，需重新生成'
        return
      }
      list.innerHTML = row.takes.map((take, i) => `
        <button class="small ${row.selected === i ? 'chosen' : ''}" aria-pressed="${row.selected === i}">
          ${icon('player-play', 12)}${String.fromCharCode(65 + i)} · ${take.duration.toFixed(1)}s
          ${take.warnings.length ? icon('alert-circle', 14) : ''}</button>`).join('')
      $$('button', list).forEach((button, i) => {
        button.title = row.takes[i].warnings.join(' · ') || '选用并试听'
        button.onclick = () => {
          row.selected = i
          this.sync()
          this.play(row.takes[i], true)
        }
      })
    })
    $('.line-export', this.root).hidden = !this.complete
    this.changed()
  }
}
