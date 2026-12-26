import { session } from './ui.js'

export function isSafari({ vendor, userAgent } = navigator) {
  return vendor === 'Apple Computer, Inc.' && /Version\/.*Safari\//.test(userAgent)
    && !/CriOS|FxiOS|EdgiOS|OPiOS|Chrome|Chromium/.test(userAgent)
}

const key = 'voice-stream-preview'

export function streaming() {
  return !isSafari() && session.info.cuda_preview && sessionStorage.getItem(key) === 'on'
}

// A tab remembers its own choice. The server decides eligibility for every job.
export function previewOption(anchor, stop, rate = null) {
  if (isSafari() || !session.info.cuda_preview) return
  const row = document.createElement('div')
  row.className = 'preview-option'
  row.innerHTML = `<label><input type="checkbox" role="switch" aria-describedby="preview-detail">
      <span aria-hidden="true"></span>流式试听</label>
    <small id="preview-detail" role="status"></small>`
  anchor.before(row)
  const input = row.querySelector('input')
  const detail = row.querySelector('small')
  const sync = () => {
    input.checked = streaming()
    input.disabled = Boolean(rate && +rate.value !== 1)
    detail.textContent = input.disabled ? '变速时完整合成，调回原速可用'
      : input.checked ? '边合成边听，仅本标签页生效。正式导出仍完整合成'
        : '原速试听和对话可提前出声，不影响正式导出'
  }
  input.onchange = () => {
    stop()
    sessionStorage.setItem(key, input.checked ? 'on' : 'off')
    sync()
  }
  rate?.addEventListener('input', () => { stop(); sync() })
  sync()
  return sync
}
