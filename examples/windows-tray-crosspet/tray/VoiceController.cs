using System;
using System.IO;
using System.Collections.Generic;
using System.Net;
using System.Web.Script.Serialization;
using System.Diagnostics;
using System.Management;
using System.Runtime.InteropServices;
using System.Net.Sockets;
using System.Threading;
using System.Text.RegularExpressions;

namespace HachiMicControl
{
    internal sealed class VoiceStatus
    {
        public bool StopFailed;
        public bool ConfigValid, Enabled, Muted, ServerRunning, Speaking, MeowStyle, ChineseSpeechMode;
        public string Voice = "", Home = "", BusyState = "", LastError = "";
        public int Volume;
        public double Speed;
        public int MaxChars, Port;
    }

    internal sealed class VoiceOption
    {
        public string Id = "", Name = "";
        public bool Preset;
        public override string ToString()
        {
            return Name + (Preset ? "（预设）" : "");
        }
    }

    internal sealed class EngineInfo
    {
        public bool Online, TempoSupported, Busy, ActivityReported;
        public List<VoiceOption> Voices = new List<VoiceOption>();
    }

    internal sealed class VoiceController
    {
        public readonly VoiceConfig Config = new VoiceConfig();
        readonly object gate = new object();
        string busy = "", error = "";
        bool autoStartedEngine, stopAfterStart, wakeAfterStop, residentRequested;
        bool startAfterStop, studioPending;
        int studioTicket;
        DateTime lastActivityUtc = DateTime.UtcNow;
        readonly TimeSpan idleTimeout = IdleTimeout();

        static TimeSpan IdleTimeout()
        {
            int seconds;
            return TimeSpan.FromSeconds(int.TryParse(Environment.GetEnvironmentVariable("HACHIMIC_IDLE_STOP_SECONDS"),
                out seconds) && seconds > 0 ? seconds : 600);
        }

        public void MarkActivity()
        {
            lock (gate) lastActivityUtc = DateTime.UtcNow;
        }

        static bool Online(int port)
        {
            using (var client = new TcpClient())
            {
                try
                {
                    IAsyncResult result = client.BeginConnect("127.0.0.1", port, null, null);
                    using (var ready = result.AsyncWaitHandle)
                    {
                        if (!ready.WaitOne(250)) return false;
                        client.EndConnect(result);
                        return true;
                    }
                }
                catch (SocketException) { return false; }
            }
        }

        [DllImport("ntdll.dll")]
        static extern int NtQueryInformationProcess(IntPtr process, int infoClass, IntPtr buffer,
            int bufferLength, out int required);

        // ProcessCommandLineInformation returns a UNICODE_STRING followed by its UTF-16 data.
        static string CommandLine(Process process)
        {
            const int commandLineInfo = 60;
            int size;
            NtQueryInformationProcess(process.Handle, commandLineInfo, IntPtr.Zero, 0, out size);
            if (size < 2 * IntPtr.Size || size > 131072) return "";
            IntPtr buffer = Marshal.AllocHGlobal(size);
            try
            {
                int used;
                if (NtQueryInformationProcess(process.Handle, commandLineInfo, buffer, size, out used) != 0)
                    return "";
                int length = (ushort)Marshal.ReadInt16(buffer);
                IntPtr data = Marshal.ReadIntPtr(buffer, IntPtr.Size);
                long offset = data.ToInt64() - buffer.ToInt64();
                if (offset < 2 * IntPtr.Size || offset > size - length || length % 2 != 0) return "";
                return Marshal.PtrToStringUni(data, length / 2);
            }
            finally { Marshal.FreeHGlobal(buffer); }
        }

        // Keep the process handle open across identity verification and termination.
        bool Speaker(string home, bool stop, VoiceStatus result = null)
        {
            bool speaking = CheckSpeaker(home, false, stop, result);
            return CheckSpeaker(home, true, stop, result) || speaking;
        }

        bool CheckSpeaker(string home, bool preview, bool stop, VoiceStatus result)
        {
            string path = Path.Combine(home, preview ? "agy_preview.pid" : "agy_speaker.pid");
            int pid;
            if (!File.Exists(path)) return false;
            try
            {
                if (!int.TryParse(File.ReadAllText(path).Trim(), out pid) || pid <= 0) return false;
            }
            catch (FileNotFoundException) { return false; }
            try
            {
                using (var process = Process.GetProcessById(pid))
                {
                    if (!process.ProcessName.StartsWith("python", StringComparison.OrdinalIgnoreCase)
                        || process.Handle == IntPtr.Zero || process.HasExited) return false;
                    string command = CommandLine(process).Replace('/', '\\');
                    string script = Path.Combine(Config.HookRoot, "agy_voice_hook.py");
                    string pattern = @"^\s*(?:""[^""]+""|\S+)\s+(?:-[IBu]+\s+)*""?" + Regex.Escape(script) + @"""?\s+""?" +
                        (preview ? @"--preview""?\s*\z" : @"--speak-file""?\s+");
                    if (!Regex.IsMatch(command, pattern, RegexOptions.IgnoreCase) || process.HasExited) return false;
                    // The hidden Python worker has no window to receive WM_CLOSE.
                    if (!stop) return true;
                    try
                    {
                        if ((!process.CloseMainWindow() || !process.WaitForExit(150)) && !process.HasExited)
                            process.Kill();
                        if (process.WaitForExit(500)) return false;
                    }
                    catch (Exception ex)
                    {
                        try { if (process.HasExited) return false; }
                        catch (Exception) { }
                        if (result == null) throw;
                        result.LastError = ex.Message;
                    }
                    if (result != null) result.StopFailed = true;
                    return true;
                }
            }
            catch (ArgumentException) { return false; }
            catch (InvalidOperationException) { return false; }
        }

        bool Launcher(string home, bool local)
        {
            using (var search = new ManagementObjectSearcher("SELECT CommandLine FROM Win32_Process WHERE Name LIKE 'python%.exe'"))
            using (var rows = search.Get())
            foreach (ManagementObject row in rows)
            using (row)
            {
                string command = Convert.ToString(row["CommandLine"]).Replace('/', '\\');
                if (command.Length == 0) throw new InvalidOperationException("无法核实 Python 进程身份");
                if (!Regex.IsMatch(command, @"launcher\.py.*\bserve\b", RegexOptions.IgnoreCase)) continue;
                if (!local || command.IndexOf(Config.EngineRoot + "\\", StringComparison.OrdinalIgnoreCase) >= 0
                    || command.IndexOf(home.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase) >= 0) return true;
            }
            return false;
        }

        public VoiceStatus GetStatus()
        {
            lock (gate) return ReadStatus(false);
        }

        VoiceStatus ReadStatus(bool stop)
        {
            var status = new VoiceStatus { BusyState = busy, LastError = error };
            try
            {
                status.Muted = Config.Muted;
                Config.Read(status);
                status.Speaking = Speaker(status.Home, stop, status);
                if (status.Speaking) MarkActivity();
            }
            catch (Exception ex) { status.LastError = ex.Message; }
            try
            {
                if (status.ConfigValid) status.ServerRunning = Online(status.Port);
            }
            catch (Exception ex) { status.LastError = ex.Message; }
            return status;
        }

        public VoiceStatus SetMuted(bool muted)
        {
            lock (gate)
            {
                if (!muted) return RequestWake(true);
                Config.SetMuted(true);
                wakeAfterStop = false;
                return ReadStatus(true);
            }
        }

        public VoiceStatus RequestWake(bool unmuteIfRequested = false)
        {
            lock (gate)
            {
                if (unmuteIfRequested) Config.SetMuted(false);
                MarkActivity();
                var status = ReadStatus(false);
                if (status.Muted || !status.ConfigValid) return status;
                if (busy == "stopping" || stopAfterStart) wakeAfterStop = true;
                else if (!status.ServerRunning && busy.Length == 0)
                {
                    Begin(true, true);
                    status.BusyState = busy;
                    status.LastError = "";
                }
                return status;
            }
        }

        public void MuteAndStopEngine()
        {
            lock (gate)
            {
                var status = SetMuted(true);
                startAfterStop = studioPending = false;
                studioTicket++;
                autoStartedEngine = residentRequested = false;
                if (busy == "starting") stopAfterStart = true;
                else if (status.ServerRunning) Begin(false);
            }
        }

        public void CheckIdleStop()
        {
            VoiceStatus status;
            lock (gate)
            {
                if (!autoStartedEngine || busy.Length != 0 || DateTime.UtcNow - lastActivityUtc < idleTimeout) return;
                status = ReadStatus(false);
                if (!status.ConfigValid || status.Speaking || status.LastError != error) return;
                if (!status.ServerRunning) { autoStartedEngine = false; return; }
            }
            // Keep HTTP latency outside the UI and control lock.
            var info = QueryEngineInfo(status.Port);
            lock (gate)
            {
                if (!info.Online || !info.ActivityReported || info.Busy) { MarkActivity(); return; }
                if (!autoStartedEngine || busy.Length != 0 || DateTime.UtcNow - lastActivityUtc < idleTimeout) return;
                var final = ReadStatus(false);
                if (!final.ConfigValid || final.Home != status.Home || final.Port != status.Port ||
                    !final.ServerRunning || final.Speaking || final.LastError != error) return;
                autoStartedEngine = false;
                Begin(false, true);
            }
        }

        public void UpdatePreference(string key, object value)
        {
            lock (gate) Config.Update(key, value);
        }

        public void UpdatePreferences(IDictionary<string, object> updates)
        {
            lock (gate) Config.UpdateMany(updates);
        }

        public EngineInfo QueryEngineInfo(int port)
        {
            try
            {
                var request = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/api/status");
                request.Proxy = null;
                request.AllowAutoRedirect = false;
                request.Timeout = request.ReadWriteTimeout = 800;
                request.Headers["X-Voice-Studio"] = "1";
                using (var response = (HttpWebResponse)request.GetResponse())
                using (var reader = new StreamReader(response.GetResponseStream()))
                {
                    if (response.StatusCode != HttpStatusCode.OK) return new EngineInfo();
                    var data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(reader.ReadToEnd());
                    var info = new EngineInfo { TempoSupported = (bool)data["tempo"] };
                    object active;
                    if (data.TryGetValue("busy", out active) && active is bool)
                    {
                        info.ActivityReported = true;
                        info.Busy = (bool)active;
                    }
                    foreach (Dictionary<string, object> item in (System.Collections.IEnumerable)data["voices"])
                    {
                        string id = (string)item["id"];
                        if (!Regex.IsMatch(id, @"\A[a-zA-Z0-9_-]{1,64}\z")) continue;
                        info.Voices.Add(new VoiceOption {
                            Id = id, Name = (string)item["name"] ?? id, Preset = (bool)item["preset"]
                        });
                    }
                    info.Online = true;
                    return info;
                }
            }
            catch (Exception) { return new EngineInfo(); }
        }

        static string FindPython(string home)
        {
            string cli = Path.Combine(home, @"tools\cli\Scripts\pythonw.exe");
            if (File.Exists(cli)) return cli;
            string runtime = Path.Combine(home, @"tools\python\cpython-3.12.16-windows-x86_64-none\pythonw.exe");
            if (File.Exists(runtime)) return runtime;
            foreach (string entry in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
            {
                string dir = entry.Trim().Trim('"');
                if (dir.Length == 0) continue;
                string candidate = Path.Combine(dir, "pythonw.exe");
                if (File.Exists(candidate)) return candidate;
            }
            return "";
        }

        public string StartPreview()
        {
            lock (gate)
            {
                var status = ReadStatus(false);
                if (status.Muted) return "当前已静音，请先恢复朗读再试听";
                if (!status.ConfigValid) return status.LastError;
                if (status.Volume <= 0) return "当前音量为 0%，请先调大音量再试听";
                if (status.Speaking) return "当前正在播报中，请稍候再试";
                try
                {
                    RequestWake(false);
                    string python = FindPython(status.Home);
                    if (python.Length == 0) return "未找到 pythonw.exe，请检查语音引擎安装目录";
                    string script = Path.Combine(Config.HookRoot, "agy_voice_hook.py");
                    var start = new ProcessStartInfo(python, "-I -B \"" + script + "\" --preview") {
                        WorkingDirectory = Config.HookRoot, CreateNoWindow = true, UseShellExecute = false
                    };
                    using (var process = Process.Start(start))
                        return process == null ? "启动试听失败" : "";
                }
                catch (Exception ex) { return "启动试听失败，" + ex.Message; }
            }
        }

        public void StartEngine()
        {
            lock (gate)
            {
                autoStartedEngine = false;
                if (busy == "starting") residentRequested = true;
                else Begin(true);
            }
        }

        // All transitions are serialized by gate, including deferred stop during startup.
        void Begin(bool start, bool autoManaged = false)
        {
            if (busy.Length != 0) return;
            busy = start ? "starting" : "stopping";
            error = "";
            ThreadPool.QueueUserWorkItem(delegate
            {
                string failure = "";
                try { RunEngine(start, autoManaged); }
                catch (Exception ex) { failure = ex.Message; }
                lock (gate)
                {
                    error = failure;
                    busy = "";
                    if (start)
                    {
                        autoStartedEngine = autoManaged && !residentRequested && failure.Length == 0;
                        residentRequested = false;
                        if (failure.Length == 0) MarkActivity();
                        if (stopAfterStart)
                        {
                            stopAfterStart = autoStartedEngine = false;
                            Begin(false);
                        }
                    }
                    else
                    {
                        autoStartedEngine = autoManaged && failure.Length != 0;
                        if (autoStartedEngine) MarkActivity();
                        if (startAfterStop)
                        {
                            startAfterStop = wakeAfterStop = false;
                            Begin(true, true);
                        }
                        else if (wakeAfterStop)
                        {
                            wakeAfterStop = false;
                            RequestWake();
                        }
                    }
                }
            });
        }

        void RunEngine(bool start, bool autoManaged)
        {
            var status = new VoiceStatus();
            Config.Read(status);
            if (start)
            {
                if (Online(status.Port))
                {
                    // A studio process may have won the race with this queued wake.
                    lock (gate) residentRequested = true;
                    return;
                }
                string control = Path.Combine(status.Home, "control");
                if (File.Exists(control) && !Launcher(status.Home, false) && !Online(status.Port))
                    File.Move(control, control + ".old." + Guid.NewGuid().ToString("N"));
            }
            else if (!autoManaged) Speaker(status.Home, true);

            string action = start ? "start --json" : "stop";
            var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                "/d /c \"voice.cmd " + action + "\"")
            {
                WorkingDirectory = Config.EngineRoot,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            info.EnvironmentVariables["VOICE_HOME"] = status.Home;
            info.EnvironmentVariables["VOICE_PORT"] = status.Port.ToString();
            using (var process = Process.Start(info))
            {
                var watch = Stopwatch.StartNew();
                while (watch.ElapsedMilliseconds < 35000)
                {
                    if (process.HasExited)
                    {
                        if (process.ExitCode != 0)
                            throw new InvalidOperationException("voice.cmd " + action + " 退出码 " + process.ExitCode);
                        if (Online(status.Port) == start && (start || !Launcher(status.Home, true))) return;
                    }
                    Thread.Sleep(300);
                }
                throw new TimeoutException(action + " 超时，检查端口 " + status.Port + " 和 launcher.py serve 进程");
            }
        }

        public string OpenStudio(Action onStateChanged = null, Action<string> onFinished = null,
            Action<string> openUrl = null, int studioTimeoutMs = 40000)
        {
            const string notice = "正在启动语音引擎，就绪后自动打开工作室…";
            if (openUrl == null) openUrl = OpenUrl;
            var status = new VoiceStatus();
            try { Config.Read(status); }
            catch (Exception ex) { return ex.Message.Length > 0 ? ex.Message : "配置无效"; }
            if (!status.ConfigValid) return "配置无效";
            int port = status.Port;
            string url = "http://127.0.0.1:" + port + "/";
            int ticket;
            bool openNow;
            bool listening = Online(port);
            lock (gate)
            {
                if (studioPending) return notice;
                studioPending = true;
                ticket = ++studioTicket;
                MarkActivity();
                openNow = listening && busy.Length == 0;
                if (busy == "stopping") startAfterStop = true;
                else if (busy == "starting") stopAfterStart = false;
                else if (!listening) Begin(true, true);
            }
            if (openNow && QueryEngineInfo(port).Online && ClaimStudio(ticket))
            {
                openUrl(url);
                return "";
            }
            if (onStateChanged != null) onStateChanged();
            ThreadPool.QueueUserWorkItem(delegate
            {
                var watch = Stopwatch.StartNew();
                string feedback = "启动引擎超时，未打开工作室";
                while (watch.ElapsedMilliseconds < studioTimeoutMs)
                {
                    bool probe, idle;
                    lock (gate)
                    {
                        if (ticket != studioTicket) return;
                        probe = busy != "stopping" && !startAfterStop;
                        idle = busy.Length == 0;
                    }
                    if (probe)
                    {
                        bool connected = Online(port);
                        if (connected && QueryEngineInfo(port).Online && ClaimStudio(ticket))
                        {
                            try
                            {
                                openUrl(url);
                                feedback = "已打开网页工作室";
                            }
                            catch (Exception ex) { feedback = "打开工作室失败，" + ex.Message; }
                            break;
                        }
                        // The launcher can exit before the HTTP server finishes initializing.
                        if (idle && !connected && !Online(port))
                        {
                            lock (gate)
                            {
                                if (ticket != studioTicket) return;
                                if (busy.Length == 0 && !startAfterStop)
                                {
                                    feedback = "启动失败，" + (error.Length > 0 ? error : "引擎未能就绪");
                                    break;
                                }
                            }
                        }
                    }
                    Thread.Sleep(200);
                }
                lock (gate)
                {
                    if (ticket != studioTicket) return;
                    studioPending = false;
                }
                if (onStateChanged != null) onStateChanged();
                if (onFinished != null) onFinished(feedback);
            });
            return notice;
        }

        bool ClaimStudio(int ticket)
        {
            lock (gate)
            {
                if (ticket != studioTicket || busy == "stopping" || startAfterStop) return false;
                studioPending = false;
                MarkActivity();
                return true;
            }
        }

        public void OpenUrl(string url) { OpenFile(url); }
        public void OpenFile(string path)
        {
            using (Process process = Process.Start(new ProcessStartInfo(path) { UseShellExecute = true })) { }
        }
    }
}
