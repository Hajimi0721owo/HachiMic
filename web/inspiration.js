import { $, $$, escape, icon } from './ui.js'

const scenes = {
  cat: {
    title: '早安，打工喵',
    text: '早上好呀！今天的第一个任务，是把窝在键盘上的小猫请下去。喵！',
    question: '猫咪在想什么？',
  },
  coast: {
    title: '开往海边的列车',
    text: '列车拐了个弯，整片海就撞进了车窗。那一刻，我差点忘了下车。',
    question: '去海边，坐哪趟火车好？',
  },
  moon: {
    title: '来自月球的晚安',
    text: '这里是月球背面。地球上的小朋友，睡前记得把愿望放在窗边。晚安。',
    question: '在月球上能听见声音吗？',
  },
  radio: {
    title: '雨夜电台',
    text: '晚上好，这里是雨夜电台。窗外的雨还在下，今晚就让它替我们伴奏吧。',
    question: '给深夜电台写段开场白吧',
  },
  forest: {
    title: '蘑菇屋的客人',
    text: '小蜗牛敲了三下门。蘑菇屋里探出一双长耳朵。你怎么还背着自己的房子呀？',
    question: '讲个住在蘑菇屋里的故事',
  },
  whale: {
    title: '深蓝之下',
    text: '海面之下，一头小鲸正紧跟着妈妈。它们的旅程，才刚刚开始。',
    question: '鲸为什么会唱歌？',
  },
  coffee: {
    title: '周末慢一点',
    text: '今天的计划很简单，趁热吃一只可颂，趁阳光还在，再多坐五分钟。',
    question: '一个人的周末怎么过？',
  },
  mountain: {
    title: '等一场日照金山',
    text: '凌晨四点出发的时候，我还有点后悔。直到第一缕阳光，落在了雪山上。',
    question: '第一次看雪山该去哪儿？',
  },
  lantern: {
    title: '星星的摆渡人',
    text: '每天晚上，他都要点亮一盏小灯。好让落进河里的星星，找得到回家的船。',
    question: '给我讲一个纸船的奇遇',
  },
  phone: {
    title: '春天来电',
    text: '喂，你好呀！这里是春天。你预订的好天气，已经送到楼下啦。',
    question: '如果春天打来一个电话呢？',
  },
  lane: {
    title: '小巷里的夏天',
    text: '小时候，一听见巷口的自行车铃，就知道外婆买西瓜回来了。',
    question: '你最怀念夏天的哪种声音？',
  },
  balloon: {
    title: '云端旅行家',
    text: '热气球穿过云层，天空翻了个面。原来，云朵上面也有一座城。',
    question: '热气球是怎样起飞的？',
  },
}

const scripts = {
  精选: ['coffee', 'coast', 'moon', 'radio'],
  日常分享: ['coffee', 'phone', 'cat', 'lane'],
  视频旁白: ['whale', 'mountain', 'coast', 'balloon'],
  睡前故事: ['forest', 'moon', 'lantern', 'balloon'],
}
const questions = {
  推荐: ['coffee', 'whale', 'forest', 'mountain'],
  随便聊聊: ['cat', 'lane', 'coast', 'radio'],
  冷知识: ['balloon', 'moon', 'whale', 'cat'],
  讲故事: ['lantern', 'forest', 'phone', 'radio'],
}

function cover(key, talk, playable) {
  const item = scenes[key]
  const title = escape(talk ? item.question : item.title)
  const image = `<img src="/art/covers/${key}.jpg" width="800" height="448" alt="">`
  const arrow = icon('arrow-up-right', 19)
  if (!playable) return `<button class="scene fill" data-key="${key}">${image}
    <span class="scene-title">${title}</span>${arrow}</button>`
  return `<article class="scene" data-key="${key}">
      ${image}
      <button class="audition" title="试听《${title}》" aria-label="试听《${title}》">
        <span class="audition-icon">${icon('player-play', 15)}</span>
        <span class="scene-title">${title}</span>
      </button>
      <button class="apply" aria-label="使用《${title}》文稿" title="填入这段文稿">
        <span>用这段</span>${arrow}</button>
    </article>`
}

export function inspiration({ use, play, stop, talk = false }) {
  const root = $('#inspiration')
  const categories = talk ? questions : scripts
  const title = talk ? '话题灵感' : '配音灵感'
  const tags = Object.keys(categories)
  root.innerHTML = `<h2>${title}</h2>
    <div class="filters">
      <div class="genres" role="group" aria-label="${title}分类">
        ${tags.map(tag => `<button data-tag="${tag}">${tag}</button>`).join('')}
      </div>
      <button class="quiet" id="refresh" aria-label="换一组灵感" title="换一组灵感">${icon('refresh', 17)}<span>换一组</span></button>
    </div>
    <div class="scenes"></div>`
  let keys = []
  const buttons = $$('.genres button', root)
  function show(group) {
    if (keys.length) stop?.()
    const pool = Object.keys(scenes).filter(key => !keys.includes(key))
    keys = group ? categories[group] : []
    while (keys.length < 4) {
      keys.push(pool.splice(Math.floor(Math.random() * pool.length), 1)[0])
    }
    buttons.forEach(b => b.setAttribute('aria-pressed', b.dataset.tag === (group || tags[0])))
    $('.scenes', root).innerHTML = keys.map(key => cover(key, talk, play)).join('')
    $$('.scene', root).forEach(card => {
      const item = scenes[card.dataset.key]
      if (!play) {
        card.onclick = () => use(talk ? item.question : item.text)
      } else {
        const button = $('.audition', card)
        button.onclick = () => play(button, item.text)
        $('.apply', card).onclick = () => use(item.text)
      }
    })
  }
  buttons.forEach(button => { button.onclick = () => show(button.dataset.tag) })
  $('#refresh', root).onclick = () => show()
  show(tags[0])
}
