"""Minimal DokuWiki-syntax -> HTML renderer (covers the syntax used on is-candar.org)."""
import html, re, unicodedata

IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp")
INTERWIKI = {
    "wp": "https://en.wikipedia.org/wiki/{}",
    "wpjp": "https://ja.wikipedia.org/wiki/{}",
    "doku": "https://www.dokuwiki.org/{}",
    "google": "https://www.google.com/search?q={}",
}

def clean_id(s):
    """DokuWiki cleanID (sepchar '_')."""
    s = s.strip().lower().replace("/", ":")
    s = re.sub(r"[^\w:.\-]+", "_", s, flags=re.UNICODE)
    s = re.sub(r"_+", "_", s)
    s = re.sub(r":[:._\-]*", ":", s)
    return s.strip(":._-")

def section_id(title, used):
    s = re.sub(r"[^\w\-.]+", "_", title.strip().lower(), flags=re.UNICODE)
    s = re.sub(r"_+", "_", s).strip("_.-") or "section"
    if not re.match(r"[a-z]", s):
        s = "section" + s
    base, i = s, 1
    while s in used:
        s = f"{base}{i}"; i += 1
    used.add(s)
    return s


class Renderer:
    """ctx must provide:
       page_url(pid) -> url or None (None = page missing/hidden -> plain text)
       media_url(mid) -> url or None
       ns : current namespace ("" for root)
    """

    def __init__(self, ctx):
        self.ctx = ctx
        self.footnotes = []
        self.ids = set()
        self.headings = []

    # ---------- inline ----------
    def _resolve(self, target):
        ns = self.ctx.ns
        target = target.strip()
        if target.startswith(":"):
            return clean_id(target)
        if target.startswith("."):
            target = target.lstrip(".:")
        return clean_id(f"{ns}:{target}" if ns else target)

    def link(self, target, text):
        target = target.strip()
        if text is None:
            label = None
        else:
            self._in_link = True  # an image used as link text must not get its own <a>
            try:
                label = self.inline(text) if text.strip() else None
            finally:
                self._in_link = False
        def a(href, lab, ext=False):
            cls = ' class="ext"' if ext else ""
            tgt = ' target="_blank" rel="noopener"' if ext else ""
            return f'<a href="{html.escape(href, quote=True)}"{cls}{tgt}>{lab}</a>'
        if re.match(r"^[a-z][a-z0-9+.\-]*://", target, re.I):
            href = self.ctx.fix_url(target)
            return a(href, label or html.escape(target), ext=not href.startswith("/"))
        if re.match(r"^[\w.+\-]+@[\w\-]+\.[\w.\-]+$", target):
            return a("mailto:" + target, label or html.escape(target))
        m = re.match(r"^([a-zA-Z0-9.\-_]+)>(.*)$", target)
        if m:
            fmt = INTERWIKI.get(m.group(1).lower())
            if fmt:
                return a(fmt.format(m.group(2)), label or html.escape(m.group(2) or m.group(1)), ext=True)
            return label or html.escape(target)
        if target.startswith("\\\\"):
            return label or html.escape(target)
        page, _, anchor = target.partition("#")
        frag = "#" + clean_id(anchor) if anchor else ""
        if not page.strip():
            return a(frag, label or html.escape(anchor))
        pid = self._resolve(page)
        url = self.ctx.page_url(pid)
        lab = label or self.ctx.page_title(pid) or html.escape(page.strip().split(":")[-1])
        if url is None:
            return f'<span class="wikilink-missing">{lab}</span>'
        return a(url + frag, lab)

    def media(self, inner):
        m = re.match(r"^\s*(youtube|vimeo)\s*>\s*([\w\-]+)(?:\?(\w+))?", inner, re.I)
        if m:  # vshare plugin
            vid = m.group(2)
            w, h = {"small": (255, 143), "medium": (425, 239), "large": (520, 293)}.get((m.group(3) or "medium").lower(), (425, 239))
            src = (f"https://www.youtube-nocookie.com/embed/{vid}" if m.group(1).lower() == "youtube"
                   else f"https://player.vimeo.com/video/{vid}")
            return (f'<iframe class="video" src="{src}" width="{w}" height="{h}" loading="lazy" '
                    f'allow="encrypted-media; picture-in-picture" allowfullscreen title="Video"></iframe>')
        if re.match(r"^\s*(like|keywords|tag|description)\s*>", inner, re.I):
            return ""  # facebooklike / metadata plugins: not rendered
        src, _, title = inner.partition("|")
        lpad = src.startswith(" ")
        rpad = src.endswith(" ")
        src, _, params = src.partition("?")
        params = params.split("&") if params else []
        w = h = None; nolink = linkonly = False
        for p in params:
            if re.match(r"^\d+(x\d+)?$", p):
                w, _, h = p.partition("x")
            elif p == "nolink":
                nolink = True
            elif p == "linkonly":
                linkonly = True
        src = src.strip()
        title = title.strip()
        if re.match(r"^https?://", src, re.I):
            url = self.ctx.fix_url(src)
        else:
            mid = src[1:] if src.startswith(":") else (f"{self.ctx.ns}:{src}" if self.ctx.ns else src)
            url = self.ctx.media_url(clean_id(mid))
        fname = src.split(":")[-1].split("/")[-1]
        is_img = src.lower().endswith(IMG_EXT)
        if url is None:
            return html.escape(title or fname)
        if not is_img or linkonly:
            return f'<a href="{html.escape(url)}" class="media">{html.escape(title or fname)}</a>'
        align = ""
        if lpad and rpad:
            align = "mediacenter"
        elif lpad:
            align = "mediaright"
        elif rpad:
            align = "medialeft"
        attrs = f' src="{html.escape(url)}" alt="{html.escape(title)}"'
        if title:
            attrs += f' title="{html.escape(title)}"'
        if w:
            attrs += f' width="{w}"'
        if h:
            attrs += f' height="{h}"'
        if align:
            attrs += f' class="{align}"'
        img = f"<img{attrs} loading=\"lazy\">"
        if nolink or getattr(self, "_in_link", False) or not url.startswith("/"):
            return img
        return f'<a href="{html.escape(url)}" class="media">{img}</a>'

    def inline(self, text):
        keep = []
        def ph(s):
            keep.append(s)
            return f"\x00{len(keep)-1}\x00"
        # protected regions
        text = re.sub(r"<nowiki>(.*?)</nowiki>", lambda m: ph(html.escape(m.group(1))), text, flags=re.S | re.I)
        text = re.sub(r"%%(.*?)%%", lambda m: ph(html.escape(m.group(1))), text, flags=re.S)
        text = re.sub(r"<html>(.*?)</html>", lambda m: ph(strip_scripts(m.group(1))), text, flags=re.S | re.I)
        text = re.sub(r"\(\((.*?)\)\)", lambda m: ph(self.footnote(m.group(1))), text, flags=re.S)
        # links (may contain media as label)
        def link_sub(m):
            body = m.group(1)
            if "|" in body:
                t, lab = body.split("|", 1)
            else:
                t, lab = body, None
            return ph(self.link(t, lab))
        text = re.sub(r"\[\[(.+?)\]\](?!\])", link_sub, text, flags=re.S)
        text = re.sub(r"\{\{(.+?)\}\}", lambda m: ph(self.media(m.group(1))), text, flags=re.S)
        text = re.sub(r"(?<![\w/\"'=])((?:https?|ftp)://[^\s<>\"'|\[\]{}]+[^\s<>\"'|\[\]{}.,;:!?)])",
                      lambda m: ph(self.link(m.group(1), None)), text)
        text = re.sub(r"<([\w.+\-]+@[\w\-]+\.[\w.\-]+)>", lambda m: ph(self.link(m.group(1), None)), text)
        text = html.escape(text, quote=False)
        # allowed inline tags
        text = re.sub(r"&lt;(/?)(del|sup|sub|br|u|b|i|strong|em)\s*/?&gt;", r"<\1\2>", text, flags=re.I)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text, flags=re.S)
        text = re.sub(r"(?<!:)//(.+?)(?<!:)//", r"<em>\1</em>", text, flags=re.S)
        text = re.sub(r"__(.+?)__", r"<u>\1</u>", text, flags=re.S)
        text = re.sub(r"''(.+?)''", r"<code>\1</code>", text, flags=re.S)
        text = re.sub(r"\\\\(?=\s|$)", "<br>", text)
        text = text.replace("--&gt;", "→").replace("&lt;--", "←")
        while "\x00" in text:
            text = re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], text)
        return text

    def footnote(self, s):
        self.footnotes.append(self.inline(s))
        n = len(self.footnotes)
        return f'<sup><a href="#fn{n}" id="fnt{n}" class="fn_top">{n})</a></sup>'

    # ---------- blocks ----------
    def render(self, src):
        src = src.replace("\r\n", "\n").replace("\r", "\n")
        src = re.sub(r"~~[A-Z]+~~", "", src)
        src = re.sub(r"<php>.*?</php>", "", src, flags=re.S | re.I)
        # comment plugin: /* ... */ (multi-line)
        src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
        src = re.sub(r"/\*.*\Z", "", src, flags=re.S)
        lines = src.split("\n")
        out = []
        i = 0
        para = []

        def flush():
            if para:
                t = "\n".join(para).strip()
                if t:
                    out.append(f"<p>{self.inline(t)}</p>")
                para.clear()

        while i < len(lines):
            line = lines[i]
            s = line.strip()
            # raw html block
            m = re.match(r"^\s*<html>(.*)$", line, re.I)
            if m and not re.search(r"</html>", m.group(1), re.I):
                flush()
                buf = [m.group(1)]
                i += 1
                while i < len(lines) and not re.search(r"</html>", lines[i], re.I):
                    buf.append(lines[i]); i += 1
                if i < len(lines):
                    buf.append(re.split(r"</html>", lines[i], flags=re.I)[0])
                    rest = re.split(r"</html>", lines[i], maxsplit=1, flags=re.I)[1]
                    i += 1
                    if rest.strip():
                        lines.insert(i, rest)
                out.append(strip_scripts("\n".join(buf)))
                continue
            m = re.match(r"^\s*<(code|file)\b[^>]*>(.*)$", line, re.I)
            if m:
                flush()
                tag = m.group(1).lower()
                buf = [m.group(2)]
                if re.search(rf"</{tag}>", buf[0], re.I):
                    out.append(f"<pre>{html.escape(re.split(rf'</{tag}>', buf[0], flags=re.I)[0])}</pre>")
                    i += 1; continue
                i += 1
                while i < len(lines) and not re.search(rf"</{tag}>", lines[i], re.I):
                    buf.append(lines[i]); i += 1
                if i < len(lines):
                    buf.append(re.split(rf"</{tag}>", lines[i], flags=re.I)[0]); i += 1
                out.append(f"<pre>{html.escape(chr(10).join(buf).strip(chr(10)))}</pre>")
                continue
            m = re.match(r"^\s*(={2,6})(.+?)={2,6}\s*$", line)
            if m:
                flush()
                lvl = max(1, 7 - len(m.group(1)))
                title = m.group(2).strip()
                hid = section_id(title, self.ids)
                self.headings.append((lvl, hid, title))
                out.append(f'<h{lvl} id="{hid}">{self.inline(title)}</h{lvl}>')
                i += 1; continue
            if re.match(r"^\s*-{4,}\s*$", line):
                flush(); out.append("<hr>"); i += 1; continue
            if re.match(r"^\s*[\^|]", line) and s:
                flush()
                rows = []
                while i < len(lines) and re.match(r"^\s*[\^|]", lines[i]):
                    rows.append(lines[i]); i += 1
                out.append(self.table(rows))
                continue
            if re.match(r"^( {2,}|\t+)[*\-]\s?", line):
                flush()
                items = []
                while i < len(lines):
                    mm = re.match(r"^((?: {2,}|\t+))([*\-])\s?(.*)$", lines[i])
                    if mm:
                        ind = len(mm.group(1).replace("\t", "  ")) // 2
                        items.append([ind, "ol" if mm.group(2) == "-" else "ul", mm.group(3)])
                        i += 1
                    elif items and lines[i].strip() and re.match(r"^ {2,}\S", lines[i]) and False:
                        i += 1
                    else:
                        break
                out.append(self.lists(items))
                continue
            if re.match(r"^\s*>", line):
                flush()
                buf = []
                while i < len(lines) and re.match(r"^\s*>", lines[i]):
                    buf.append(re.sub(r"^\s*>+\s?", "", lines[i])); i += 1
                out.append(f"<blockquote><p>{self.inline(chr(10).join(buf))}</p></blockquote>")
                continue
            if re.match(r"^( {2,}|\t)\S", line) and not para:
                buf = []
                while i < len(lines) and re.match(r"^( {2,}|\t)", lines[i]) and lines[i].strip() \
                        and not re.match(r"^( {2,}|\t+)[*\-]\s", lines[i]):
                    buf.append(re.sub(r"^( {2}|\t)", "", lines[i])); i += 1
                out.append(f"<pre>{html.escape(chr(10).join(buf))}</pre>")
                continue
            if not s:
                flush(); i += 1; continue
            para.append(line)
            i += 1
        flush()
        if self.footnotes:
            out.append('<div class="footnotes">' + "".join(
                f'<div class="fn"><sup><a href="#fnt{n}" id="fn{n}">{n})</a></sup> {t}</div>'
                for n, t in enumerate(self.footnotes, 1)) + "</div>")
        return "\n".join(out)

    def lists(self, items):
        out = []
        stack = []  # (type, level)
        for lvl, typ, text in items:
            lvl = max(lvl, 1)
            while stack and (stack[-1][1] > lvl or (stack[-1][1] == lvl and stack[-1][0] != typ)):
                t, _ = stack.pop(); out.append(f"</li></{t}>")
            if stack and stack[-1][1] == lvl:
                out.append("</li>")
            else:
                while not stack or stack[-1][1] < lvl:
                    stack.append((typ, (stack[-1][1] + 1) if stack else lvl))
                    out.append(f"<{typ}>")
                    if stack[-1][1] < lvl:
                        out.append("<li>")
            out.append(f"<li>{self.inline(text)}")
        while stack:
            t, _ = stack.pop(); out.append(f"</li></{t}>")
        return "".join(out)

    def table(self, rows):
        keep = []
        def ph(m):
            keep.append(m.group(0)); return f"\x01{len(keep)-1}\x01"
        grid = []  # list of rows; each row list of cells dict
        for raw in rows:
            line = re.sub(r"\[\[.*?\]\]|\{\{.*?\}\}|%%.*?%%|<nowiki>.*?</nowiki>|<html>.*?</html>", ph, raw.strip(), flags=re.I)
            parts = re.split(r"([\^|])", line)
            # parts: '', delim, text, delim, text, ..., delim, trailing
            cells = []
            j = 1
            while j + 1 < len(parts):
                delim, txt = parts[j], parts[j + 1]
                if j + 2 >= len(parts):  # trailing text after last delimiter
                    break
                txt = re.sub(r"\x01(\d+)\x01", lambda m: keep[int(m.group(1))], txt)
                if txt == "" and cells:
                    cells[-1]["colspan"] += 1
                else:
                    cells.append({"th": delim == "^", "text": txt, "colspan": 1, "rowspan": 1})
                j += 2
            grid.append(cells)
        # rowspan ':::'
        pos = []
        for r, cells in enumerate(grid):
            c = 0; prow = []
            for cell in cells:
                prow.append(c); c += cell["colspan"]
            pos.append(prow)
        for r, cells in enumerate(grid):
            for k, cell in enumerate(cells):
                if cell["text"].strip() == ":::":
                    cell["skip"] = True
                    col = pos[r][k]
                    for rr in range(r - 1, -1, -1):
                        found = [cc for kk, cc in enumerate(grid[rr]) if pos[rr][kk] == col]
                        if found and not found[0].get("skip"):
                            found[0]["rowspan"] += 1; break
        out = ['<div class="table"><table>']
        for cells in grid:
            out.append("<tr>")
            for cell in cells:
                if cell.get("skip"):
                    continue
                t = cell["text"]
                l, r = t.startswith("  "), t.endswith("  ")
                align = "center" if l and r else "right" if l else "left" if r else ""
                tag = "th" if cell["th"] else "td"
                a = ""
                if cell["colspan"] > 1: a += f' colspan="{cell["colspan"]}"'
                if cell["rowspan"] > 1: a += f' rowspan="{cell["rowspan"]}"'
                if align: a += f' class="{align}"'
                out.append(f"<{tag}{a}>{self.inline(t.strip())}</{tag}>")
            out.append("</tr>")
        out.append("</table></div>")
        return "\n".join(out)


def strip_scripts(s):
    s = re.sub(r"<script\b.*?</script>", "", s, flags=re.S | re.I)
    s = re.sub(r"<noscript\b.*?</noscript>", "", s, flags=re.S | re.I)
    s = re.sub(r"<div id=\"clustrmaps-widget\"></div>", "", s)
    return s
