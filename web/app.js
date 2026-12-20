import { $, icon, session, notify, escape } from './ui.js'

const pages = {
  '/': { name: '文字配音', load: () => import('./desk.js') },
  '/voices': { name: '音色库', load: () => import('./voices.js') },
  '/talk': { name: 'AI 对话', load: () => import('./talk.js') },
}
const tools = {
  '/guide': { name: '使用指南', icon: 'help-circle' },
  '/setup': { name: '运行环境', icon: 'settings' },
}
const path = location.pathname === '/index.html' ? '/' : location.pathname
const route = pages[path] || tools[path]

function navigation() {
  const current = url => url === path ? 'aria-current="page"' : ''
  const tabs = Object.entries(pages).map(([url, item]) =>
    `<a href="${url}" ${current(url)}>${item.name}</a>`)
  const links = Object.entries(tools).map(([url, item]) => `
    <a href="${url}" ${current(url)} class="tool" title="${item.name}" aria-label="${item.name}">${icon(item.icon)}</a>`)
  const ready = session.info.tts
  $('#masthead').innerHTML = `<div class="top">
    <a href="/" class="wordmark" aria-label="HachiMic 哈基麦首页">
      <img src="/art/logo.svg" alt="" width="34" height="34"><span>Hachi<span class="mic">Mic</span></span></a>
    <nav aria-label="工作室">${tabs.join('')}</nav>
    <div class="utilities">
      <a class="local ${ready ? '' : 'offline'}" href="/setup" title="查看运行环境">
        ${ready ? '本地运行' : '待配置'}</a>
      ${path === '/' ? `<button id="history" class="quiet" aria-label="历史记录" title="历史记录">${icon('history', 19)}<span>历史记录</span></button>` : ''}
      ${links.join('')}
    </div></div>`
}

window.addEventListener('unhandledrejection', event => {
  notify(event.reason?.message || '操作未完成，请重试。')
  console.error(event.reason)
})

async function boot() {
  document.title = route.name + ' · HachiMic 哈基麦'
  await session.refresh()
  navigation()
  const view = route.load ? await route.load() : await import('./guide.js')
  await view.mount()
}

boot().catch(error => {
  console.error(error)
  $('#page').innerHTML = `<div class="failure"><h2>打开 HachiMic 时遇到问题</h2>
    <p>${escape(error.message)}</p><a class="primary" href="">重试</a></div>`
})
