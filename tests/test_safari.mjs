// Run with Node 22.7+. No real audio or server.
import assert from 'node:assert/strict'
import test from 'node:test'

globalThis.localStorage = { getItem: () => null }
globalThis.sessionStorage = { getItem: () => 'on' }
globalThis.document = { hidden: false, querySelector: () => ({}) }
const { SafariSpeech } = await import('../web/safari.js')
const { SpeechStream } = await import('../web/stream.js')
const { isSafari, streaming } = await import('../web/preview.js')
const { session } = await import('../web/ui.js')
session.info = { cuda_preview: true }
const vendor = 'Apple Computer, Inc.'
const safari = { vendor, userAgent: 'Version/18.0 Mobile/15E148 Safari/604.1' }
const options = { answer: {} }

function fixture() {
  const calls = []
  const players = []
  const events = []
  const cache = {}
  const routes = {
    render: () => Response.json({ id: 'j' }),
    job: () => Response.json({ state: 'done', result: { id: 'j' } }),
    'audio/j': () => new Response('mock'),
    cancel: () => Response.json({}),
  }
  globalThis.fetch = async (path, { body }) => {
    const route = path.slice(5)
    calls.push(route)
    return routes[route](body && JSON.parse(body))
  }
  globalThis.Audio = class {
    constructor() { players.push(this) }
    async play() {}
    pause() { this.paused = true }
    removeAttribute() {}
    load() {}
  }
  const change = (...event) => events.push(event)
  const turn = () => new SafariSpeech(change, cache)
  return { calls, players, events, routes, change, turn }
}

test('Safari disables streaming including remembered CUDA opt-in', () => {
  Object.defineProperty(globalThis, 'navigator', { value: safari, configurable: true })
  assert.ok(isSafari())
  assert.equal(streaming(), false)
  assert.ok(isSafari({ vendor, userAgent: 'Version/27.2 Safari/605.1.15' }))
  for (const name of ['FxiOS', 'EdgiOS', 'CriOS', 'Chrome', 'Chromium']) {
    assert.ok(!isSafari({ vendor, userAgent: name + ' ' + safari.userAgent }))
  }
  Object.defineProperty(globalThis, 'navigator', { value: { vendor: 'Google Inc.' } })
  assert.equal(streaming(), true)
})

test('stop before render returns cancels the late job, no playback', async () => {
  const { turn, calls, events, players } = fixture()
  const first = turn()
  const done = first.speak('第一句', 'kimi', options)
  first.stop()
  await done
  assert.deepEqual(calls, ['render', 'cancel'])
  assert.deepEqual(events, [['loading', 0], ['stopped', 0]])
  assert.equal(players.length, 0)
})

test('stop while fetching WAV discards late bytes', async () => {
  const { routes, turn, events, players } = fixture()
  const first = turn()
  routes['audio/j'] = () => {
    first.stop()
    return new Response('mock')
  }
  await first.speak('第一句', 'kimi', options)
  assert.equal(events.at(-1)[0], 'stopped')
  assert.equal(players.length, 0)
})

test('blocked autoplay, synchronous replay, interrupt, stale end, replay and switch voice', async () => {
  const { turn, calls, players, events } = fixture()
  Audio.prototype.play = async () => { throw new DOMException('', 'NotAllowedError') }
  await turn().speak('第二句', 'kimi', options)
  assert.deepEqual(events.at(-1), ['ready', 0])
  let started = false
  Audio.prototype.play = async () => { started = true }
  const second = turn()
  const pending = second.speak('第二句', 'kimi', options)
  assert.ok(started)
  await pending
  const late = players[1].onended
  players[1].currentTime = 0.73
  second.stop()
  late()
  assert.deepEqual(events.at(-1), ['stopped', 730])
  assert.ok(players[1].paused)
  await turn().speak('第二句', 'kimi', options)
  players[2].currentTime = 2
  players[2].onended()
  assert.deepEqual(events.at(-1), ['finished', 2000])
  assert.deepEqual(calls, ['render', 'job', 'audio/j'])
  await turn().speak('第二句', 'other', options)
  players[3].onended()
  assert.equal(calls.filter(x => x === 'render').length, 2)
})

test('cancel while play promise pending suppresses late resolution', async () => {
  const { turn, events } = fixture()
  const first = turn()
  Audio.prototype.play = async () => first.stop()
  await first.speak('第三句', 'kimi', options)
  assert.deepEqual(events, [['loading', 0], ['stopped', 0]])
})

test('other browsers still start PCM before completion', async () => {
  const { change, events, routes, calls } = fixture()
  let source
  globalThis.AudioContext = class {
    state = 'running'
    currentTime = 1
    createBuffer() { return { duration: 1, copyToChannel() {} } }
    createBufferSource() { return source = { connect() {}, start() {} } }
  }
  routes['stream/j'] = () => new Response('{"pcm":"AAAAAA=="}\n{"state":"done"}\n')
  await new SpeechStream(change).speak('第四句', 'kimi')
  assert.deepEqual(calls, ['render', 'stream/j'])
  assert.equal(events.at(-1)[0], 'playing')
  source.onended()
  assert.equal(events.at(-1)[0], 'finished')
})

test('cancel during server generation sends one cancellation and ignores polling', async () => {
  const { turn, calls, players, routes, events } = fixture()
  const first = turn()
  routes.job = () => {
    first.stop()
    return Response.json({ state: 'generating' })
  }
  await first.speak('第五句', 'kimi', options)
  assert.deepEqual(calls, ['render', 'job', 'cancel'])
  assert.deepEqual(events, [['loading', 0], ['stopped', 0]])
  assert.equal(players.length, 0)
})

test('a stalled play promise fails once and late resolution stays silent', async t => {
  const { turn, events, players } = fixture()
  let timeout, resume
  t.mock.method(globalThis, 'setTimeout', (callback, ms) => {
    if (ms === 15000) timeout = callback
    return 0
  })
  Audio.prototype.play = () => new Promise(resolve => {
    resume = resolve
    queueMicrotask(() => {
      timeout()
      resume()
    })
  })
  await turn().speak('第六句', 'kimi', options)
  assert.equal(players[0].paused, true)
  assert.deepEqual(events, [['loading', 0], ['failed', 0]])
})
