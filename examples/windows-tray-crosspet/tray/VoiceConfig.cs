using System;
using System.IO;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.RegularExpressions;
using System.Text;
using System.Collections.Generic;
using System.Web.Script.Serialization;

namespace HachiMicControl
{
    internal sealed class VoiceConfig
    {
        public readonly string EngineRoot;
        public readonly string HookRoot;
        public string Root { get { return HookRoot; } }
        public string FileName { get { return Path.Combine(HookRoot, "agy_voice_config.json"); } }
        string Flag { get { return Path.Combine(HookRoot, "voice_muted.flag"); } }
        public bool Muted { get { return File.Exists(Flag); } }
        static readonly Encoding Utf8 = new UTF8Encoding(false, true);

        static string ResolveHookRoot(string engineRoot)
        {
            string envHook = Environment.GetEnvironmentVariable("HACHIMIC_HOOK_DIR");
            if (!String.IsNullOrWhiteSpace(envHook)) return Path.GetFullPath(envHook);
            if (File.Exists(Path.Combine(engineRoot, "agy_voice_config.json"))
                || File.Exists(Path.Combine(engineRoot, "agy_voice_hook.py"))) return engineRoot;
            string exampleHooks = Path.Combine(engineRoot, @"examples\windows-tray-crosspet\hooks");
            if (Directory.Exists(exampleHooks)) return exampleHooks;
            return engineRoot;
        }

        public static bool IsInsideDirectory(string candidate, string parent)
        {
            if (String.IsNullOrWhiteSpace(candidate) || String.IsNullOrWhiteSpace(parent)) return false;
            string normC = Path.GetFullPath(candidate).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string normP = Path.GetFullPath(parent).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (String.Equals(normC, normP, StringComparison.OrdinalIgnoreCase)) return true;
            return normC.StartsWith(normP + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);
        }

        static string DefaultVoiceHome()
        {
            string overrideHome = Environment.GetEnvironmentVariable("VOICE_HOME");
            if (!String.IsNullOrWhiteSpace(overrideHome)) return Path.GetFullPath(overrideHome);
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (String.IsNullOrWhiteSpace(local))
                local = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), @"AppData\Local");
            return Path.GetFullPath(Path.Combine(local, "HachiMic"));
        }

        public VoiceConfig()
        {
            string envEngine = Environment.GetEnvironmentVariable("HACHIMIC_DIR");
            if (!String.IsNullOrWhiteSpace(envEngine))
            {
                EngineRoot = Path.GetFullPath(envEngine);
                HookRoot = ResolveHookRoot(EngineRoot);
                return;
            }
            string foundEngine = null;
            string foundHook = null;
            DirectoryInfo dir = new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory);
            while (dir != null)
            {
                if (foundEngine == null && File.Exists(Path.Combine(dir.FullName, "voice.cmd")))
                    foundEngine = dir.FullName;
                if (foundHook == null)
                {
                    string nestedHooks = Path.Combine(dir.FullName, "hooks");
                    string sibling = Path.Combine(dir.FullName, "HachiMic");
                    if (File.Exists(Path.Combine(nestedHooks, "agy_voice_hook.py"))
                        || File.Exists(Path.Combine(nestedHooks, "agy_voice_config.json")))
                        foundHook = nestedHooks;
                    else if (File.Exists(Path.Combine(sibling, "agy_voice_config.json"))
                        || File.Exists(Path.Combine(sibling, "agy_voice_hook.py")))
                        foundHook = sibling;
                }
                dir = dir.Parent;
            }
            EngineRoot = foundEngine ?? Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"..\..\..\.."));
            string envHookFallback = Environment.GetEnvironmentVariable("HACHIMIC_HOOK_DIR");
            if (!String.IsNullOrWhiteSpace(envHookFallback)) HookRoot = Path.GetFullPath(envHookFallback);
            else HookRoot = foundHook ?? ResolveHookRoot(EngineRoot);
        }

        static void RestrictAccess(string path)
        {
            try
            {
                using (var identity = WindowsIdentity.GetCurrent())
                {
                    var acl = new FileSecurity();
                    acl.SetAccessRuleProtection(true, false);
                    acl.AddAccessRule(new FileSystemAccessRule(identity.User, FileSystemRights.FullControl, AccessControlType.Allow));
                    File.SetAccessControl(path, acl);
                }
            }
            catch (Exception) { /* Best effort on filesystems without Windows ACLs. */ }
        }

        public string EnsureApiToken(string home)
        {
            Directory.CreateDirectory(home);
            string path = Path.Combine(home, "local_api.token");
            using (var mutex = new System.Threading.Mutex(false, @"Local\HachiMicTray_Token"))
            {
                try { mutex.WaitOne(); }
                catch (System.Threading.AbandonedMutexException) { }
                try
                {
                    bool exists = File.Exists(path);
                    string token = "";
                    if (exists)
                    {
                        try { token = Utf8.GetString(File.ReadAllBytes(path)).TrimStart('\uFEFF').Trim(); }
                        catch (DecoderFallbackException) { }
                    }
                    if (!Regex.IsMatch(token, @"\A[a-zA-Z0-9]{32,128}\z"))
                    {
                        byte[] bytes = new byte[32];
                        using (var rng = new RNGCryptoServiceProvider()) rng.GetBytes(bytes);
                        token = BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
                        string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
                        try
                        {
                            File.WriteAllText(temp, token, Utf8);
                            RestrictAccess(temp);
                            if (exists) File.Replace(temp, path, null);
                            else File.Move(temp, path);
                        }
                        finally { File.Delete(temp); }
                    }
                    RestrictAccess(path);
                    return token;
                }
                finally { mutex.ReleaseMutex(); }
            }
        }

        public void SetMuted(bool value)
        {
            if (value) File.WriteAllText(Flag, "muted\n", Utf8);
            else File.Delete(Flag);
        }

        static T Field<T>(Dictionary<string, object> data, string key, T fallback)
        {
            object value;
            if (!data.TryGetValue(key, out value)) return fallback;
            if (!(value is T)) throw new InvalidDataException("配置字段类型错误 " + key);
            return (T)value;
        }

        static double Number(object value, double min, double max, string key)
        {
            if (value is decimal && ((decimal)value < (decimal)min || (decimal)value > (decimal)max))
                throw new ArgumentException("配置数值无效 " + key);
            if (value is int || value is long || value is decimal || value is double)
            {
                double number = Convert.ToDouble(value);
                if (number >= min && number <= max) return number;
            }
            throw new ArgumentException("配置数值无效 " + key);
        }

        static double Speed(object value)
        {
            return Math.Round(Number(value, 0.70, 1.50, "speed"), 2, MidpointRounding.AwayFromZero);
        }

        public Dictionary<string, object> Read(VoiceStatus status)
        {
            string json = File.ReadAllText(FileName, Utf8);
            var data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(json);
            if (data == null) throw new InvalidDataException("配置为空");
            status.Enabled = Field(data, "enabled", true);
            status.Voice = Field(data, "voice", "kimi");
            object number;
            status.Volume = data.TryGetValue("volume", out number) ? (int)Number(number, 0, 100, "volume") : 100;
            status.Speed = data.TryGetValue("speed", out number) ? Speed(number) : 1.0;
            status.Port = Field(data, "port", 8794);
            status.MaxChars = Field(data, "max_chars", 85);
            status.MeowStyle = Field(data, "meow_style", true);
            status.ChineseSpeechMode = Field(data, "chinese_speech_mode", true);
            if (status.Port < 1 || status.Port > 65535) throw new InvalidDataException("端口无效");
            string home = Field(data, "voice_home", "");
            status.Home = String.IsNullOrWhiteSpace(home)
                ? DefaultVoiceHome()
                : Path.GetFullPath(Path.Combine(EngineRoot, home.Trim()));
            if (IsInsideDirectory(status.Home, EngineRoot))
                throw new InvalidDataException("voice_home 必须位于源码目录之外");
            status.ConfigValid = true;
            return data;
        }

        public void Update(string key, object value)
        {
            UpdateMany(new Dictionary<string, object> { { key, value } });
        }

        static object Validate(string key, object value)
        {
            switch (key)
            {
                case "volume":
                    if (value is int) return (int)Number(value, 0, 100, key);
                    break;
                case "speed":
                    return (decimal)Speed(value);
                case "voice":
                    if (value is string && Regex.IsMatch((string)value, @"\A[a-zA-Z0-9_-]{1,64}\z")) return value;
                    break;
                case "max_chars":
                    if (object.Equals(value, 60) || object.Equals(value, 85) || object.Equals(value, 120)) return value;
                    break;
                case "enabled":
                case "meow_style":
                case "chinese_speech_mode":
                    if (value is bool) return value;
                    break;
            }
            throw new ArgumentException("无效选项 " + key);
        }

        public void UpdateMany(IDictionary<string, object> updates)
        {
            if (updates == null) throw new ArgumentNullException("updates");
            var data = Read(new VoiceStatus());
            foreach (var pair in updates) data[pair.Key] = Validate(pair.Key, pair.Value);
            string temp = FileName + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllText(temp, new JavaScriptSerializer().Serialize(data), Utf8);
                File.Replace(temp, FileName, null);
            }
            finally { File.Delete(temp); }
        }
    }
}
