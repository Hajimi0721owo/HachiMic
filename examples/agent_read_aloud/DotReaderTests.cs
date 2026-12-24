using System;

// Compile with /main:DotReaderTests. Never query a real desktop in these checks.
internal static class DotReaderTests
{
    static void Main()
    {
        var state = new DotTail();
        Func<string> forbidden = () => { throw new Exception("Unexpected body read"); };
        state.Observe("A", "1", null, false, forbidden, 0);
        state.Observe("A", "2", "1", false, forbidden, 1);
        state.Observe("A", "3", "2", true, forbidden, 2);
        if (state.Observe("A", "4", "3", false, () => "partial", 3) != null ||
            state.Observe("A", "4", "3", false, () => "done", 2000) != null ||
            state.Observe("A", "4", "3", false, () => "done", 3499) != null ||
            state.Observe("A", "4", "3", false, () => "done", 3500) != "done")
            throw new Exception("Unstable or missing reply");
        state.Observe("A", "4", "3", false, forbidden, 3600);
        state.Observe("A", "5", "4", true, forbidden, 3700);
        state.Observe("B", "6", "5", false, forbidden, 3800);
        state.Observe("B", "7", "6", true, forbidden, 3900);
        state.Observe("B", "8", "missing", false, forbidden, 4000);
        state.Observe("B", "9", "8", true, forbidden, 4100);
        state.Observe("B", "10", "9", false, forbidden, 184100);

        // Only row IDs are needed for the hidden predecessor and its anchor.
        if (state.Observe("B", "pending", "11", false, () => null, 185000, "10") != null ||
            state.Observe("B", "12", "11", false, () => "ok", 186000, "10") != null ||
            state.Observe("B", "12", "11", false, () => "ok", 187500, "10") != "ok")
            throw new Exception("Lost a send and pending reply between polls");
        if (state.Observe("B", "14", "13", false, () => "fast", 188000, "12") != null ||
            state.Observe("B", "14", "13", false, () => "fast", 189500) != "fast")
            throw new Exception("Lost a fast reply");
        state.Observe("B", "16", "15", false, forbidden, 190000, "wrong-anchor");
        state.Observe("C", "18", "17", false, forbidden, 191000, "16");
    }
}
