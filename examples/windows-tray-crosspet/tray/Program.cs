using System;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using System.Collections.Generic;
using System.Web.Script.Serialization;

namespace HachiMicControl
{
    internal static class Program
    {
        [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

        static void Check(bool ok, string name)
        {
            if (!ok) throw new InvalidDataException(name);
        }

        static string Request(int port, string route, string token = null, string body = "",
            string type = "application/json", string origin = "https://crosspet.app", string host = null)
        {
            using (var client = new TcpClient("127.0.0.1", port))
            {
                client.ReceiveTimeout = client.SendTimeout = 3000;
                var stream = client.GetStream();
                string request = route + " HTTP/1.1\r\nHost: " + (host ?? "127.0.0.1:" + port) +
                    "\r\nOrigin: " + origin + "\r\nAccess-Control-Request-Private-Network: true\r\n" +
                    (token == null ? "" : "X-HachiMic-Token: " + token + "\r\n") +
                    "Content-Type: " + type + "\r\nContent-Length: " + Encoding.UTF8.GetByteCount(body) + "\r\n\r\n" + body;
                byte[] bytes = Encoding.UTF8.GetBytes(request);
                stream.Write(bytes, 0, bytes.Length);
                using (var reader = new StreamReader(stream, Encoding.UTF8)) return reader.ReadToEnd();
            }
        }

        static bool Muted(string response)
        {
            Check(response.StartsWith("HTTP/1.1 200 "), "expected status 200");
            string body = response.Substring(response.IndexOf("\r\n\r\n", StringComparison.Ordinal) + 4);
            var data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(body);
            Check((bool)data["ok"] && !(bool)data["stopFailed"], "status fields");
            return (bool)data["muted"];
        }

        static void TestApi(VoiceController controller, string home, string flag)
        {
            string token = controller.Config.EnsureApiToken(home);
            Check(token.Length == 64 && token == controller.Config.EnsureApiToken(home), "persistent token");
            int changes = 0;
            using (var api = new LocalVoiceApi(controller, token, delegate { Interlocked.Increment(ref changes); }, 0))
            {
                api.Start();
                int port = api.Port;
                Check(port > 0 && api.LastError == "", "API start " + api.LastError);
                const string get = "GET /v1/status", put = "PUT /v1/mute";
                string options = Request(port, "OPTIONS /v1/mute");
                Check(options.StartsWith("HTTP/1.1 204 ") && options.Contains("Access-Control-Allow-Origin: https://crosspet.app\r\n")
                    && options.Contains("Access-Control-Allow-Private-Network: true\r\n"), "preflight");
                const string wake = "POST /v1/wake";
                string preflight = Request(port, "OPTIONS /v1/wake");
                Check(preflight.StartsWith("HTTP/1.1 204 ") && preflight.Contains("GET, PUT, POST, OPTIONS"), "wake OPTIONS");
                Check(Request(port, wake, "wrong", "{}").StartsWith("HTTP/1.1 401 "), "wake auth");
                Check(Request(port, wake, token, "{}", "application/jsonx").StartsWith("HTTP/1.1 415 "), "wake type");
                foreach (string bad in new[] { "[]", "{\"unmute\":1}", "{\"unmute\":false,\"unmute\":true}", "{\"other\":true}" })
                    Check(Request(port, wake, token, bad).StartsWith("HTTP/1.1 400 "), "invalid wake");
                string evil = Request(port, get, token, origin: "https://evil.com");
                Check(evil.StartsWith("HTTP/1.1 403 ") && !evil.Contains("Access-Control-Allow-Origin"), "origin");
                Check(Request(port, get, token, host: "evil.local").StartsWith("HTTP/1.1 403 "), "host");
                Check(Request(port, get).StartsWith("HTTP/1.1 401 ") && Request(port, get, "wrong").StartsWith("HTTP/1.1 401 "), "auth");
                Check(!Muted(Request(port, get, token)), "API initial");
                const string mute = "{\"muted\":true}";
                Check(Request(port, put, token, mute, "text/plain").StartsWith("HTTP/1.1 415 "), "media type");
                foreach (string bad in new[] { "{}", "[]", "{muted:true}", "{\"muted\":1}", "{\"muted\":\"false\"}", mute + "x" })
                    Check(Request(port, put, token, bad).StartsWith("HTTP/1.1 400 "), "invalid mute");
                Check(Muted(Request(port, put, token, mute)) && File.Exists(flag) && changes == 1, "API mute");
                Check(!Muted(Request(port, put, token, "{\"muted\":false}")) && !File.Exists(flag) && changes == 2, "API unmute");
                controller.MuteAndStopEngine();
                Check(File.Exists(flag) && Muted(Request(port, wake, token, "{}")) && changes == 3, "wake while muted");
                Check(!Muted(Request(port, wake, token, "{\"unmute\":true}")) && !File.Exists(flag) && changes == 4, "wake unmute");
            }
        }

        static void Reject(VoiceController controller, string key, object value)
        {
            try
            {
                controller.UpdatePreferences(new Dictionary<string, object> { { "enabled", false }, { key, value } });
            }
            catch (ArgumentException) { return; }
            throw new Exception("Accepted invalid " + key);
        }

        static void TestFlyout(VoiceController controller)
        {
            string before = File.ReadAllText(controller.Config.FileName);
            foreach (bool dark in new[] { false, true })
            {
                var card = new VoiceFlyout(controller, delegate { }, delegate { }, dark);
                try
                {
                    var status = controller.GetStatus();
                    card.SyncFromStatus(status);
                    new System.Windows.Interop.WindowInteropHelper(card).EnsureHandle();
                    card.Anchor();

                    var root = (System.Windows.Controls.StackPanel)card.Content;
                    Check(root.DesiredSize.Height > 400 && card.Width == 368, "hidden card layout");
                    root.Arrange(new System.Windows.Rect(root.DesiredSize));
                    root.UpdateLayout();
                    var slider = (System.Windows.Controls.Slider)root.FindName("Volume");
                    var combo = (System.Windows.Controls.ComboBox)root.FindName("Voices");
                    Check(slider.Template.FindName("PART_Track", slider) != null &&
                        combo.Template.FindName("PART_Popup", combo) != null, "flyout templates");
                    Check(((System.Windows.Media.SolidColorBrush)card.Background).Color.R == (dark ? 28 : 245), "theme");
                    status.Muted = true;
                    status.Volume = 0;
                    card.SyncFromStatus(status);
                    Check(!card.IsVisible && slider.Value == 0 &&
                        ((System.Windows.Controls.TextBlock)root.FindName("Badge")).Text == "已暂停", "flyout sync");
                }
                finally { card.Close(); }
            }
            Check(before == File.ReadAllText(controller.Config.FileName), "flyout read-only sync");
        }

        static void TestOpenStudio(VoiceController controller, string root, int port)
        {
            string cmd = Path.Combine(root, "voice.cmd");
            string marker = Path.Combine(root, "marker");
            string flag = Path.Combine(root, "voice_muted.flag");
            string url = "http://127.0.0.1:" + port + "/";
            string notice = "正在启动语音引擎，就绪后自动打开工作室…";
            var opened = new List<string>();
            string feedback = "";
            using (var finished = new ManualResetEvent(false))
            using (var stop = new ManualResetEvent(false))
            {
                Action<string> done = delegate(string result)
                {
                    feedback = result;
                    finished.Set();
                };
                var listener = new TcpListener(IPAddress.Loopback, port);
                var server = new Thread(new ThreadStart(delegate
                {
                    while (!File.Exists(marker)) if (stop.WaitOne(20)) return;
                    if (stop.WaitOne(250)) return;
                    listener.Start();
                    try
                    {
                        var watch = Stopwatch.StartNew();
                        while (!stop.WaitOne(10))
                        {
                            if (!listener.Pending()) continue;
                            using (var client = listener.AcceptTcpClient())
                            try
                            {
                                client.ReceiveTimeout = 1500;
                                var stream = client.GetStream();
                                var reader = new StreamReader(stream);
                                if (reader.ReadLine() != "GET /api/status HTTP/1.1") continue;
                                while (!String.IsNullOrEmpty(reader.ReadLine())) { }
                                string body = "{\"tempo\":false,\"busy\":false,\"voices\":[]}";
                                string code = watch.ElapsedMilliseconds < 900 ? "503 Unavailable" : "200 OK";
                                byte[] reply = Encoding.ASCII.GetBytes("HTTP/1.1 " + code +
                                    "\r\nConnection: close\r\nContent-Length: " + body.Length + "\r\n\r\n" + body);
                                stream.Write(reply, 0, reply.Length);
                            }
                            catch (IOException) { }
                        }
                    }
                    finally { listener.Stop(); }
                }));
                controller.SetMuted(true);
                Check(File.Exists(flag), "studio muted");
                File.WriteAllText(cmd, "@type nul > marker\r\n@exit /b 0\r\n");
                server.IsBackground = true;
                server.Start();
                try
                {
                    var elapsed = Stopwatch.StartNew();
                    Check(controller.OpenStudio(null, done, opened.Add) == notice, "studio start");
                    Check(controller.OpenStudio(null, done, opened.Add) == notice, "studio duplicate");
                    Check(finished.WaitOne(8000) && elapsed.ElapsedMilliseconds >= 1150
                        && opened.Count == 1 && opened[0] == url && File.Exists(flag), "studio ready " + feedback);
                    Check(SpinWait.SpinUntil(delegate { return controller.GetStatus().BusyState == ""; }, 5000), "studio idle");
                    opened.Clear();
                    Check(controller.OpenStudio(openUrl: opened.Add) == "" && opened.Count == 1
                        && opened[0] == url, "studio online");
                }
                finally
                {
                    stop.Set();
                    server.Join();
                }
                opened.Clear();
                finished.Reset();
                File.WriteAllText(cmd, "@exit /b 1\r\n");
                Check(controller.OpenStudio(null, done, opened.Add) == notice && finished.WaitOne(6000)
                    && feedback.StartsWith("启动失败") && opened.Count == 0, "studio failure " + feedback);

                finished.Reset();
                File.WriteAllText(cmd, "@ping -n 2 127.0.0.1 >nul\r\n@exit /b 1\r\n");
                Check(controller.OpenStudio(null, done, opened.Add) == notice, "studio cancel start");
                controller.MuteAndStopEngine();
                Check(SpinWait.SpinUntil(delegate { return controller.GetStatus().BusyState == ""; }, 8000)
                    && !finished.WaitOne(400) && opened.Count == 0, "studio cancelled");
            }
        }

        static void Test()
        {
            string temp = Path.Combine(Path.GetTempPath(), "HachiMicTray-" + Guid.NewGuid().ToString("N"));
            string root = Path.Combine(temp, "HachiMic");
            string home = Path.Combine(temp, "HachiMic-data");
            string previous = Environment.GetEnvironmentVariable("HACHIMIC_DIR");
            try
            {
                Directory.CreateDirectory(root);
                Directory.CreateDirectory(home);
                Environment.SetEnvironmentVariable("HACHIMIC_DIR", root);
                var socket = new TcpListener(IPAddress.Loopback, 0);
                socket.Start();
                int port = ((IPEndPoint)socket.LocalEndpoint).Port;
                socket.Stop();
                File.WriteAllText(Path.Combine(root, "voice.cmd"), "@exit /b 1\r\n");
                var controller = new VoiceController();
                string file = controller.Config.FileName;
                string json = @"{""voice"":""test-kimi"",""enabled"":true,""max_chars"":85,""meow_style"":true,
                    ""chinese_speech_mode"":false,""pronunciation_map"":{""Foo"":""巴""},""extra"":{""list"":[7,true]},
                    ""voice_home"":""../HachiMic-data"",""meow_max"":2,""port"":" + port + "}";
                File.WriteAllText(file, json, new UTF8Encoding(true));
                var status = controller.GetStatus();
                Check(status.Volume == 100 && status.Speed == 1.0, "sound defaults");
                Check(status.ConfigValid && status.Enabled && status.Voice == "test-kimi" && status.MaxChars == 85
                    && status.MeowStyle && !status.ChineseSpeechMode && status.Home == home && status.Port == port
                    && !status.Muted && !status.ServerRunning && !status.Speaking, "initial status");
                string flag = Path.Combine(root, "voice_muted.flag");
                controller.SetMuted(true);
                Check(controller.GetStatus().Muted && File.ReadAllText(flag) == "muted\n", "mute");
                controller.SetMuted(false);
                Check(!File.Exists(flag) && !controller.GetStatus().Muted, "unmute");
                controller.UpdatePreference("max_chars", 60);
                controller.UpdatePreference("meow_style", false);
                controller.UpdatePreference("chinese_speech_mode", true);
                status = controller.GetStatus();
                Check(status.MaxChars == 60 && !status.MeowStyle && status.ChineseSpeechMode
                    && status.Voice == "test-kimi" && status.Port == port && status.Enabled, "preferences");
                foreach (object speed in new object[] { 1, 1.0, 0.95 })
                {
                    controller.UpdatePreferences(new Dictionary<string, object> {
                        { "volume", 42 }, { "speed", speed }, { "voice", "voice_2" }
                    });
                    status = controller.GetStatus();
                    Check(status.ConfigValid && status.Volume == 42 && status.Speed == Convert.ToDouble(speed)
                        && status.Voice == "voice_2", "sound round trip");
                }
                string saved = File.ReadAllText(file);
                foreach (object bad in new object[] { -1, 101, true, "5", 1.5 })
                    Reject(controller, "volume", bad);
                foreach (object bad in new object[] { 0.5, 2.0, true, "1", double.NaN, double.PositiveInfinity })
                    Reject(controller, "speed", bad);
                Reject(controller, "voice", "bad/id");
                Reject(controller, "voice", "kimi\n");
                Check(saved == File.ReadAllText(file), "atomic rejection");
                byte[] bytes = File.ReadAllBytes(file);
                Check(bytes[0] == (byte)'{', "BOM");
                var serializer = new JavaScriptSerializer();
                var data = serializer.Deserialize<Dictionary<string, object>>(new UTF8Encoding(false, true).GetString(bytes));
                Check((string)((Dictionary<string, object>)data["pronunciation_map"])["Foo"] == "巴"
                    && (int)data["meow_max"] == 2 && Convert.ToDecimal(data["speed"]) == 0.95m
                    && (string)data["voice_home"] == "../HachiMic-data", "preservation");
                var extra = (Dictionary<string, object>)data["extra"];
                Check(serializer.Serialize(extra["list"]) == "[7,true]", "unknown fields");
                TestFlyout(controller);
                TestApi(controller, home, flag);
                Check(SpinWait.SpinUntil(delegate { return controller.GetStatus().BusyState == ""; }, 5000), "test engine exit");
                TestOpenStudio(controller, root, port);
                TestLayoutAndActivityGuards(temp);
            }
            finally
            {
                Environment.SetEnvironmentVariable("HACHIMIC_DIR", previous);
                if (Directory.Exists(temp)) Directory.Delete(temp, true);
            }
        }

        static void TestLayoutAndActivityGuards(string temp)
        {
            string prevEngine = Environment.GetEnvironmentVariable("HACHIMIC_DIR");
            string prevHook = Environment.GetEnvironmentVariable("HACHIMIC_HOOK_DIR");
            try
            {
                string repo = Path.Combine(temp, "repo");
                string hooks = Path.Combine(repo, @"examples\windows-tray-crosspet\hooks");
                Directory.CreateDirectory(hooks);
                File.WriteAllText(Path.Combine(repo, "voice.cmd"), "@exit /b 0\r\n");
                string cfgPath = Path.Combine(hooks, "agy_voice_config.json");
                File.WriteAllText(cfgPath, "{\"voice\":\"kimi\",\"voice_home\":\"inside-data\",\"port\":8794}");
                Environment.SetEnvironmentVariable("HACHIMIC_DIR", repo);
                Environment.SetEnvironmentVariable("HACHIMIC_HOOK_DIR", null);
                var cfg = new VoiceConfig();
                Check(Path.GetFullPath(cfg.EngineRoot) == Path.GetFullPath(repo), "engine root layout");
                Check(Path.GetFullPath(cfg.HookRoot) == Path.GetFullPath(hooks), "hook root layout");
                bool rejected = false;
                try { cfg.Read(new VoiceStatus()); }
                catch (InvalidDataException) { rejected = true; }
                Check(rejected, "reject voice_home inside checkout");

                string[] bodies = new[] {
                    "{\"tempo\":false,\"voices\":[]}",
                    "{\"tempo\":false,\"busy\":false,\"voices\":[]}",
                    "{\"tempo\":false,\"busy\":true,\"voices\":[]}",
                };
                bool[] expectedReported = new[] { false, true, true };
                bool[] expectedBusy = new[] { false, false, true };
                var ctl = new VoiceController();
                for (int i = 0; i < bodies.Length; i++)
                {
                    var listener = new TcpListener(IPAddress.Loopback, 0);
                    listener.Start();
                    int p = ((IPEndPoint)listener.LocalEndpoint).Port;
                    string payload = bodies[i];
                    var th = new Thread(new ThreadStart(delegate
                    {
                        try
                        {
                            using (var c = listener.AcceptTcpClient())
                            using (var s = c.GetStream())
                            using (var r = new StreamReader(s))
                            {
                                r.ReadLine();
                                while (!String.IsNullOrEmpty(r.ReadLine())) { }
                                byte[] reply = Encoding.ASCII.GetBytes("HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: "
                                    + payload.Length + "\r\n\r\n" + payload);
                                s.Write(reply, 0, reply.Length);
                            }
                        }
                        finally { listener.Stop(); }
                    }));
                    th.IsBackground = true;
                    th.Start();
                    var info = ctl.QueryEngineInfo(p);
                    th.Join(3000);
                    Check(info.Online && info.ActivityReported == expectedReported[i] && info.Busy == expectedBusy[i],
                        "activity status guard " + i);
                }
            }
            finally
            {
                Environment.SetEnvironmentVariable("HACHIMIC_DIR", prevEngine);
                Environment.SetEnvironmentVariable("HACHIMIC_HOOK_DIR", prevHook);
            }
        }

        static void LaunchCrossPetIfNotRunning()
        {
            var pets = Process.GetProcessesByName("CrossPet");
            foreach (var pet in pets) pet.Dispose();
            if (pets.Length > 0) return;
            foreach (string path in new[] {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "CrossPet.lnk"),
                Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"..\..\..\desktop-pets\CrossPet\CrossPet\CrossPet.exe")),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\CrossPet\CrossPet.exe")
            })
            {
                if (!File.Exists(path)) continue;
                try
                {
                    using (var pet = Process.Start(new ProcessStartInfo(path) { UseShellExecute = true })) { }
                    return;
                }
                catch (System.ComponentModel.Win32Exception) { }
            }
        }

        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length == 1 && args[0] == "--test-self")
            {
                try { Test(); Console.WriteLine("PASS"); return 0; }
                catch (Exception ex) { Console.Error.WriteLine(ex); return 1; }
            }
            if (args.Length == 1 && args[0] == "--ensure-token")
            {
                try
                {
                    var controller = new VoiceController();
                    var status = new VoiceStatus();
                    controller.Config.Read(status);
                    Console.WriteLine(controller.Config.EnsureApiToken(status.Home));
                    return 0;
                }
                catch (Exception ex) { Console.Error.WriteLine(ex.Message); return 1; }
            }
            bool createdNew;
            using (var mutex = new Mutex(true, @"Local\HachiMicTray_SingleInstance", out createdNew))
            {
                if (Array.IndexOf(args, "--with-pet") >= 0) LaunchCrossPetIfNotRunning();
                if (!createdNew) return 0;
                try
                {
                    try { if (!SetProcessDpiAwarenessContext(new IntPtr(-4))) SetProcessDPIAware(); }
                    catch (EntryPointNotFoundException) { SetProcessDPIAware(); }
                    Application.EnableVisualStyles();
                    Application.SetCompatibleTextRenderingDefault(false);
                    using (var context = new TrayContext()) Application.Run(context);
                }
                finally { mutex.ReleaseMutex(); }
            }
            return 0;
        }
    }
}
