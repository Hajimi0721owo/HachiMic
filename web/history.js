import { $, $$, api, dialog, download, escape, icon, notify, requestSound, voiceName } from './ui.js'

export async function history(options) {
  const modal = dialog('历史记录', `<div id="history-list" class="history">正在读取…</div>`, {
    className: 'history-sheet',
  })
  const list = $('#history-list')
  let start = 0
  async function load() {
    const { items, total } = await api('history', { start, count: 20 })
    if (!modal.open) return
    if (!items.length && start) {
      start = Math.max(0, start - 20)
      return load()
    }
    if (!items.length) {
      list.innerHTML = '<p class="empty">还没有配音记录</p>'
      return
    }
    list.innerHTML = items.map((item, index) => `
      <div class="history-row">
        <button class="tool" data-do="play" aria-label="播放第 ${index + 1} 条">${icon('player-play', 17)}</button>
        <div class="history-info">
          <b>${escape(item.text)}</b>
          <span>${escape(voiceName(item.voice, item.name))} · ${item.duration.toFixed(1)}s · ${item.speed}× · ${new Date(item.created * 1000).toLocaleString('zh-CN', { hour12: false })}</span>
          ${item.warnings.length ? `<small>${escape(item.warnings.join(' · '))}</small>` : ''}
        </div>
        <button class="quiet" data-do="use">${item.batch ? '整组' : '复用'}</button>
        <button class="tool" data-do="save" aria-label="下载配音">${icon('download', 18)}</button>
        <button class="tool" data-do="remove" aria-label="删除配音">${icon('trash', 17)}</button>
      </div>`).join('') + `<div class="history-foot">
        <span>仅存于本地 · 共 ${total} 条</span>
        <div><button class="tool" id="prev" aria-label="上一页" ${start ? '' : 'disabled'}>${icon('chevron-left')}</button>
        <button class="tool" id="next" aria-label="下一页" ${start + items.length >= total ? 'disabled' : ''}>${icon('chevron-right')}</button></div></div>`
    $('#prev').onclick = () => { start -= 20; load() }
    $('#next').onclick = () => { start += 20; load() }
    $$('.history-row', list).forEach((row, i) => {
      const item = items[i]
      $('[data-do=play]', row).onclick = () => {
        modal.close()
        options.play(item, true)
      }
      $('[data-do=use]', row).onclick = () => {
        if (item.batch) return location.assign('/?review=' + item.batch.key)
        if (!options.reuse(item)) return
        modal.close()
      }
      $('[data-do=save]', row).onclick = async () =>
        download(await requestSound(item.id), 'HachiMic-' + item.id.slice(0, 8) + '.wav')
      $('[data-do=remove]', row).onclick = () => {
        row.innerHTML = `<b>永久删除这段配音？</b><div class="actions">
          <button class="quiet">取消</button><button class="light danger">删除</button></div>`
        $('.quiet', row).onclick = load
        $('.danger', row).onclick = async () => {
          await api('delete', { id: item.id })
          options.remove(item.id)
          notify('配音已删除')
          await load()
        }
      }
    })
  }
  await load()
}
