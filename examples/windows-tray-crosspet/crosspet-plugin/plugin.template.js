const API_BASE = 'http://127.0.0.1:18794';
const API_TOKEN = '__LOCAL_API_TOKEN__';

CrossPet.register({
  apiVersion: 1,
  activate(ctx) {
    const capabilities = ctx.read('app.capabilities')?.add;
    if (!capabilities?.includes('commands.item') || !capabilities.includes('ui.menu')) return;

    const pending = new Set();
    let removeMenu, label;
    let busy = false, polling = false, stopped = false;
    let sequence = 0;

    function active() {
      return !stopped && !ctx.signal.aborted;
    }

    function show(next) {
      if (!active() || next === label) return;
      removeMenu?.();
      removeMenu = ctx.add('ui.menu', { id: 'voice-switch', label: next, command: 'toggle-mute' });
      label = next;
    }

    function render(state) {
      if (!state) show('🔄 语音未连接（点此重连）');
      else if (state.busy === 'starting') show('⏳ 语音准备中…');
      else if (state.muted) show('🎙 开启朗读（当前：已暂停）');
      else if (state.error) show('⚠️ 语音启动失败（点此重试）');
      else show('🔇 暂停朗读（当前：已开启）');
    }

    async function request(muted) {
      const abort = new AbortController();
      pending.add(abort);
      const timeout = setTimeout(() => abort.abort(), 2500);
      try {
        const headers = { 'X-HachiMic-Token': API_TOKEN };
        const options = { headers, signal: abort.signal, cache: 'no-store' };
        const wake = muted === 'wake';
        const update = typeof muted === 'boolean' || wake;
        if (update) {
          options.method = wake ? 'POST' : 'PUT';
          headers['Content-Type'] = 'application/json';
          options.body = wake ? '{}' : JSON.stringify({ muted });
        }
        const response = await fetch(API_BASE + (wake ? '/v1/wake' : update ? '/v1/mute' : '/v1/status'), options);
        if (!response.ok) throw new Error('HTTP ' + response.status);
        const state = await response.json();
        if (state.ok !== true || typeof state.muted !== 'boolean') throw new Error('Invalid status');
        return state;
      } finally {
        clearTimeout(timeout);
        pending.delete(abort);
      }
    }

    async function sync() {
      if (!active() || polling || busy) return;
      polling = true;
      const current = ++sequence;
      try {
        const state = await request();
        if (current === sequence) render(state);
      } catch {
        if (current === sequence) render(null);
      } finally {
        polling = false;
      }
    }

    async function toggle() {
      if (!active() || busy) return;
      busy = true;
      ++sequence;
      let text;
      try {
        const latest = await request();
        if (!active()) return;
        if (latest.busy === 'starting') {
          render(latest);
          text = '语音正在准备中，请稍等几秒…';
        } else if (!latest.muted && latest.error) {
          render(await request('wake'));
          text = '正在重新启动语音…';
        } else {
          const state = await request(!latest.muted);
          render(state);
          if (state.muted) {
            text = state.stopFailed ? '已静音（当前播报未能打断）' : '已暂停朗读 🔇';
          } else {
            text = state.serverRunning ? '已开启朗读 🎙' : '已开启朗读，后台正在热身… 🎙';
          }
        }
      } catch {
        render(null);
        text = '语音小图标未启动，请先运行右下角托盘';
      } finally {
        busy = false;
      }
      if (active()) return ctx.request('pet.say', { text, ms: 2500 });
    }

    ctx.add('commands.item', { id: 'toggle-mute', run: toggle });
    show('🎙 语音开关（连接中…）');
    const cancel = ctx.add('timers.every', { ms: 3000, run: sync });
    sync();
    return () => {
      stopped = true;
      ++sequence;
      for (const abort of pending) abort.abort();
      cancel();
      removeMenu?.();
    };
  }
});
