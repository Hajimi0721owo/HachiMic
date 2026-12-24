"""Select short, visible prose from final replies. Not a general secret scanner."""
import re


_SECRET = re.compile(
    r"(?i)(?:api[ _-]?key|secret|token|password|passwd|private[ _-]?key|密碼|密码|金鑰|密钥|令牌)"
    r"[`*'\"\s]*(?:[:：=]|是|為|为|\bis\b)|\bbearer\s+\S+|"
    r"\b(?:sk-|gh[pousr]_|github_pat_|AIza|AKIA|xox[baprs]-)[\w-]{10,}|"
    r"\beyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]{6,}"
)
_BLOCK = re.compile(
    r"(?is)<!--.*?(?:-->|\Z)|<(table|pre|code|script|style|think|analysis)\b.*?(?:</\1\s*>|\Z)|"
    r"-----BEGIN [^\n]*PRIVATE KEY-----.*?(?:-----END [^\n]*PRIVATE KEY-----|\Z)"
)
_LINK = re.compile(r"(!?)\[([^\[\]]*)\]\((?:[^()]|\([^()]*\))*\)")
_LOCATION = re.compile(
    r"""(?i)["'](?:[a-z]:[\\/]|\\\\|/)[^"']*["']|"""
    r"(?:[a-z][a-z0-9+.-]{0,20}://|www\.|[a-z]:[\\/]|\\\\|(?<!\w)(?:~|\.{1,2})?/)"
    r"[^\s，。！？、；：<>\[\]()（）「」『』\"']+|"
    r"(?<![\w./-])(?:[\w.-]+/)+[\w.-]+\.[a-z0-9]{1,10}(?::\d+)?"
)
_MIXED = re.compile(r"[A-Za-zＡ-Ｚａ-ｚ\d]")
_HAN = re.compile(r"[〇㐀-䶿一-鿿]")
_BREAK = re.compile(r"([。！？；!?;]|\.(?=\s)|\n)|([，、：,])|\s")


def _chinese(line):
    line = line.translate(str.maketrans(",!?;:", "，！？；："))
    line = re.sub(r"[.．]+(?=\s|$|[〇㐀-䶿一-鿿])", "。", line)
    kept = []
    for body, end in re.findall(r"([^，。！？；]*)([，。！？；]+[」』”’]*|$)", line):
        if _MIXED.search(body):
            if kept and kept[-1].endswith("，") and not end.startswith("，"):
                kept[-1] = kept[-1][:-1] + "。"
        else:
            kept.append(body.strip() + end)
    clean = re.sub(r"[^〇㐀-䶿一-鿿，。！？、；：…「」『』“”‘’]+", " ", "".join(kept))
    return clean.lstrip("，。！？、；：…」』”’ ") if _HAN.search(clean) else ""


def _lines(text, chinese_only):
    def redact(match):
        # Keep a marker for a visible mixed-language span until its clause is discarded.
        return "x" if chinese_only and _MIXED.search(match[0]) else " "

    text = re.split(r"(?i)<oai-mem-citation\b", text, 1)[0]
    fence = ""
    for raw in _BLOCK.sub(" ", text).splitlines():
        line = raw.strip().lstrip(" >")
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
            continue
        opening = re.match(r"`{3,}|~{3,}", line)
        if opening:
            fence = opening[0]
            continue
        if _SECRET.search(line) or re.match(r"::[\w-]+\{|^\[[^\]]+\]:", line):
            continue
        line = re.sub(r"\ue200[^\ue201]*\ue201?|【[^【】†]*†[^【】]*】|<\|[^<>]*\|>", " ", line)
        line = re.sub(r"`+[^`]*`*", redact, line)
        if "|" in line:  # Also skip Markdown table rows without outer pipes.
            continue
        line = _LINK.sub(lambda m: "" if m[1] else m[2], line)
        line = re.sub(r"<(?:/?[a-zA-Z]|!)[^<>]*>", " ", line)
        line = _LOCATION.sub(redact, line)
        line = re.sub(r"^(?:#+\s*|(?:[-+*]|\d+[.)])\s+)|[*~]{2,}|__", "", line)
        line = re.sub(r"(?<!\w)([*_])(?!\s)([^*_]+)(?<!\s)\1(?!\w)", r"\2", line)
        if chinese_only:
            line = _chinese(line)
        line = re.sub(r" +([，。！？、；：,.!?;:])", r"\1", " ".join(line.split()))
        if any(c.isalnum() for c in line):
            yield line


def phrases(text: str, *, chinese_only: bool = False) -> list[str]:
    """Reject oversized replies as a whole rather than speaking a partial answer."""
    if not isinstance(text, str) or len(text) > 32768:
        return []
    if re.search(r"[\x00-\x08\x0e-\x1f\ud800-\udfff]", text):
        return []
    rest = "\n".join(_lines(text, chinese_only))
    parts = []
    while rest:
        if len(parts) == 10:
            return []
        stop = 120
        if len(rest) > stop:
            # Prefer sentence boundaries, then commas, then spaces within the window.
            choices = [m for m in _BREAK.finditer(rest, 0, stop) if m.end() >= 40]
            if choices:
                stop = min(choices, key=lambda m: (m.lastindex or 3, -m.end())).end()
        part, rest = rest[:stop].strip().replace("\n", " "), rest[stop:].lstrip()
        if any(c.isalnum() for c in part):
            parts.append(part)
    return parts
