"""Build the static CANDAR site into docs/.

wiki/<path>/pages/**.txt   DokuWiki pages of one conference year (path = URL prefix, e.g. candar17)
wiki/<path>/media/**       attachments
wiki/<path>/site.json      {"title": "CANDAR'17"}
site.json                  global settings
"""
import html, json, re, shutil, sys, urllib.parse
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dokuwiki import Renderer, clean_id

ROOT = Path(__file__).resolve().parent.parent
WIKI, DOCS = ROOT / "wiki", ROOT / "docs"
CFG = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
BASE = CFG["base_url"].rstrip("/")


def esc(s):
    return html.escape(s, quote=True)


class Year:
    def __init__(self, d, path=None, current=False):
        self.path = d.name if path is None else path   # "" = served at the site root (the current conference)
        self.current = current
        self.dir = d
        meta = json.loads((d / "site.json").read_text(encoding="utf-8"))
        self.title = meta["title"]
        self.nav_bg = meta.get("nav_bg")
        self.full_name = meta.get("full_name") or CFG["full_name"]
        self.start = meta.get("start", "start")
        self.aliases = meta.get("canonical", {})  # page id -> page id whose URL is canonical  # DokuWiki $conf['start']: the page served at the prefix
        self.pages = {}
        for f in sorted((d / "pages").rglob("*.txt")):
            pid = ":".join(f.relative_to(d / "pages").with_suffix("").parts)
            self.pages[clean_id(pid)] = f
        self.media = {}
        if (d / "media").exists():
            for f in (d / "media").rglob("*"):
                if f.is_file():
                    mid = ":".join(f.relative_to(d / "media").parts)
                    self.media[clean_id(mid)] = f
        self.nav_id = "navigation" if "navigation" in self.pages else ("sidebar" if "sidebar" in self.pages else None)

    @property
    def prefix(self):
        return f"/{self.path}/" if self.path else "/"

    def page_url(self, pid):
        if pid not in self.pages:
            return None
        if pid == self.start:
            return self.prefix
        return self.prefix + "/".join(urllib.parse.quote(p) for p in pid.split(":")) + "/"

    def media_url(self, mid):
        if mid not in self.media:
            return None
        rel = self.media[mid].relative_to(self.dir / "media")
        return self.prefix + "_media/" + "/".join(urllib.parse.quote(p) for p in rel.parts)


class Ctx:
    def __init__(self, year, pid):
        self.y = year
        self.ns = ":".join(pid.split(":")[:-1])

    def page_url(self, pid):
        return self.y.page_url(pid)

    def media_url(self, mid):
        return self.y.media_url(mid)

    def page_title(self, pid):
        return None

    def fix_url(self, url):
        m = re.match(r"^https?://(?:www\.)?is-candar\.org(/.*)?$", url, re.I)
        if m:
            path = m.group(1) or "/"
            first = path.strip("/").split("/")[0]
            # old absolute links to the then-current conference at the site root (e.g. /schedule/)
            if first and first not in YEAR_PATHS and first != "conference_archive":
                pid = clean_id(path.strip("/").replace("/", ":"))
                if self.y.page_url(pid):
                    return self.y.page_url(pid)
            return path
        return url


YEAR_PATHS = set()

CSS_LINK = '<link rel="stylesheet" href="/assets/style.css">'


def theme_style(nav_bg):
    """Per-conference menu colour (the old sites changed it every year); dimmed in dark mode."""
    if not nav_bg:
        return ""
    dark = f"color-mix(in srgb, {nav_bg} 14%, #1d2024)"
    return (f"<style>:root{{--side-bg:{nav_bg};--side-fg:#202020}}"
            f"@media (prefers-color-scheme: dark){{:root:not([data-theme=\"light\"]){{--side-bg:{dark};--side-fg:inherit}}}}"
            f":root[data-theme=\"dark\"]{{--side-bg:{dark};--side-fg:inherit}}</style>")


def layout(title, body, nav="", banner="", home="/", site_title="CANDAR", canonical="", nav_bg=None, full_name=None):
    canon = f'<link rel="canonical" href="{BASE}{canonical}">' if canonical else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
{canon}
{CSS_LINK}
{theme_style(nav_bg)}
</head>
<body>
<header class="site"><a href="{home}" class="brand">{esc(site_title)}</a>
<span class="sub">{esc(full_name or CFG["full_name"])}</span>
<button class="navtoggle" onclick="document.body.classList.toggle('navopen')" aria-label="Menu">&#9776;</button></header>
{banner}
<div class="wrap">
<nav class="side">{nav}</nav>
<main>{body}</main>
</div>
<footer>&copy; CANDAR &middot; <a href="/conference_archive/">Conference Archive</a></footer>
</body>
</html>
"""


def drop_photo_links(h, y):
    """Photo pages are not published: unlink them, unless this year kept its photo page."""
    kept = y.page_url("photo")
    def sub(m):
        return m.group(0) if m.group(1) == kept else m.group(2)
    return re.sub(r'<a href="((?:/[^"]*)?/photo[^"]*)"[^>]*>(.*?)</a>', sub, h)


def clean_nav(y, h):
    kept = y.page_url("photo")
    h = re.sub(r'<li><a href="((?:/[^"]*)?/photo[^"]*)"[^>]*>[^<]*</a>\s*</li>',
               lambda m: m.group(0) if m.group(1) == kept else "", h)
    # drop menu entries that point to pages that no longer exist (photos, hidden pages)
    h = re.sub(r'<li><span class="wikilink-missing">.*?</li>', "", h, flags=re.S)
    return h


def page_heading(src, pid):
    m = re.search(r"^\s*={2,6}(.+?)={2,6}\s*$", src, re.M)
    return m.group(1).strip() if m else pid.split(":")[-1]


def build_year(y, sitemap):
    out = DOCS / y.path
    if (y.dir / "media").exists():
        shutil.copytree(y.dir / "media", out / "_media", dirs_exist_ok=True)
    nav = ""
    if y.nav_id:
        nav = clean_nav(y, Renderer(Ctx(y, y.nav_id)).render(y.pages[y.nav_id].read_text(encoding="utf-8", errors="replace")))
    banner = "" if y.current else (f'<div class="banner">This is the archived website of {esc(y.title)}. '
                                    f'For the latest CANDAR, visit <a href="/">the CANDAR home page</a>.</div>')
    for pid, f in y.pages.items():
        if pid in ("navigation", "sidebar") or pid.startswith("navigation_"):
            continue
        src = f.read_text(encoding="utf-8", errors="replace")
        body = drop_photo_links(Renderer(Ctx(y, pid)).render(src), y)
        url = y.page_url(pid)
        title = f"{page_heading(src, pid)} [{y.title}]"
        dst = DOCS / urllib.parse.unquote(url.strip("/")) / "index.html"
        dst.parent.mkdir(parents=True, exist_ok=True)
        # one canonical URL per content, so search engines do not report duplicates:
        #  - the current conference is built twice (site root and /candarNN/): the root copy is canonical
        #  - "canonical" in wiki/<path>/site.json maps near-identical pages (e.g. mini start19 -> start)
        canon = y.page_url(y.aliases.get(pid, pid)) or url
        if y.current and y.path:
            canon = "/" + canon[len(y.prefix):]
        dst.write_text(layout(title, body, nav, banner, home=y.prefix, site_title=y.title, canonical=canon, nav_bg=y.nav_bg, full_name=y.full_name), encoding="utf-8")
        if canon == url:
            sitemap.append(url)


NOT_FOUND_JS = r"""
<script>
(function(){
  var p = decodeURIComponent(location.pathname), q = new URLSearchParams(location.search);
  var n = p, m;
  if ((m = n.match(/^(.*\/)lib\/exe\/(fetch|detail)\.php$/i))) {
    n = m[1] + (q.get('media') ? '_media/' + q.get('media') : '');
  } else if ((m = n.match(/^(.*\/)(doku|index)\.php$/i))) {
    n = m[1] + (q.get('id') || '');
  }
  n = n.replace(/\/_detail\//, '/_media/').replace(/:/g, '/').replace(/'/g, '_').replace(/ /g, '_');
  if (!/\/_media\//.test(n)) { n = n.toLowerCase(); if (!/\/$/.test(n)) n += '/'; }
  n = n.replace(/\/start\/$/, '/').replace(/\/{2,}/g, '/');
  if (n !== p) location.replace(encodeURI(n) + location.hash);
})();
</script>"""


def unlink_dead_links():
    """Site-internal links whose target is not part of the site (e.g. the vanished /mini/ miniCANDAR wiki):
    menu entries are dropped, links in text keep only their text."""
    def exists(href):
        path = urllib.parse.unquote(href.split("#")[0].split("?")[0]).lstrip("/")
        p = DOCS / path
        return p.is_file() or (p / "index.html").is_file()
    dead = set()
    for f in DOCS.rglob("*.html"):
        t = f.read_text(encoding="utf-8")
        n = re.sub(r'<li><a href="(/[^"]*)"[^>]*>[^<]*</a>\s*</li>',
                   lambda m: m.group(0) if exists(m.group(1)) else (dead.add(m.group(1)) or ""), t)
        n = re.sub(r'<a href="(/[^"]*)"[^>]*>(.*?)</a>',
                   lambda m: m.group(0) if exists(m.group(1)) else (dead.add(m.group(1)) or m.group(2)), n, flags=re.S)
        if n != t:
            f.write_text(n, encoding="utf-8")
    if dead:
        print("unlinked (target not on the site):", " ".join(sorted(dead)))


def main():
    if DOCS.exists():
        for c in DOCS.iterdir():
            if c.name not in ("CNAME",):
                shutil.rmtree(c) if c.is_dir() else c.unlink()
    DOCS.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "assets", DOCS / "assets", dirs_exist_ok=True)
    if (ROOT / "static").is_dir():
        shutil.copytree(ROOT / "static", DOCS, dirs_exist_ok=True)
    (DOCS / ".nojekyll").write_text("")
    cur = CFG.get("current")  # the conference shown at the site root (as on the old server)
    years = [Year(d, current=(d.name == cur)) for d in sorted(WIKI.iterdir()) if (d / "site.json").exists()]
    YEAR_PATHS.update(y.path for y in years)
    sitemap = []
    if cur:
        build_year(Year(WIKI / cur, path="", current=True), sitemap)
    for y in years:
        build_year(y, sitemap)
    # generated archive list, only where the root conference does not provide these pages itself
    order = CFG["archive_order"]
    known = {y.path: y for y in years}
    items = "".join(f'<li><a href="/{p}/">{esc(known[p].title)}</a></li>' for p in order if p in known)
    arch = f"<h1>Conference Archive</h1><ul class=\"years\">{items}</ul>"
    for dst, canon in ((DOCS / "conference_archive" / "index.html", "/conference_archive/"), (DOCS / "index.html", "/")):
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(layout("CANDAR Conference Archive", arch, canonical=canon), encoding="utf-8")
            sitemap.insert(0, canon)
    unlink_dead_links()
    (DOCS / "404.html").write_text(layout("Page not found", "<h1>Page not found</h1><p>The page may have moved. "
                                   'See the <a href="/conference_archive/">conference archive</a>.</p>' + NOT_FOUND_JS), encoding="utf-8")
    today = date.today().isoformat()
    (DOCS / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "".join(f"<url><loc>{BASE}{esc(u)}</loc><lastmod>{today}</lastmod></url>\n" for u in sitemap)
                                      + "</urlset>\n", encoding="utf-8")
    (DOCS / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    print(f"built {len(sitemap)} pages for {len(years)} conferences")


if __name__ == "__main__":
    main()
