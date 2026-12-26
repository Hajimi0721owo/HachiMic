import { api, wait, requestSound, notify, icon, session } from './ui.js'
import { isSafari, streaming } from './preview.js'

let context
let player
let playerPrimed = false
let silentUrl

function silentBlobUrl() {
  if (!silentUrl) {
    const raw = Uint8Array.from(atob('UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA'), c => c.charCodeAt(0))
    silentUrl = URL.createObjectURL(new Blob([raw], { type: 'audio/wav' }))
  }
  return silentUrl
}

export function unlock() {
  context ||= new AudioContext()
  if (context.state === 'suspended') context.resume()
  unlockPlayer()
  return context
}

export function unlockPlayer() {
  player ||= new Audio()
  if (!playerPrimed) {
    playerPrimed = true
    const url = silentBlobUrl()
    player.src = url
    player.play().then(() => {
      if (player.src === url) player.pause()
    }).catch(() => { playerPrimed = false })
  }
  return player
}

export async function decode(blob) {
  const buffer = await blob.arrayBuffer()
  try {
    const decoder = new OfflineAudioContext(1, 1, 24000)
    return await decoder.decodeAudioData(buffer)
  } catch {
    throw new Error('无法读取这段音频，请试试 WAV、MP3 或 M4A。')
  }
}

export function durationCheck(seconds, min, max) {
  if (!seconds || seconds < min || seconds > max + 0.05) {
    throw new Error(`请使用 ${min} 至 ${max} 秒的音频。`)
  }
}

export async function asWav(buffer) {
  const rate = 24000
  const render = new OfflineAudioContext(1, Math.round(buffer.duration * rate), rate)
  const source = render.createBufferSource()
  source.buffer = buffer
  source.connect(render.destination)
  source.start()
  const pcm = (await render.startRendering()).getChannelData(0)
  const bytes = new Uint8Array(44 + pcm.length * 2)
  const view = new DataView(bytes.buffer)
  const label = (at, str) => bytes.set(new TextEncoder().encode(str), at)
  const short = (at, n) => view.setUint16(at, n, true)
  const long = (at, n) => view.setUint32(at, n, true)
  label(0, 'RIFF')
  long(4, bytes.length - 8)
  label(8, 'WAVEfmt ')
  long(16, 16)
  short(20, 1)
  short(22, 1)
  long(24, rate)
  long(28, rate * 2)
  short(32, 2)
  short(34, 16)
  label(36, 'data')
  long(40, bytes.length - 44)
  pcm.forEach((sample, index) => {
    short(44 + index * 2, Math.round(Math.min(1, Math.max(-1, sample)) * 32767))
  })
  let binary = ''
  for (let i = 0; i < bytes.length; i += 16384) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 16384))
  }
  return btoa(binary)
}

export class Capture {
  constructor() {
    this.release = () => {
      if (document.hidden) this.abort()
    }
  }

  async begin(limit, update, finish, cancelled) {
    unlock()
    if (!navigator.mediaDevices || !window.MediaRecorder) {
      throw new Error('请在新版 Edge、Chrome 或 Safari 中授权麦克风，也可以导入音频。')
    }
    this.aborted = false
    this.cancelled = cancelled
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      })
    } catch (error) {
      const denied = error.name === 'NotAllowedError'
      throw new Error(denied ? '未获麦克风权限，请在浏览器和系统设置中允许录音。' : '麦克风不可用，请确认输入设备。')
    }
    if (this.aborted || document.hidden) {
      this.abort()
      return
    }
    try {
      this.recorder = new MediaRecorder(this.stream)
      const data = []
      this.recorder.ondataavailable = e => { if (e.data.size) data.push(e.data) }
      this.recorder.onstop = () => {
        this.close()
        if (!this.aborted) finish(new Blob(data, { type: this.recorder.mimeType }))
      }
      this.recorder.onerror = () => {
        this.abort()
        notify('录音中断，请检查麦克风。')
      }
      this.recorder.start()
      const start = performance.now()
      this.captureContext = new AudioContext()
      const analyser = this.captureContext.createAnalyser()
      this.input = this.captureContext.createMediaStreamSource(this.stream)
      this.input.connect(analyser)
      const frame = new Float32Array(analyser.fftSize)
      document.addEventListener('visibilitychange', this.release)
      this.timer = setInterval(() => {
        analyser.getFloatTimeDomainData(frame)
        const rms = Math.sqrt(frame.reduce((sum, x) => sum + x * x, 0) / frame.length)
        const elapsed = (performance.now() - start) / 1000
        update(elapsed, Math.min(1, rms * 6))
        if (elapsed >= limit - 0.18) this.stop()
      }, 60)
    } catch {
      this.close()
      throw new Error('未能开始录音，请重试或导入文件。')
    }
  }

  close() {
    clearInterval(this.timer)
    this.input?.disconnect()
    this.input = null
    this.captureContext?.close().catch(() => {})
    this.captureContext = null
    this.stream?.getTracks().forEach(track => track.stop())
    document.removeEventListener('visibilitychange', this.release)
  }

  stop() {
    if (this.recorder?.state === 'recording') this.recorder.stop()
    this.close()
  }

  abort() {
    this.aborted = true
    this.stop()
    this.cancelled?.()
  }
}

export class Render {
  async cancel() {
    this.cancelled = true
    if (this.job && !this.cancelSent) {
      this.cancelSent = true
      await api('cancel', { id: this.job.id })
    }
  }

  async run(options, update = () => {}) {
    this.job = await api('render', options)
    const states = { queued: '排队中', loading: '正在加载模型', generating: '正在合成', checking: '核对读音' }
    const start = Date.now()
    const deadline = start + (session.info?.render_timeout || 300) * 1000
    while (!this.cancelled && Date.now() < deadline) {
      const status = await api('job', { id: this.job.id })
      if (status.state === 'done') return status.result
      if (status.state === 'failed') throw new Error(status.error)
      if (status.state === 'cancelled') throw new Error('已停止合成')
      update(states[status.state], Math.floor((Date.now() - start) / 1000))
      await wait(200)
    }
    const reason = this.cancelled ? '已停止合成' : '合成超时，请缩短文稿后重试。'
    await this.cancel()
    throw new Error(reason)
  }
}

export class Preview {
  state(loading) {
    const { button } = this
    const label = loading ? '停止合成' : '停止试听'
    const glyph = icon(loading ? 'loader-2' : 'player-stop', 17)
    button.setAttribute('aria-label', label)
    button.title = label
    button.dataset.state = loading ? 'loading' : 'playing'
    const target = button.querySelector('.audition-icon')
    const text = button.querySelector('.sample-label')
    if (text) text.textContent = '停止'
    if (target) target.innerHTML = glyph
    else button.innerHTML = glyph + (loading ? '合成中' : '停止')
  }

  stop() {
    this.ticket = null
    this.waitForClick = false
    if (this.button) {
      this.button.disabled = false
      this.button.innerHTML = this.label
      this.button.title = this.title
      if (this.accessible) this.button.setAttribute('aria-label', this.accessible)
      else this.button.removeAttribute('aria-label')
      delete this.button.dataset.state
    }
    this.player?.pause()
    this.player = null
    this.stream?.stop()
    this.stream = null
    if (this.url) URL.revokeObjectURL(this.url)
    this.url = null
    this.render?.cancel().catch(error => notify(error.message))
    this.render = null
    this.button = null
  }

  async startPlayer(ticket) {
    this.state(false)
    this.waitForClick = false
    try {
      await this.player.play()
      if (ticket === this.ticket) this.update?.('正在试听')
    } catch (error) {
      if (ticket !== this.ticket) return
      if (error.name !== 'NotAllowedError') {
        this.stop()
        notify('播放失败，请检查声音输出设备后重试。')
        return
      }
      // A slow render can outlive a browser's user activation. Reuse the same audio.
      this.waitForClick = true
      this.button.innerHTML = icon('player-play', 17) + '点此播放'
      this.button.setAttribute('aria-label', '点此播放')
      this.button.title = '点此播放'
      this.update?.('已合成，点击播放后即可保存')
    }
  }

  async play(button, id, text, { transcript, finished, update, speed = 1 } = {}) {
    const wasPlaying = this.button === button
    if (wasPlaying && this.waitForClick) return this.startPlayer(this.ticket)
    this.stop()
    if (wasPlaying) return
    if (!isSafari()) unlock()
    const ticket = Symbol()
    this.ticket = ticket
    this.button = button
    this.update = update
    this.label = button.innerHTML
    this.title = button.title
    this.accessible = button.getAttribute('aria-label')
    this.state(true)
    try {
      if (streaming() && !transcript && !id.startsWith('draft-') && speed === 1) {
        const { SpeechStream } = await import('./stream.js')
        if (ticket !== this.ticket) return
        this.stream = new SpeechStream(state => {
          if (ticket !== this.ticket) return
          if (state === 'playing') this.state(false)
          if (['failed', 'finished'].includes(state)) {
            this.stop()
            if (state === 'finished') finished?.()
          }
        })
        await this.stream.speak(text, id, { preview: true, seed: 13 })
        return
      }
      const cached = this.last?.id === id && this.last.text === text && this.last.speed === speed
      let data = cached && !transcript ? this.last.data : null
      if (!data) {
        this.render = new Render()
        const record = await this.render.run(
          { voice: id, text, transcript, speed, temporary: true, seed: 13 },
          (state, seconds) => { if (ticket === this.ticket) update?.(state, seconds) },
        )
        if (ticket !== this.ticket) return
        this.render = null
        data = await requestSound(record.id)
      }
      if (ticket !== this.ticket) return
      if (!transcript) this.last = { id, text, speed, data }
      this.url = URL.createObjectURL(data)
      this.player = new Audio(this.url)
      this.player.onended = () => {
        if (ticket !== this.ticket) return
        this.stop()
        finished?.()
      }
      await this.startPlayer(ticket)
    } catch (error) {
      if (ticket === this.ticket) {
        this.stop()
        notify(error.message)
      }
    }
  }
}
