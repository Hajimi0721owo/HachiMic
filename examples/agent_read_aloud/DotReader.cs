// Poll the foreground Store app only. Never activate, click, scroll or restore a window.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Automation;

internal sealed class DotTail
{
    string view, tail, candidate, sample;
    long until, since;

    // Require an observed send after the baseline. Never read self or historical text.
    public string Observe(string list, string row, string previous, bool self, Func<string> read,
                          long now, string beforeSelf = null)
    {
        if (view == list && row == tail) { candidate = sample = null; return null; }
        // The send and a placeholder or reply can both arrive between polls.
        if (!self && view == list && previous != null && beforeSelf != null && beforeSelf == tail) {
            tail = previous; candidate = sample = null; until = now + 180000;
        }
        bool appended = view == list && previous == tail && tail != null;
        if (appended && !self && now < until) {
            string text = read();
            if (candidate != row || sample != text || String.IsNullOrEmpty(text)) {
                candidate = row; sample = text; since = now;
                return null;
            }
            if (now - since < 1500) return null;
            tail = row; until = 0; candidate = sample = null;
            return text;
        }
        view = list; tail = row; candidate = sample = null;
        until = appended && self ? now + 180000 : 0;
        return null;
    }
}

internal static class DotReader
{
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern IntPtr OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32.dll")] static extern bool CloseDesktop(IntPtr desktop);
    static readonly string Sender = Environment.GetEnvironmentVariable("HACHIMIC_DOT_SENDER");
    static readonly Regex Skip = new Regex(@"[ -](table|tablecontainer|code|codeblock)(?=[ -])| pre ", RegexOptions.IgnoreCase);
    static readonly TreeWalker Walk = TreeWalker.RawViewWalker;
    static readonly Stopwatch Clock = Stopwatch.StartNew();
    static readonly string Root = Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.ProgramFiles), @"WindowsApps\OpenAI.Codex_");
    static volatile bool finished;

    static bool Foreground(IntPtr w)
    {
        return w != IntPtr.Zero && GetForegroundWindow() == w && IsWindowVisible(w) && !IsIconic(w);
    }

    static bool Allowed(IntPtr w)
    {
        int pid;
        if (!Foreground(w) || GetWindowThreadProcessId(w, out pid) == 0) return false;
        var desktop = OpenInputDesktop(0, false, 1); // DESKTOP_READOBJECTS, no desktop switch.
        if (desktop == IntPtr.Zero) return false;
        CloseDesktop(desktop);
        using (var p = Process.GetProcessById(pid)) {
            if (!p.ProcessName.Equals("ChatGPT", StringComparison.OrdinalIgnoreCase)) return false;
            string path = p.MainModule.FileName;
            return path.StartsWith(Root, StringComparison.OrdinalIgnoreCase)
                && path.EndsWith(@"\app\ChatGPT.exe", StringComparison.OrdinalIgnoreCase);
        }
    }

    static string Id(AutomationElement e) { return String.Join(".", e.GetRuntimeId()); }
    static string Css(AutomationElement e) { return " " + e.Current.ClassName + " "; }

    static AutomationElement List(AutomationElement root)
    {
        // Electron can omit layout groups from the default Control view.
        var cache = new CacheRequest { TreeFilter = Automation.RawViewCondition };
        cache.Add(AutomationElement.ClassNameProperty);
        cache.Add(AutomationElement.IsOffscreenProperty);
        var groups = new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Group);
        AutomationElementCollection nodes;
        using (cache.Activate()) nodes = root.FindAll(TreeScope.Descendants, groups);
        AutomationElement found = null;
        foreach (AutomationElement node in nodes) {
            string css = " " + node.Cached.ClassName + " ";
            if (node.Cached.IsOffscreen || !css.Contains(" message-list ") ||
                !css.Contains("--orbit-messages-content-x") || !css.Contains("--thread-content-max-width")) continue;
            if (found != null) return null;
            found = node;
        }
        return found;
    }

    static AutomationElement Row(AutomationElement e)
    {
        for (int i = 0; i < 18 && e != null; i++, e = Walk.GetPreviousSibling(e))
            if (Css(e).Contains(" message-row ")) return e;
        return null;
    }

    static void Append(AutomationElement e, bool bubble, StringBuilder body, int depth)
    {
        if (depth > 32 || body.Length > 30000) throw new InvalidDataException();
        string css = Css(e);
        if (css.Contains(" reply-reference ") || css.Contains(" message-meta ") ||
            css.Contains(" message-reactions ") || (!bubble && css.Contains(" message-content-presentation ")) ||
            Skip.IsMatch(css)) return;
        bubble |= css.Contains(" message-bubble ");
        var kind = e.Current.ControlType;
        if (kind == ControlType.Text && bubble && !e.Current.IsOffscreen)
            body.AppendLine(e.Current.Name);
        if (kind != ControlType.Group && kind != ControlType.Hyperlink && kind != ControlType.List &&
            kind != ControlType.ListItem && kind != ControlType.Custom) return;
        for (var c = Walk.GetFirstChild(e); c != null; c = Walk.GetNextSibling(c))
            Append(c, bubble, body, depth + 1);
    }

    static string Read(IntPtr w, AutomationElement row)
    {
        string css = Css(row);
        if (!Foreground(w) || row.Current.IsOffscreen || css.Contains(" self ") ||
            css.Contains(" pending ") || css.Contains(" streaming ") ||
            css.Contains(" is-streaming ") || css.Contains(" show-sender ") || css.Contains(" assistant ") ||
            row.Current.Name != Sender) return null;
        var body = new StringBuilder();
        for (var c = Walk.GetFirstChild(row); c != null; c = Walk.GetNextSibling(c))
            Append(c, false, body, 0);
        return body.Length > 30000 ? null : body.ToString().Trim();
    }

    static bool Poll(DotTail state)
    {
        var w = GetForegroundWindow();
        if (!Allowed(w)) return false;
        var list = List(AutomationElement.FromHandle(w));
        if (list == null || !Foreground(w)) return false;
        var row = Row(Walk.GetLastChild(list));
        if (row == null || row.Current.IsOffscreen) return false;
        // A long reply may push its predecessor offscreen. Use only structural metadata there.
        var previous = Row(Walk.GetPreviousSibling(row));
        var beforeSelf = previous != null && Css(previous).Contains(" self ")
            ? Row(Walk.GetPreviousSibling(previous)) : null;
        string view = w + ":" + Id(list), id = Id(row);
        string text = state.Observe(view, id, previous == null ? null : Id(previous),
            Css(row).Contains(" self "), () => Read(w, row), Clock.ElapsedMilliseconds,
            beforeSelf == null ? null : Id(beforeSelf));
        if (text != null) {
            var last = Row(Walk.GetLastChild(list));
            if (last == null || last.Current.IsOffscreen || id != Id(last) || !Allowed(w) || finished) return false;
            byte[] key = Encoding.UTF8.GetBytes(view + ":" + id + ":" + text);
            using (var sha = SHA256.Create())
                Console.WriteLine("reply " + BitConverter.ToString(sha.ComputeHash(key)).Replace("-", "")
                                  + " " + Convert.ToBase64String(Encoding.UTF8.GetBytes(text)));
        }
        return Foreground(w);
    }

    [MTAThread] static int Main()
    {
        if (!Console.IsInputRedirected || !Console.IsOutputRedirected || String.IsNullOrWhiteSpace(Sender)) return 2;
        Console.OutputEncoding = new UTF8Encoding(false);
        var stop = new Thread(() => { try { Console.Read(); } catch (IOException) {} finished = true; });
        stop.IsBackground = true;
        stop.Start();
        var state = new DotTail();
        long nextTick = 0;
        while (!finished) {
            try { if (!Poll(state)) state = new DotTail(); }
            catch (Exception) { state = new DotTail(); } // UIA elements can disappear at any point.
            try {
                // Wake the parent's blocking pipe read so Ctrl+C also works when idle.
                if (Clock.ElapsedMilliseconds >= nextTick) {
                    Console.WriteLine("tick");
                    nextTick = Clock.ElapsedMilliseconds + 1000;
                }
                Console.Out.Flush();
            } catch (IOException) { return 0; }
            Thread.Sleep(400);
        }
        return 0;
    }
}
