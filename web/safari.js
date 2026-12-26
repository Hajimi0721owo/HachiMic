import { Render } from './audio.js'
import { notify, requestSound } from './ui.js'

// One instance per attempt. Only the most recent answer's WAV survives a retry.
export class SafariSpeech {
  constructor(change, cache) {
    this.change = change
    this.cache = cache
  }

  async speak(text, voice, { answer }) {
    this.change('loading', 0)
    try {
      if (this.cache.answer !== answer || this.cache.voice !== voice) {
        this.render = new Render()
        const record = await this.render.run({ voice, text, temporary: true })
        if (this.done) return
        this.render = null
        const blob = await requestSound(record.id)
        if (this.done) return
        Object.assign(this.cache, { answer, voice, blob })
      }
      if (document.hidden) return this.stop()

      // Keep replay synchronous up to play() so the click is still a user gesture.
      this.url = URL.createObjectURL(this.cache.blob)
      this.player = new Audio(this.url)
      this.player.onended = () => this.stop('finished')
      this.player.onerror = () => this.fail()
      this.timer = setTimeout(() => this.fail(), 15000)
      await this.player.play()
      if (this.done) return
      clearTimeout(this.timer)
      this.change('playing', 0)
    } catch (error) {
      if (this.done) return
      if (this.player && error.name === 'NotAllowedError') return this.stop('ready')
      this.fail(this.player ? undefined : error.message)
    }
  }

  fail(message) {
    if (this.done) return
    if (this.player) this.cache.answer = null
    this.stop('failed')
    notify(message || '语音未能播放，请检查输出设备后点击重播。')
  }

  stop(state = 'stopped') {
    if (this.done) return
    this.done = true
    clearTimeout(this.timer)
    const elapsed = Math.round((this.player?.currentTime || 0) * 1000)
    if (this.player) {
      this.player.onended = this.player.onerror = null
      this.player.pause()
      this.player.removeAttribute('src')
      this.player.load()
    }
    if (this.url) URL.revokeObjectURL(this.url)
    this.render?.cancel().catch(() => {})
    this.change(state, elapsed)
  }
}
