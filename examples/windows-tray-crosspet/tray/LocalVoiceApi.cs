using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

namespace HachiMicControl
{
    internal sealed class LocalVoiceApi : IDisposable
    {
        const string Origin = "https://crosspet.app";
        const string Cors = "Access-Control-Allow-Origin: " + Origin + "\r\nVary: Origin\r\nCache-Control: no-store\r\nConnection: close\r\n";
        readonly VoiceController controller;
        readonly string token;
        readonly Action onStateChanged;
        readonly int requestedPort;
        readonly HashSet<TcpClient> clients = new HashSet<TcpClient>();
        TcpListener listener;
        volatile bool disposed;
        public int Port { get; private set; }
        public string LastError { get; private set; }

        public LocalVoiceApi(VoiceController controller, string token, Action onStateChanged, int port = 18794)
        {
            this.controller = controller;
            this.token = token;
            this.onStateChanged = onStateChanged;
            requestedPort = port;
            LastError = "";
        }

        public void Start()
        {
            lock (clients)
            {
                if (disposed || listener != null) return;
                try
                {
                    listener = new TcpListener(IPAddress.Loopback, requestedPort);
                    listener.ExclusiveAddressUse = true;
                    listener.Start(8);
                    Port = ((IPEndPoint)listener.LocalEndpoint).Port;
                    LastError = "";
                    new Thread(Accept) { IsBackground = true }.Start();
                }
                catch (Exception ex)
                {
                    LastError = ex.Message;
                    if (listener != null) listener.Stop();
                    listener = null;
                }
            }
        }

        void Accept()
        {
            try
            {
                while (!disposed)
                {
                    TcpClient client = listener.AcceptTcpClient();
                    lock (clients)
                    {
                        if (disposed || clients.Count >= 8) { client.Close(); continue; }
                        clients.Add(client);
                        ThreadPool.QueueUserWorkItem(delegate { Serve(client); });
                    }
                }
            }
            catch (Exception ex) { if (!disposed) LastError = ex.Message; }
        }

        public void Dispose()
        {
            lock (clients)
            {
                if (disposed) return;
                disposed = true;
                if (listener != null) listener.Stop();
                foreach (var client in clients) client.Close();
            }
        }

        static void Reply(Stream stream, string status, bool cors, object data = null, string extra = "")
        {
            byte[] body = status.StartsWith("204", StringComparison.Ordinal) ? new byte[0] :
                Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(data ?? new { ok = false, error = status }));
            string head = "HTTP/1.1 " + status + "\r\n" + (cors ? Cors : "") + extra;
            if (body.Length != 0) head += "Content-Type: application/json; charset=utf-8\r\nContent-Length: " + body.Length + "\r\n";
            byte[] bytes = Encoding.ASCII.GetBytes(head + "\r\n");
            stream.Write(bytes, 0, bytes.Length);
            if (body.Length != 0) stream.Write(body, 0, body.Length);
        }

        void Serve(TcpClient client)
        {
            try
            {
                client.ReceiveTimeout = client.SendTimeout = 2000;
                using (var stream = client.GetStream())
                {
                    var head = new StringBuilder();
                    for (int i = 0; i < 8192; i++)
                    {
                        int b = stream.ReadByte();
                        if (b < 0) return;
                        if (b > 126 || (b < 32 && b != 9 && b != 10 && b != 13))
                        {
                            Reply(stream, "400 Bad Request", false);
                            return;
                        }
                        head.Append((char)b);
                        int n = head.Length;
                        if (b == 10 && n >= 4 && head[n-4] == '\r' && head[n-3] == '\n' && head[n-2] == '\r')
                        {
                            Handle(stream, head.ToString(0, n - 4));
                            client.Client.Shutdown(SocketShutdown.Send);
                            return;
                        }
                    }
                    Reply(stream, "431 Request Header Fields Too Large", false);
                }
            }
            catch (IOException) { }
            catch (SocketException) { }
            catch (ObjectDisposedException) { }
            catch (InvalidOperationException) { }
            finally
            {
                lock (clients) clients.Remove(client);
                client.Close();
            }
        }

        bool Authorized(string value)
        {
            int diff = token.Length ^ value.Length;
            for (int i = 0; i < token.Length; i++)
                diff |= token[i] ^ (i < value.Length ? value[i] : 0);
            return diff == 0;
        }

        void Handle(Stream stream, string head)
        {
            string[] lines = head.Split(new[] { "\r\n" }, StringSplitOptions.None);
            string[] request = lines[0].Split(' ');
            var headers = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 1; i < lines.Length; i++)
            {
                int colon = lines[i].IndexOf(':');
                string name = colon > 0 ? lines[i].Substring(0, colon) : "";
                if (!Regex.IsMatch(name, @"\A[!#$%&'*+.^_~|a-zA-Z0-9-]+\z") || headers.ContainsKey(name)
                    || lines[i].IndexOfAny(new[] { '\r', '\n' }) >= 0)
                {
                    Reply(stream, "400 Bad Request", false);
                    return;
                }
                headers.Add(name, lines[i].Substring(colon + 1).Trim(' ', '\t'));
            }
            Func<string,string> header = delegate(string name)
            {
                string value;
                return headers.TryGetValue(name, out value) ? value : "";
            };
            bool cors = header("Origin") == Origin;
            if (!cors || !String.Equals(header("Host"), "127.0.0.1:" + Port, StringComparison.OrdinalIgnoreCase))
            {
                Reply(stream, "403 Forbidden", cors);
                return;
            }
            if (request.Length != 3 || request[2] != "HTTP/1.1" || headers.ContainsKey("Transfer-Encoding"))
            {
                Reply(stream, "400 Bad Request", true);
                return;
            }
            int length = 0;
            if (headers.ContainsKey("Content-Length") && !Int32.TryParse(header("Content-Length"),
                System.Globalization.NumberStyles.None, System.Globalization.CultureInfo.InvariantCulture, out length))
            {
                Reply(stream, "400 Bad Request", true);
                return;
            }
            if (length > 4096) { Reply(stream, "413 Payload Too Large", true); return; }
            string method = request[0], path = request[1];
            if (path != "/v1/status" && path != "/v1/mute" && path != "/v1/wake") { Reply(stream, "404 Not Found", true); return; }
            if (method == "OPTIONS")
            {
                string extra = "Access-Control-Allow-Methods: GET, PUT, POST, OPTIONS\r\n" +
                    "Access-Control-Allow-Headers: Content-Type, X-HachiMic-Token\r\nAccess-Control-Max-Age: 600\r\n";
                if (String.Equals(header("Access-Control-Request-Private-Network"), "true", StringComparison.OrdinalIgnoreCase))
                    extra += "Access-Control-Allow-Private-Network: true\r\n";
                Reply(stream, "204 No Content", true, null, extra);
                return;
            }
            bool wake = path == "/v1/wake";
            if (method != (path == "/v1/status" ? "GET" : wake ? "POST" : "PUT")) { Reply(stream, "405 Method Not Allowed", true); return; }
            if (!Authorized(header("X-HachiMic-Token"))) { Reply(stream, "401 Unauthorized", true); return; }
            bool muted = false;
            if (method != "GET")
            {
                if (!String.Equals(header("Content-Type").Split(';')[0].Trim(), "application/json", StringComparison.OrdinalIgnoreCase))
                {
                    Reply(stream, "415 Unsupported Media Type", true);
                    return;
                }
                byte[] bytes = new byte[length];
                for (int offset = 0; offset < length;)
                {
                    int count = stream.Read(bytes, offset, length - offset);
                    if (count == 0) return;
                    offset += count;
                }
                if (!ParseControl(bytes, wake, out muted)) { Reply(stream, "400 Bad Request", true); return; }
            }
            VoiceStatus s;
            try
            {
                if (method != "GET")
                {
                    s = wake ? controller.RequestWake(muted) : controller.SetMuted(muted);
                    if (!disposed && onStateChanged != null) onStateChanged();
                }
                else s = controller.GetStatus();
            }
            catch (Exception) { Reply(stream, "500 Internal Server Error", true); return; }
            Reply(stream, "200 OK", true, new {
                ok = true, muted = s.Muted, enabled = s.Enabled, configValid = s.ConfigValid,
                serverRunning = s.ServerRunning, speaking = s.Speaking, busy = s.BusyState,
                stopFailed = s.StopFailed, error = s.LastError
            });
        }

        // JavaScriptSerializer also accepts unquoted keys and single quotes.
        // Validate the flat control object before decoding its fields.
        const string JsonString = @"""(?:[^""\\\x00-\x1f]|\\(?:[""\\/bfnrt]|u[0-9a-fA-F]{4}))*""";
        const string Space = @"[ \t\r\n]*";
        static readonly Regex Field = new Regex(@"\G" + Space + "(" + JsonString + ")" + Space + ":" + Space +
            "(" + JsonString + @"|true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)" + Space + @"([,}])");

        static bool ParseControl(byte[] bytes, bool wake, out bool muted)
        {
            muted = false;
            string json;
            try { json = new UTF8Encoding(false, true).GetString(bytes).Trim(' ', '\t', '\r', '\n'); }
            catch (DecoderFallbackException) { return false; }
            if (!json.StartsWith("{", StringComparison.Ordinal)) return false;
            if (wake && Regex.IsMatch(json, @"^\{[ \t\r\n]*\}$")) return true;
            string target = wake ? "unmute" : "muted";
            var keys = new HashSet<string>();
            int offset = 1;
            while (offset < json.Length)
            {
                Match field = Field.Match(json, offset);
                if (!field.Success) return false;
                string key = new JavaScriptSerializer().Deserialize<string>(field.Groups[1].Value);
                if (!keys.Add(key)) return false;
                if (wake && key != target) return false;
                if (key == target && !Boolean.TryParse(field.Groups[2].Value, out muted)) return false;
                offset += field.Length;
                if (field.Groups[3].Value == "}") return offset == json.Length && keys.Contains(target);
            }
            return false;
        }
    }
}
