export const $ = (selector, parent = document) => parent.querySelector(selector)
export const $$ = (selector, parent = document) => [...parent.querySelectorAll(selector)]
export const wait = ms => new Promise(resolve => setTimeout(resolve, ms))

export function cli(args) {
  const entry = session.info.platform === 'windows' ? '.\\voice.cmd' : './voice'
  return `${entry} ${args}`
}

export function escape(value) {
  const element = document.createElement('span')
  element.textContent = String(value)
  return element.innerHTML.replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

export function icon(name, size = 20) {
  return `<svg class="icon" aria-hidden="true" width="${size}" height="${size}"><use href="/art/icons.svg#${name}"/></svg>`
}

export function tool(id, name, label, extra = '') {
  return `<button type="button" class="tool ${extra}" id="${id}" title="${label}" aria-label="${label}">${icon(name)}</button>`
}

export function formatTime(seconds) {
  const n = Math.max(0, Math.floor(seconds || 0))
  return [Math.floor(n / 60), n % 60].map(x => String(x).padStart(2, '0')).join(':')
}

let timer
export function notify(message, action) {
  clearTimeout(timer)
  const toast = $('#toast')
  const modal = $('#modal')
  if (modal.open) {
    let messageBox = $('.notification', modal)
    if (!messageBox) {
      messageBox = document.createElement('p')
      messageBox.className = 'notification'
      messageBox.setAttribute('role', 'alert')
      modal.appendChild(messageBox)
    }
    messageBox.textContent = message
    toast.hidden = true
    timer = setTimeout(() => messageBox.remove(), 4500)
    return
  }
  toast.textContent = message
  if (action) {
    const button = document.createElement('button')
    button.textContent = action.name
    button.onclick = () => {
      toast.hidden = true
      action.run()
    }
    toast.append(button)
  }
  toast.hidden = false
  timer = setTimeout(() => { toast.hidden = true }, action ? 6500 : 4600)
}

export async function api(route, data, binary = false) {
  const init = { headers: { 'X-Voice-Studio': '1' }, signal: AbortSignal.timeout(90000) }
  if (data !== undefined) {
    init.method = 'POST'
    init.body = JSON.stringify(data)
    init.headers['Content-Type'] = 'application/json'
  }
  if (['end', 'remove', 'cancel'].includes(route)) init.keepalive = true
  let response
  try {
    response = await fetch('/api/' + route, init)
  } catch {
    throw new Error('工作室暂时没有响应，请稍后重试或重新启动。')
  }
  if (!response.ok) {
    const error = response.headers.get('Content-Type')?.includes('json') ? await response.json() : null
    throw new Error(error?.error || '操作失败，请稍后再试。')
  }
  return binary ? response.blob() : response.json()
}

export function download(blob, name) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60000)
}

export function requestSound(id) {
  return api('audio/' + id, undefined, true)
}

export function voiceName(id, name) {
  if (id === 'kimi') {
    return session.info?.voices.find(voice => voice.id === id)?.name || name
  }
  return name
}

export function avatar(voice) {
  const preset = voice?.preset || voice?.id === 'kimi'
  return `<div class="avatar monogram${preset ? ' preset' : ''}" aria-hidden="true">
    ${icon(preset ? 'user' : 'microphone-2', 30)}</div>`
}

export function dialog(title, content, config = {}) {
  const modal = $('#modal')
  if (modal.open) modal.close()
  modal.className = config.className || ''
  modal.innerHTML = `<div class="modal-head"><h2 id="modal-title">${title}</h2>
    ${tool('close-modal', 'x', '关闭')}</div><div class="modal-body">${content}</div>`
  modal.setAttribute('aria-labelledby', 'modal-title')
  modal.addEventListener('close', () => config.onClose?.(), { once: true })
  $('#close-modal').onclick = () => modal.close()
  modal.onclick = event => {
    if (event.target !== modal) return
    const rect = modal.getBoundingClientRect()
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) modal.close()
  }
  modal.showModal()
  return modal
}

export function confirmDelete(title, message, action) {
  const modal = dialog(title, `<p>${escape(message)}</p><div class="actions end">
    <button class="light" id="keep">取消</button><button class="primary danger" id="delete">确认删除</button></div>`)
  $('#keep').onclick = () => modal.close()
  $('#delete').onclick = async () => {
    $('#delete').disabled = true
    try {
      await action()
      modal.close()
    } catch (error) {
      $('#delete').disabled = false
      notify(error.message)
    }
  }
}

export function codeCopy(container, text) {
  container.innerHTML = `<code>${escape(text)}</code><button class="tool" aria-label="复制命令">${icon('copy', 17)}</button>`
  $('button', container).onclick = async () => {
    await navigator.clipboard.writeText(text)
    notify('已复制')
  }
}

export const session = {
  info: null,
  voiceId: localStorage.getItem('voiceId'),
  get selected() {
    const voices = this.info.voices
    return voices.find(item => item.id === this.voiceId) || voices[0]
  },
  select(voiceId, remember = true) {
    this.voiceId = voiceId
    if (remember) localStorage.setItem('voiceId', voiceId)
  },
  async refresh() {
    this.info = await api('status')
  },
}

export function picker(onSelect, options = {}) {
  function selected(id) {
    session.select(id, options.remember !== false)
    onSelect()
  }
  async function enroll() {
    const { newVoice } = await import('./voices.js')
    newVoice(false, result => selected(result.id))
  }
  if (!session.info.voices.length) return enroll()
  const items = session.info.voices.map(voice => `
    <button type="button" class="pick-voice" data-id="${voice.id}" aria-pressed="${voice.id === session.selected?.id}">
      ${avatar(voice)}<strong>${escape(voice.name)}</strong>
      ${voice.id === session.selected?.id ? icon('check') : ''}
    </button>`)
  const popup = dialog('选择音色', `<div class="pick-list">${items.join('')}
    <button class="add-voice">${icon('plus')}新建音色</button></div>`)
  $('.add-voice', popup).onclick = () => {
    popup.addEventListener('close', enroll, { once: true })
    popup.close()
  }
  $$('.pick-voice', popup).forEach(button => {
    button.onclick = () => {
      popup.close()
      selected(button.dataset.id)
    }
  })
}
