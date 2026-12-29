#!/usr/bin/env python3
"""
Generate one static HTML file per language from template.html.

    python3 tools/build.py

Inputs
    template.html        markup with {{key}} placeholders
    i18n/strings.json    every UI string, four languages side by side

Outputs
    index.html           zh-Hant (the default page)
    index-en.html
    index-ja.html
    index-ko.html
    sitemap.xml          every language page, with the gallery images

Why a generator rather than four hand-kept files: four languages means
four copies of the same ~230 lines of markup, and every structural fix
would have to be repeated four times and would eventually drift. Here
the structure exists once.

Run this after editing template.html or i18n/strings.json. The
generated files are overwritten, so never edit index*.html directly.

Strings that are English-only (the footer line, "Scroll", "Collection")
carry the same value in all four languages on purpose; the generator
does not treat them specially.
"""

import hashlib
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ["zh", "en", "ja", "ko"]

# Assets whose URLs carry a hash of their own contents.
#
# Not an optimisation — a correctness fix. GitHub Pages serves
# everything with max-age=600, and gives a page and its assets
# independent lifetimes, so for ten minutes after a deploy a browser
# can hold new markup against a stylesheet it cached before it. That
# is not a cosmetic mismatch: rules the new markup depends on are
# simply absent, and the layout collapses. It has happened here.
#
# A content hash in the query string means changed asset, new URL, so
# the two can never be paired. An unchanged asset keeps its hash and
# stays cached.
SITE_ASSETS  = ["css/style.css", "js/photos.js", "js/main.js"]
ADMIN_ASSETS = ["css/admin.css", "js/admin.js"]

# The admin page is not generated from the template — it has one operator
# and no translations — but it needs the same treatment for a sharper
# reason. Stale CSS on the site is a broken layout; stale admin.js is older
# code writing to js/photos.js, which corrupts data rather than appearance.
ADMIN_PAGE = "adrain.html"

# Which file each language writes to. zh keeps the bare name so the
# default URL stays clean.
OUT = {"zh": "index.html", "en": "index-en.html",
       "ja": "index-ja.html", "ko": "index-ko.html"}

# Strings consumed by js/main.js rather than the template. Injected
# into each page as window.I18N so the script stays language-agnostic.
JS_KEYS = ["js.wallpaperOn", "js.wallpaperOff", "js.enlarge",
           "js.wallpaperAlt", "js.missing", "js.musicOn", "js.musicOff"]

# Placeholders this script builds itself rather than looking up.
SYNTHETIC = {"lang.switcher", "seo.head", "gallery.static"}

# Where the site is served. Search engines want absolute URLs in
# canonical / hreflang / og tags and in the sitemap.
SITE_URL = "https://rain-u0.github.io/"

# og:locale wants a region; <html lang> does not.
OG_LOCALE = {"zh": "zh_TW", "en": "en_US", "ja": "ja_JP", "ko": "ko_KR"}

# The image shown when a page is shared on social media.
OG_IMAGE = "images/me.jpg"

# Keys read by this script instead of being substituted directly.
INDIRECT = {"lang.label"}

PLACEHOLDER = re.compile(r"\{\{([A-Za-z0-9._]+)\}\}")


def load():
    template = (ROOT / "template.html").read_text(encoding="utf-8")
    strings = json.loads((ROOT / "i18n" / "strings.json").read_text(encoding="utf-8"))
    strings = {k: v for k, v in strings.items() if not k.startswith("_")}
    return template, strings


def check(template, strings):
    """Fail loudly before writing anything, so a typo cannot ship."""
    needed = set(PLACEHOLDER.findall(template)) - SYNTHETIC
    problems = []

    for key in sorted(needed - set(strings)):
        problems.append(f"template uses {{{{{key}}}}} but strings.json has no such key")

    for key in sorted(needed | set(JS_KEYS) | INDIRECT):
        entry = strings.get(key)
        if entry is None:
            continue
        for lang in LANGS:
            if lang not in entry or entry[lang] == "":
                problems.append(f"{key} is missing a {lang} value")

    unused = sorted(set(strings) - needed - set(JS_KEYS) - INDIRECT)
    for key in unused:
        problems.append(f"{key} is defined but never used (remove it or use it)")

    return problems


def switcher(current):
    """Language links. The current language is marked, not linked."""
    rows = []
    for lang in LANGS:
        label = LABELS[lang]
        if lang == current:
            rows.append(f'<span class="lang__on">{label}</span>')
        else:
            rows.append(f'<a href="{OUT[lang]}">{label}</a>')
    return '\n        '.join(rows)


def page_url(lang):
    """Public URL of a language page. zh is the bare site root."""
    return SITE_URL if lang == "zh" else SITE_URL + OUT[lang]


def seo_head(strings, lang):
    """canonical, hreflang alternates and Open Graph tags."""
    rows = [f'<link rel="canonical" href="{page_url(lang)}">']
    for other in LANGS:
        rows.append(f'<link rel="alternate" hreflang="{strings["html.lang"][other]}" '
                    f'href="{page_url(other)}">')
    rows.append(f'<link rel="alternate" hreflang="x-default" href="{page_url("zh")}">')
    # Values in strings.json are already HTML, so they go in as they are.
    rows += [
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="rain_u.0">',
        f'<meta property="og:title" content="{strings["site.title"][lang]}">',
        f'<meta property="og:description" content="{strings["meta.description"][lang]}">',
        f'<meta property="og:url" content="{page_url(lang)}">',
        f'<meta property="og:image" content="{SITE_URL + OG_IMAGE}">',
        f'<meta property="og:locale" content="{OG_LOCALE[lang]}">',
        '<meta name="twitter:card" content="summary">',
        # The name Google prints above the result. Without this it
        # falls back to the host and shows "GitHub".
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"WebSite",'
        f'"name":"rain_u.0","url":"{SITE_URL}"}}</script>',
    ]
    return '\n  '.join(rows)


# ── Gallery, pre-rendered ──────────────────────────────────────
#
# js/main.js builds the gallery at runtime, so without this the HTML
# a crawler fetches holds an empty <div id="gallery">, and image search
# has nothing to find. The tiles below mirror buildShot() in main.js;
# main.js still clears and rebuilds them on load, so behaviour is
# unchanged and they only need to be close enough to be harmless.
# They cost nothing on a phone: the gallery sits well below the first
# screen and every img is loading="lazy", so the browser has not asked
# for any of them by the time main.js replaces them.

JS_STR = r"'((?:[^'\\]|\\.)*)'"
ENTRY = re.compile(
    r"\{ file: " + JS_STR + r", cat: " + JS_STR +
    r", w: (\d+), h: (\d+), demo: (?:true|false),\s*"
    r"t: \{ zh: " + JS_STR + ", en: " + JS_STR +
    ", ja: " + JS_STR + ", ko: " + JS_STR + r" \} \}")


def load_photos():
    """Read js/photos.js. Its format is fixed by admin.js's serializer."""
    text = (ROOT / "js" / "photos.js").read_text(encoding="utf-8")
    unq = lambda s: re.sub(r"\\(.)", r"\1", s)
    photos = []
    for m in ENTRY.finditer(text):
        file, cat, w, h, zh, en, ja, ko = m.groups()
        photos.append({"file": unq(file), "cat": unq(cat), "w": int(w), "h": int(h),
                       "t": {"zh": unq(zh), "en": unq(en), "ja": unq(ja), "ko": unq(ko)}})
    expected = text.count("{ file: ")
    if len(photos) != expected:
        print(f"Build aborted:\n\n  - js/photos.js has {expected} entries "
              f"but only {len(photos)} could be read")
        sys.exit(1)
    return photos


def gallery_static(photos, strings, lang):
    e = lambda s: html.escape(s, quote=True)
    tiles = []
    for i, p in enumerate(photos):
        main, en = p["t"][lang], p["t"]["en"]
        show_en = lang != "en" and en and en != main
        alt = main + (" " + en if show_en else "")
        ratio = f'{p["w"] / p["h"]:.4f}'
        delay = f'{min(i % 8, 4) * 0.08:g}s'
        src = "images/" + p["file"]
        tiles.append(
            f'<button class="shot reveal reveal--zoom" type="button" data-cat="{e(p["cat"])}" '
            f'data-index="{i}" aria-label="{e(main + strings["js.enlarge"][lang])}" style="--d:{delay}">'
            f'<div class="shot__frame" style="--ar:{ratio}"><picture>'
            f'<source type="image/avif" srcset="{e(src)}.avif">'
            f'<img alt="{e(alt)}" loading="lazy" decoding="async" '
            f'width="{p["w"]}" height="{p["h"]}" src="{e(src)}.jpg"></picture></div>'
            f'<div class="shot__cap"><b>{e(main)}</b><small>{e(en) if show_en else ""}</small></div>'
            f'</button>')
    return '\n          '.join(tiles)


def sitemap(photos, strings):
    """One <url> per language page, each listing the gallery images."""
    x = lambda s: html.escape(s, quote=False)
    images = ''.join(
        f'\n    <image:image><image:loc>{x(SITE_URL + "images/" + p["file"] + ".jpg")}'
        f'</image:loc></image:image>' for p in photos)
    alternates = ''.join(
        f'\n    <xhtml:link rel="alternate" hreflang="{strings["html.lang"][l]}" '
        f'href="{page_url(l)}"/>' for l in LANGS)
    urls = ''.join(
        f'\n  <url>\n    <loc>{page_url(l)}</loc>{alternates}{images}\n  </url>'
        for l in LANGS)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!-- Generated by tools/build.py from js/photos.js. Do not edit. -->\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
            '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"\n'
            '        xmlns:xhtml="http://www.w3.org/1999/xhtml">'
            + urls + '\n</urlset>\n')


def build(template, strings, lang, photos):
    def sub(match):
        key = match.group(1)
        if key == "lang.switcher":
            return switcher(lang)
        if key == "seo.head":
            return seo_head(strings, lang)
        if key == "gallery.static":
            return gallery_static(photos, strings, lang)
        return strings[key][lang]

    page = PLACEHOLDER.sub(sub, template)

    i18n = {k: strings[k][lang] for k in JS_KEYS}
    block = ('  <script>window.I18N = '
             + json.dumps(i18n, ensure_ascii=False)
             + ';</script>\n')
    page = page.replace('  <script src="js/photos.js"></script>',
                        block + '  <script src="js/photos.js"></script>')

    # Last, so the two replacements above still match plain filenames
    return fingerprint(page, SITE_ASSETS)


def fingerprint(page, assets):
    """Stamp each asset URL with a hash of that asset's contents."""
    for rel in assets:
        digest = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()[:10]
        page = page.replace('"' + rel + '"', '"' + rel + '?v=' + digest + '"')
    return page


template, strings = load()
LABELS = {lang: strings["lang.label"][lang] for lang in LANGS}

problems = check(template, strings)
if problems:
    print("Build aborted:\n")
    for p in problems:
        print("  -", p)
    sys.exit(1)

photos = load_photos()

for lang in LANGS:
    path = ROOT / OUT[lang]
    path.write_text(build(template, strings, lang, photos), encoding="utf-8")
    print(f"  {OUT[lang]:18} {lang}")

(ROOT / "sitemap.xml").write_text(sitemap(photos, strings), encoding="utf-8")
print(f"  {'sitemap.xml':18} {len(LANGS)} pages, {len(photos)} images each")

# Rewritten in place: it is a source file, not a generated one, so this
# only ever swaps one query string for another.
admin = ROOT / ADMIN_PAGE
if admin.exists():
    before = admin.read_text(encoding="utf-8")
    after = fingerprint(re.sub(r'\?v=[0-9a-f]{10}"', '"', before), ADMIN_ASSETS)
    if after != before:
        admin.write_text(after, encoding="utf-8")
    print(f"  {ADMIN_PAGE:18} assets stamped")

print(f"\n{len(LANGS)} pages written.")
