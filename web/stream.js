import { api, notify } from './ui.js'
import { unlock, unlockPlayer } from './audio.js'

const IS_SAFARI = /^((?!chrome|android).)*safari/i.test(navigator.userAgent)

function pcmToWavBlob(chunks, rate = 24000) {
  let total = 0
  for (const chunk of chunks) total += chunk.byteLength
  const header = new ArrayBuffer(44)
  const view = new DataView(header)
  const bytes = new Uint8Array(header)
  const label = (at, str) => bytes.set(new TextEncoder().encode(str), at)
  label(0, 'RIFF')
  view.setUint32(4, 36 + total, true)
  label(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  label(36, 'data')
  view.setUint32(40, total, true)
  return new Blob([header, ...chunks], { type: 'audio/wav' })
}

// A turn owns its scheduled sources. Stop them before asking the server to cancel.
export class SpeechStream {
  constructor(change) {
    this.change = change
    this.sources = new Set()
    this.controller = new AbortController()
    this.started = 0
    this.next = 0
    this.chunks = []
    this.player = null
    this.url = null
  }

  async speak(text, voice, { preview = false, seed } = {}) {
    this.context = unlock()
    this.change('loading', 0)
    try {
      this.job = await api('render', { voice, text, temporary: true, seed, stream_preview: preview })
      if (this.done) return this.cancelJob()
      const reply = await fetch('/api/stream/' + this.job.id, {
        headers: { 'X-Voice-Studio': '1' }, signal: this.controller.signal,
      })
      if (!reply.ok) throw new Error('语音播放暂时不可用。')
      const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader()
      let pending = ''
      let result
      while (!this.done) {
        const { value, done } = await reader.read()
        if (done) break
        pending += value
        const messages = pending.split('\n')
        pending = messages.pop()
        for (const line of messages) {
          const message = JSON.parse(line)
          if (message.pcm) {
            if (IS_SAFARI) this.chunks.push(Uint8Array.from(atob(message.pcm), c => c.charCodeAt(0)))
            else this.schedule(message.pcm)
          } else result = message
        }
      }
      if (this.done) return
      if (result?.state !== 'done') throw new Error(result?.error || '语音中断，请点击重播。')
      if (preview && result.result?.delivery !== 'stream') notify('本次按段播放，流式试听需要兼容的显卡和足够的参考音。')
      this.complete = true
      if (IS_SAFARI) await this.playSafari()
      else this.checkEnd()
    } catch (error) {
      if (this.done) return
      this.stop('failed')
      notify(error.message)
    }
  }

  async playSafari() {
    if (this.done) return
    const blob = pcmToWavBlob(this.chunks)
    this.chunks = []
    this.url = URL.createObjectURL(blob)
    const audio = unlockPlayer()
    this.player = audio
    audio.onended = () => {
      if (this.player !== audio || this.done) return
      const ms = this.elapsed()
      this.done = true
      this.cleanupPlayer()
      this.change('finished', ms)
    }
    audio.onerror = () => {
      if (this.player !== audio || this.done) return
      this.stop('failed')
      notify('播放失败，请点击重播。')
    }
    audio.src = this.url
    try {
      await audio.play()
      if (this.done) return
      this.started = performance.now()
      this.change('playing', 0)
    } catch (error) {
      if (this.done) return
      if (error?.name === 'NotAllowedError') throw new Error('浏览器暂停了声音，点击重播即可。')
      throw new Error('播放失败，请检查声音输出设备后重试。')
    }
  }

  cleanupPlayer() {
    if (this.player) {
      this.player.onended = null
      this.player.onerror = null
      this.player.pause()
      this.player = null
    }
    if (this.url) {
      URL.revokeObjectURL(this.url)
      this.url = null
    }
  }

  schedule(base64) {
    if (this.done) return
    if (this.context.state !== 'running') throw new Error('浏览器暂停了声音，点击重播即可。')
    const data = Uint8Array.from(atob(base64), c => c.charCodeAt(0))
    const samples = new Int16Array(data.buffer)
    const buffer = this.context.createBuffer(1, samples.length, 24000)
    buffer.copyToChannel(Float32Array.from(samples, value => value / 32768), 0)
    const source = this.context.createBufferSource()
    source.buffer = buffer
    source.connect(this.context.destination)
    source.onended = () => {
      this.sources.delete(source)
      this.checkEnd()
    }
    this.sources.add(source)
    this.next = Math.max(this.next, this.context.currentTime + 0.03)
    if (!this.started) {
      this.started = this.next
      this.change('playing', 0)
    }
    source.start(this.next)
    this.next += buffer.duration
  }

  elapsed() {
    if (IS_SAFARI) {
      if (!this.started) return 0
      const ms = this.player ? Math.round((this.player.currentTime || 0) * 1000) : Math.round(performance.now() - this.started)
      return Math.max(0, ms)
    }
    if (!this.started) return 0
    const time = Math.min(this.next, this.context.currentTime) - this.started
    return Math.max(0, Math.round(time * 1000))
  }

  checkEnd() {
    if (this.complete && !this.sources.size && !this.done) {
      this.done = true
      this.change('finished', this.elapsed())
    }
  }

  async cancelJob() {
    try {
      await api('cancel', { id: this.job.id })
    } catch (error) {
      notify(error.message)
    }
  }

  stop(state = 'stopped') {
    if (this.done) return
    // Read the media position before cleanup clears the Safari player.
    const ms = this.elapsed()
    this.done = true
    this.chunks = []
    this.cleanupPlayer()
    for (const source of this.sources) source.stop()
    this.sources.clear()
    this.controller.abort()
    this.change(state, ms)
    if (this.job && !this.complete) this.cancelJob()
  }
}
