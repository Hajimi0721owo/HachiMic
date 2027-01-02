using System;
using System.IO;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Threading;

namespace HachiMicControl
{
    internal sealed class TrayContext : ApplicationContext
    {
        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr handle);
        readonly VoiceController controller = new VoiceController();
        readonly NotifyIcon tray = new NotifyIcon();
        readonly ContextMenuStrip menu = new ContextMenuStrip();
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 3000 };
        readonly ToolStripMenuItem title, mute, start, stop, meow, chinese, lengths, studio, log;
        readonly Font bold;
        readonly Control ui = new Control();
        VoiceFlyout flyout;
        VoiceStatus state;
        Icon icon;
        int generation;
        bool pending;
        volatile bool disposed;
        LocalVoiceApi api;
        volatile bool closing;
        string message = "";

        ToolStripMenuItem Add(string label, Action action)
        {
            var item = new ToolStripMenuItem(label);
            item.Click += delegate
            {
                message = "";
                try { action(); }
                catch (Exception ex) { message = ex.Message; }
                if (!disposed) Sync();
            };
            menu.Items.Add(item);
            return item;
        }

        public TrayContext()
        {
            ui.CreateControl();
            title = Add("", delegate { });
            title.Enabled = false;
            Add("✨ 打开控制卡片", OpenSettings);
            mute = Add("", Toggle);
            bold = new Font(mute.Font, FontStyle.Bold);
            mute.Font = bold;
            menu.Items.Add(new ToolStripSeparator());
            start = Add("▶️ 启动常驻引擎（不自动休眠）", controller.StartEngine);
            stop = Add("⏹️ 关闭朗读并释放显存", controller.MuteAndStopEngine);
            menu.Items.Add(new ToolStripSeparator());

            meow = Add("🐱 「喵」口癖", delegate { controller.UpdatePreference("meow_style", !state.MeowStyle); });
            chinese = Add("🗣️ 中文口语化优化", delegate { controller.UpdatePreference("chinese_speech_mode", !state.ChineseSpeechMode); });
            lengths = Add("📏 朗读字数", delegate { });
            foreach (int size in new int[] { 60, 85, 120 })
            {
                string label = size == 60 ? "极速" : size == 85 ? "推荐" : "完整";
                var item = new ToolStripMenuItem(size + " 字（" + label + "）") { Tag = size };
                item.Click += delegate
                {
                    message = "";
                    try { controller.UpdatePreference("max_chars", size); }
                    catch (Exception ex) { message = ex.Message; }
                    Sync();
                };
                lengths.DropDownItems.Add(item);
            }
            menu.Items.Add(new ToolStripSeparator());
            studio = Add("🌐 打开 HachiMic 网页工作室", delegate
            {
                string notice = controller.OpenStudio(StateChanged, delegate(string feedback)
                {
                    if (closing || disposed) return;
                    try
                    {
                        ui.BeginInvoke((Action)delegate
                        {
                            if (closing || disposed) return;
                            if (feedback.StartsWith("启动失败") || feedback.StartsWith("启动引擎超时")
                                || feedback.StartsWith("打开工作室失败")) message = feedback;
                            Sync();
                        });
                    }
                    catch (InvalidOperationException) { if (!closing && !disposed) throw; }
                });
                if (notice.Length > 0 && !notice.StartsWith("正在启动")) message = notice;
            });
            Add("⚙️ 编辑语音配置", delegate { controller.OpenFile(controller.Config.FileName); });
            log = Add("📄 查看朗读日志", delegate { controller.OpenFile(Path.Combine(state.Home, "agy_hook.log")); });
            Add("🔄 刷新状态", delegate { });
            menu.Items.Add(new ToolStripSeparator());
            Add("❌ 退出托盘（不影响语音引擎）", ExitThread);
            menu.Opening += delegate { Sync(); };
            tray.ContextMenuStrip = menu;
            tray.MouseClick += delegate(object sender, MouseEventArgs e)
            {
                if (e.Button == MouseButtons.Left) ToggleCard();
            };
            try
            {
                var initial = new VoiceStatus();
                controller.Config.Read(initial);
                string token = controller.Config.EnsureApiToken(initial.Home);
                api = new LocalVoiceApi(controller, token, StateChanged);
                api.Start();
            }
            catch (Exception ex) { message = ex.Message; }
            Sync();
            tray.Visible = true;
            timer.Tick += delegate { RefreshAsync(); };
            timer.Start();
        }

        void ToggleCard()
        {
            if (flyout != null && (flyout.IsVisible ||
                (DateTime.UtcNow - flyout.LastDeactivatedUtc).TotalMilliseconds < 250))
            {
                flyout.Dismiss();
                return;
            }
            try { OpenSettings(); }
            catch (Exception ex) { message = ex.Message; Sync(); }
        }

        void OpenSettings()
        {
            if (flyout == null) flyout = new VoiceFlyout(controller, Toggle, Sync);
            Sync();
            flyout.Present(state);
        }

        void CloseSettings()
        {
            if (flyout == null) return;
            var card = flyout;
            flyout = null;
            card.Close();
        }
        void StateChanged()
        {
            if (closing || disposed) return;
            try
            {
                ui.BeginInvoke((Action)delegate { if (!closing && !disposed) Sync(); });
            }
            catch (InvalidOperationException) { if (!closing && !disposed) throw; }
        }

        void Toggle()
        {
            var s = controller.GetStatus();
            if (s.Muted) controller.SetMuted(false);
            else if (s.BusyState != "starting" && !s.ServerRunning && s.LastError.Length > 0) controller.RequestWake();
            else controller.SetMuted(true);
        }

        void Sync()
        {
            generation++;
            Render(controller.GetStatus());
        }

        void RefreshAsync()
        {
            if (pending) return;
            pending = true;
            int current = generation;
            ThreadPool.QueueUserWorkItem(delegate
            {
                try { controller.CheckIdleStop(); }
                catch (Exception ex) { System.Diagnostics.Trace.WriteLine(ex.Message); }
                var result = controller.GetStatus();
                if (closing) return;
                try
                {
                    ui.BeginInvoke((Action)delegate
                    {
                        pending = false;
                        if (!closing && generation == current) Render(result);
                    });
                }
                catch (InvalidOperationException) { if (!closing) throw; }
            });
        }

        void Render(VoiceStatus s)
        {
            state = s;
            if (flyout != null && flyout.IsVisible) flyout.SyncFromStatus(s);
            bool busy = s.BusyState.Length > 0;
            string engine = s.BusyState == "starting" ? "启动中" : busy ? "停止中" :
                !s.ConfigValid ? "配置错误" : s.ServerRunning ? "在线" : !s.Muted && s.LastError == "" ? "待命" : "离线";
            string reading = s.Muted ? "静音" : s.Volume == 0 ? "音量0" : !s.Enabled ? "朗读已禁用" : s.Speaking ? "朗读中" : "朗读开";
            string summary = engine + " · " + reading + " · " + s.Voice + " · " + s.MaxChars + "字";
            string error = message.Length > 0 ? message : s.LastError;
            title.Text = "状态：" + Clip(summary, 52) + (error.Length == 0 ? "" : "  " + Clip(error, 65));
            if (api == null || api.LastError.Length != 0) title.Text += " · 本地接口失败";
            tray.Text = Clip("哈基米 · " + summary, 63);
            mute.Text = s.Muted ? "🎙️ 开启朗读" : s.BusyState == "starting" ? "⏳ 语音准备中…" :
                s.LastError.Length > 0 && !s.ServerRunning ? "⚠️ 语音启动失败（点此重试）" : "🔇 暂停朗读";
            start.Enabled = s.ConfigValid && !busy && !s.ServerRunning;
            stop.Enabled = s.ConfigValid && s.BusyState != "stopping";
            meow.Enabled = chinese.Enabled = lengths.Enabled = studio.Enabled = log.Enabled = s.ConfigValid;
            meow.Checked = s.MeowStyle;
            chinese.Checked = s.ChineseSpeechMode;
            foreach (ToolStripMenuItem item in lengths.DropDownItems) item.Checked = (int)item.Tag == s.MaxChars;
            Icon next = Badge(busy ? Color.Goldenrod : s.Muted ? Color.OrangeRed :
                s.ServerRunning ? Color.FromArgb(0, 176, 122) : Color.FromArgb(46, 134, 193), s.Muted && !busy);
            tray.Icon = next;
            if (icon != null) icon.Dispose();
            icon = next;
        }

        static string Clip(string value, int length)
        {
            if (value.Length <= length) return value;
            return value.Substring(0, Char.IsHighSurrogate(value[length - 1]) ? length - 1 : length);
        }

        static Icon Badge(Color color, bool muted)
        {
            using (var bitmap = new Bitmap(32, 32))
            using (var g = Graphics.FromImage(bitmap))
            using (var pen = new Pen(Color.White, 3))
            using (var fill = new SolidBrush(color))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.FillEllipse(fill, 1, 1, 30, 30);
                pen.StartCap = pen.EndCap = LineCap.Round;
                for (int x = 8; x <= 24; x += 4)
                {
                    int h = x == 16 ? 8 : x == 8 || x == 24 ? 2 : 5;
                    g.DrawLine(pen, x, 16 - h, x, 16 + h);
                }
                if (muted)
                {
                    using (var border = new Pen(color, 7)) g.DrawLine(border, 6, 26, 26, 6);
                    g.DrawLine(pen, 6, 26, 26, 6);
                }
                IntPtr handle = bitmap.GetHicon();
                try
                {
                    using (var borrowed = Icon.FromHandle(handle)) return (Icon)borrowed.Clone();
                }
                finally { DestroyIcon(handle); }
            }
        }

        protected override void ExitThreadCore()
        {
            closing = true;
            CloseSettings();
            if (api != null) api.Dispose();
            timer.Stop();
            tray.Visible = false;
            base.ExitThreadCore();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && !disposed)
            {
                disposed = closing = true;
                CloseSettings();
                if (api != null) api.Dispose();
                timer.Dispose();
                tray.Visible = false;
                tray.Dispose();
                if (icon != null) icon.Dispose();
                menu.Dispose();
                bold.Dispose();
                ui.Dispose();
            }
            base.Dispose(disposing);
        }
    }
}
