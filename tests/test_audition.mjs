// Browser request regression tests. No real recordings, audio output or model needed.
import assert from 'node:assert/strict'
import test from 'node:test'

let stream = false
globalThis.localStorage = { getItem: () => null }
globalThis.sessionStorage = { getItem: () => stream ? 'on' : 'off' }
globalThis.AudioContext = class { state = 'running' }
globalThis.Audio = class { async play() {} pause() {} }
const { Preview } = await import('../web/audio.js')
const { session } = await import('../web/ui.js')
session.info = { greeting: '统一欢迎词', cuda_preview: true }

function fixture() {
  const requests = []
  const preview = new Preview()
  const button = { dataset: {}, getAttribute() {}, setAttribute() {}, removeAttribute() {}, querySelector() {} }
  globalThis.fetch = async (path, init) => {
    switch (path) {
      case '/api/render':
        requests.push(JSON.parse(init.body))
        return Response.json({ id: 'j' })
      case '/api/job': return Response.json({ state: 'done', result: { id: 'j' } })
      case '/api/audio/j': return new Response('mock')
      case '/api/stream/j':
        return new Response(JSON.stringify({ state: 'done', result: { delivery: 'stream' } }) + '\n')
      default: throw Error('Unexpected route ' + path)
    }
  }
  const play = async (audition, enabled = false) => {
    stream = enabled
    await preview.playVoice(button, { id: 'voice', audition })
    preview.stop()
  }
  return { play, requests }
}

test('normal and streaming preview use the same selected script, language and take', async () => {
  const { play, requests } = fixture()
  for (const [language, scene, text, seed] of [
    ['Japanese', '吐槽', 'えっ、また？', 13], ['Chinese', '日常', '你回来啦。', 13],
  ]) {
    const common = { voice: 'voice', language, text, seed, temporary: true }
    await play({ language, scene, text })
    await play({ language, scene, text }, true)
    assert.deepEqual(requests.splice(0), [{ ...common, speed: 1 }, { ...common, stream_preview: true }])
  }
})

test('identical characters in different languages or scenes never reuse stale audio', async () => {
  const { play, requests } = fixture()
  const line = { language: 'Japanese', scene: '日常', text: '明日' }
  await play(line)
  await play(line)
  assert.equal(requests.length, 1)
  await play({ ...line, language: 'Chinese' })
  await play({ ...line, language: 'Chinese', scene: '疲惫' })
  assert.equal(requests.length, 3)
})
