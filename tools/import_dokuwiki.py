"""Import one DokuWiki instance (extracted from the server tgz) into wiki/<path>/.

Copies only what is publicly visible:
  - data/pages/*.txt except ACL-hidden pages (@ALL 0) and the wiki:, playground:, photo: namespaces
  - data/media/** except photos; large images are shrunk to at most 1600px
  - conf title -> wiki/<path>/site.json
Never copies conf/users.auth.php or anything else from conf/.

usage: python -I tools/import_dokuwiki.py <extracted dokuwiki dir> <public path, e.g. candar17> [page ids to keep, comma separated] [--ignore-acl]
  e.g. ... candar26 photo   keeps the photo page (a link to an external photo share) of the current year
  --ignore-acl: publish although the ACL hides the wiki (only when the owner decided so; used for mini)
"""
import json, re, shutil, sys, urllib.parse
from pathlib import Path

SKIP_NS = ("wiki", "playground", "photo")
MAX_PX, BIG = 1600, 400_000

def acl_hidden(conf):
    hidden = []
    f = conf / "acl.auth.php"
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.split("#", 1)[0].split()
            if len(line) == 3 and line[1] == "@ALL" and line[2] == "0":
                hidden.append(line[0])
    return hidden

def is_hidden(pid, hidden, keep=()):
    if pid in keep:
        return False
    for h in hidden:
        if h == pid or (h.endswith(":*") and pid.startswith(h[:-1])) or h == "*":
            return True
    return pid.split(":")[0] in SKIP_NS

def shrink(src, dst):
    try:
        from PIL import Image
        im = Image.open(src)
        if src.stat().st_size > BIG and max(im.size) > MAX_PX:
            im.thumbnail((MAX_PX, MAX_PX))
            kw = {"quality": 85, "optimize": True} if im.format == "JPEG" else {"optimize": True}
            if im.mode in ("P", "RGBA") and im.format == "JPEG":
                im = im.convert("RGB")
            im.save(dst, format=im.format, **kw)
            return True
    except Exception as e:
        print("  WARN image", src.name, e)
    shutil.copy2(src, dst)
    return False

def main(src, path, keep="", ignore_acl=False):
    keep = tuple(k for k in keep.split(",") if k)
    src = Path(src); out = Path(__file__).resolve().parent.parent / "wiki" / path
    if out.exists():
        shutil.rmtree(out)
    hidden = [] if ignore_acl else acl_hidden(src / "conf")
    title = path
    local = (src / "conf/local.php").read_text(encoding="utf-8", errors="replace")
    ms = re.search(r"\$conf\['start'\]\s*=\s*'([^']*)'", local)
    start = ms.group(1) if ms else "start"
    m = re.search(r"\$conf\['title'\]\s*=\s*'((?:[^'\\]|\\.)*)'", local)
    if m:
        title = m.group(1).replace("\\'", "'")
    nav_bg = None  # the menu colour changed every year: body background in the typo template
    css = src / "lib/tpl/typo/typo_design.css"
    if css.exists():
        body = re.search(r"body\s*\{(.*?)\}", css.read_text(encoding="utf-8", errors="replace"), re.S)
        cols = [c for line in (body.group(1).splitlines() if body else []) if not line.strip().startswith("//")
                for c in re.findall(r"background:\s*(#[0-9a-fA-F]{3,6})", line)]
        nav_bg = cols[-1] if cols else None
    pages = src / "data/pages"
    n = skipped = 0
    for f in sorted(pages.rglob("*.txt")):
        rel = f.relative_to(pages).with_suffix("")
        pid = ":".join(urllib.parse.unquote(p) for p in rel.parts)
        if is_hidden(pid, hidden, keep):
            skipped += 1; continue
        dst = out / "pages" / Path(*[urllib.parse.unquote(p) for p in rel.parts]).with_suffix(".txt")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst); n += 1
    media = src / "data/media"; nm = shrunk = 0
    for f in sorted(media.rglob("*")) if media.exists() else []:
        if not f.is_file(): continue
        rel = f.relative_to(media)
        if rel.parts[0] in SKIP_NS:  # photo/ namespace = event photos (not published)
            continue
        dst = out / "media" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif"):
            shrunk += shrink(f, dst)
        else:
            shutil.copy2(f, dst)
        nm += 1
    (out / "site.json").write_text(json.dumps({"title": title, "start": start, "nav_bg": nav_bg, "hidden_acl": hidden, "kept": list(keep)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{path}: title={title!r} pages={n} (skipped {skipped}) media={nm} (shrunk {shrunk})")

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--ignore-acl"]
    main(*args[:3], ignore_acl="--ignore-acl" in sys.argv[1:])
