"""index.html: a page folder that opens in a browser by itself (page_files.py).

On a Mac with `pages_in_files` on, each page folder also holds `index.html`, one file that Safari or Chrome opens from
the disk and that looks like the page in the app. It has the kit of the apps (kit/: page.css,
tokens.js, page.js, and marked, d3, Plot and Mermaid only when the page needs them), the page and its photos, and it
loads nothing from the network.

A browser has no web view delegate, so the page runs in a frame with `sandbox="allow-scripts"`: a script of the page
cannot navigate the tab, open a window, submit a form or read the file system. The content security policy of the outer
file and of the page allows only inline scripts and styles and `data:` images, and `frame-src 'none'` keeps the frame
from loading another address. The frame sends its height, so the page scrolls as one document, and a link that the
person taps, which the outer file shows as a link to open, or asks the app to open in the frame of an app. In the frame
of an app, a `coconut://` link asks the app for one action (skills/coconut/references/pages.md), and the outer file
says where the person scrolled and when a new file has its height, so the app keeps the place at a reload, and
whether the large title has scrolled out of sight, so the app shows the title in its bar.

index.html is derived output. Coconuts never reads it as content, and it is not a version. page_files writes it at each
save and adoption, and at a read when it is missing or older than the kit. It goes with the page.
"""
from __future__ import annotations

import base64
from datetime import datetime
from functools import cache
import hashlib
import html
import json
from pathlib import Path
import re
from urllib.parse import quote

NAME = 'index.html'
KIT = Path(__file__).resolve().parents[2] / 'kit'
PHOTO = re.compile(r'coconut-file://([0-9A-Fa-f-]{36})')
# A photo of the page is in the file up to this size. A larger one, or one that is not on this Mac, is a placeholder.
PHOTO_BYTES = 8 * 1024 * 1024
# All the photos of one file, each time they show, as base64 text. The ones after it are placeholders.
PAGE_PHOTO_BYTES = 24 * 1024 * 1024
TYPES = {b'\x89PNG': 'image/png', b'\xff\xd8\xff': 'image/jpeg', b'GIF8': 'image/gif', b'RIFF': 'image/webp'}
MISSING = 'data:image/svg+xml,' + quote(re.sub(r'\s+', ' ', '''<svg xmlns="http://www.w3.org/2000/svg" width="320" height="64">
<rect width="100%" height="100%" rx="12" fill="#888" fill-opacity="0.15"/><text x="50%" y="50%" fill="#888"
font-family="-apple-system, system-ui, sans-serif" font-size="13" text-anchor="middle" dominant-baseline="middle">
This photo is not on this Mac.</text></svg>'''))

POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
          "frame-src 'none'; form-action 'none'; base-uri 'none'")
# The content security policy does not cover WebRTC, so the page loses its constructors before any other script runs.
# A frame that the page adds has an origin of its own (sandbox), so the page cannot take them from there.
GUARD = '''for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection", "RTCDataChannel", "RTCIceTransport",
  "RTCDtlsTransport", "RTCSctpTransport", "RTCRtpSender", "RTCRtpReceiver", "RTCRtpTransceiver"]) delete window[name];'''
# The height, the links and the anchors of the page go to the outer file. A script of the page can send other values:
# they only change the height of its own frame, the place in the page or the link that the outer file shows. The frame
# cannot navigate, so an anchor scrolls the outer file to an element with its ID or name, or to a heading with its
# GitHub name ("## To do" is #to-do). An unknown anchor does nothing.
FRAME = r'''(function () {
  const send = (message) => parent.postMessage(message, "*");
  const height = () => send({ coconutHeight: Math.ceil(document.documentElement.getBoundingClientRect().height) });
  new ResizeObserver(height).observe(document.documentElement);
  addEventListener("load", () => { height(); setTimeout(height, 100); });
  const slug = (text) => text.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");
  const target = (name) => document.getElementById(name) || document.getElementsByName(name)[0]
    || [...document.querySelectorAll("h1, h2, h3, h4, h5, h6")].find((heading) => slug(heading.textContent) === name);
  addEventListener("click", (event) => {
    const link = event.target.closest && event.target.closest("a[href]");
    if (!link) return;
    event.preventDefault();
    const href = link.getAttribute("href");
    if (href.startsWith("#")) {
      let name = href.slice(1);
      try { name = decodeURIComponent(name); } catch (error) { /* The name as written. */ }
      const found = name && target(name);
      if (found) send({ coconutScroll: found.getBoundingClientRect().top + scrollY });
    } else if (/^https?:/i.test(link.href)) send({ coconutLink: link.href });
    else if (/^coconut:\/\//i.test(href) && !link.classList.contains("sent")) {
      // A link of the app. With data-input, the words of that field end the link. With several field IDs, the words
      // are the text of the link, then one line "name: value" for each field with a value. A check box or a radio
      // button counts only when it is checked, and a missing field is left out. After the send, only a field that the
      // person types into is emptied. Words longer than the app takes (4000 characters, appLink in exact/app.ts) or a
      // link longer than OUTER takes do not go, and the fields keep what the person wrote. An ask or an answer is sent
      // once: the link shows that it went until the page reloads.
      let url = href;
      const ids = (link.dataset.input || "").split(/\s+/).filter(Boolean);
      const fields = ids.map((id) => document.getElementById(id)).filter(Boolean);
      if (fields.length) {
        const box = (field) => /^(checkbox|radio)$/.test(field.type);
        const value = (field) => (box(field) && !field.checked ? "" : field.value.trim());
        const given = fields.filter(value);
        if (!given.length) return fields[0].focus();
        url += encodeURIComponent(ids.length === 1 ? value(given[0]) : [link.textContent.trim(),
          ...given.map((field) => (field.name || field.id) + ": " + value(field))].join("\n"));
        const words = new URLSearchParams(url.split("?")[1] || "").get("text") || "";
        if (words.trim().length > 4000 || url.length > 4096) return fields[0].focus();
        for (const field of fields) if (/^(text|search|email|url|tel|number|textarea)$/.test(field.type)) field.value = "";
      } else if (/^coconut:\/\/(ask|todo)\b/i.test(href)) link.classList.add("sent");
      send({ coconutAsk: url });
    }
  }, true);
  // Return in a field sends it with the link that names it.
  addEventListener("keydown", (event) => {
    const link = event.key === "Enter" && event.target.id
      && [...document.querySelectorAll("a[data-input]")]
        .find((a) => a.dataset.input.split(/\s+/).includes(event.target.id));
    if (link) { event.preventDefault(); link.click(); }
  });
})();'''
# A page that still navigates its frame gets the blocked page of the browser, which sends no height. The outer file then
# loads the page again, at most three times.
OUTER = r'''(function () {
  const frame = document.querySelector("iframe"), bar = document.querySelector("nav"), open = bar.querySelector("a");
  const source = frame.getAttribute("srcdoc");
  let heard = false, restores = 0, last = 0, step = 0, at = 0, repeats = 0, fixed = false, ready = false, still = 0;
  let foot = 0;
  const app = document.documentElement.hasAttribute("data-app");
  const tell = (message) => parent.postMessage(JSON.stringify(message), "*");
  // The field of the app floats over the foot of the frame: {"type":"foot","y":…} is its height, so the end of the
  // page scrolls clear of it. A page that keeps the height of the window ends over the field.
  const fit = () => {
    document.body.style.paddingBottom = foot + "px";
    frame.style.minHeight = "calc(100vh - " + foot + "px)";
    if (fixed) frame.style.height = "calc(100vh - " + foot + "px)";
  };
  // The app keeps the place of the person, and sends it back to a new file of the same page: {"type":"scroll","y":…}.
  if (app) addEventListener("scroll", () => {
    clearTimeout(still);
    still = setTimeout(() => tell({ type: "scroll", y: Math.round(scrollY) }), 250);
  });
  frame.addEventListener("load", () => {
    heard = false;
    setTimeout(() => { if (!heard && restores < 3) { restores += 1; frame.srcdoc = source; } }, 1500);
  });
  addEventListener("message", (event) => {
    if (app && typeof event.data === "string" && event.source !== frame.contentWindow) {
      try {
        const asked = JSON.parse(event.data);
        if (asked.type === "scroll" && typeof asked.y === "number") scrollTo(0, asked.y);
        if (asked.type === "foot" && typeof asked.y === "number") { foot = Math.max(0, Math.min(asked.y, 600)); fit(); }
      } catch (error) { /* Not a message of the app. */ }
      return;
    }
    if (event.source !== frame.contentWindow || !event.data) return;
    heard = true;
    const { coconutHeight: height, coconutLink: link, coconutScroll: place, coconutAsk: ask, coconutTitle: title } = event.data;
    if (typeof height === "number" && height > 0 && !fixed) {
      // A page with a box of 100vh grows with its frame: each height is the last one plus the same step, at once.
      // After three such steps the frame keeps the height of the window and scrolls by itself.
      const grow = height - last, now = Date.now();
      repeats = grow > 0 && Math.abs(grow - step) <= 1 && now - at < 300 ? repeats + 1 : 0;
      [last, step, at] = [height, grow, now];
      fixed = repeats >= 3;
      frame.style.height = Math.min(height, 1e6) + "px";
      fit();
      // `foot`: this file takes the height of the field (above). An older one does not, so the app ends it over the field.
      if (app && !ready) { ready = true; tell({ type: "ready", foot: true }); }
    }
    // A link of the app (FRAME) goes to the app. A browser has no app, so it does nothing.
    if (app && typeof ask === "string" && ask.length <= 4096 && /^coconut:\/\//i.test(ask)) tell({ type: "ask", url: ask });
    // Whether the large title of the page (page.js) is out of sight, so the bar of the app shows the title.
    if (app && typeof title === "boolean") tell({ type: "title", hidden: title });
    if (typeof place === "number" && isFinite(place)) {
      scrollTo({ top: frame.getBoundingClientRect().top + scrollY + place, behavior: "smooth" });
    }
    if (typeof link === "string" && /^https?:\/\//i.test(link)) {
      // In the web view of an app (`app` of page_index.page) the page opens nothing: it asks the app, which asks the
      // person (docs/exact.md, Pages). A browser shows the link in the bar.
      if (app) {
        tell({ type: "link", url: link });
        return;
      }
      open.href = link;
      open.textContent = "Open " + link;
      bar.hidden = false;
    }
  });
  bar.querySelector("button").onclick = () => { bar.hidden = true; };
})();'''
STYLE = '''html, body { margin: 0; color-scheme: light dark; }
html { background: #f2f2f7; }
@media (prefers-color-scheme: dark) { html { background: #0f0f11; } }
iframe { display: block; width: 100%; min-height: 100vh; border: 0; }
nav { position: fixed; left: 16px; right: 16px; bottom: 16px; display: flex; gap: 12px; align-items: center;
      max-width: 680px; margin: 0 auto; padding: 12px 16px; border-radius: 12px; background: Canvas;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.2); font: 15px/1.4 -apple-system, system-ui, sans-serif; }
nav[hidden] { display: none; }
nav a { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: inherit;
      text-decoration: underline; text-underline-offset: 3px; }
nav button { border: 0; background: none; color: GrayText; font: inherit; cursor: pointer; }'''


@cache
def _kit(name: str) -> str:
    """One file of the kit. A `</script` in a library cannot end its script element early."""
    text = (KIT / name).read_text(encoding='utf-8')
    return text.replace('</script', '<\\/script') if name.endswith('.js') else text


@cache
def kit_time() -> int:
    """The latest change time of the kit, in nanoseconds: an index.html older than it is written again. An update of
    Coconuts starts a new service, which reads it again."""
    return max(path.stat().st_mtime_ns for path in KIT.iterdir() if path.suffix in ('.js', '.css'))


@cache
def kit_hash() -> str:
    """A short hash of the kit and of this file (the frame and the policy): the list of pages sends it, so the phone
    reads a page again when the page file of its Mac changes. Empty on a Mac without the kit."""
    try:
        files = sorted(path for path in KIT.iterdir() if path.suffix in ('.js', '.css'))
        return hashlib.sha1(b''.join(path.read_bytes() for path in [*files, Path(__file__)])).hexdigest()[:8]
    except OSError:
        return ''


def _photos(content: str, photo) -> str:
    """The content with each photo of the Mac as a `data:` address, or the placeholder. Each photo is read once, and
    all photos of the file together, each time they show, stay under PAGE_PHOTO_BYTES."""
    found, left = {}, PAGE_PHOTO_BYTES

    def address(match: re.Match) -> str:
        nonlocal left
        identity = match.group(1)
        if identity not in found:
            try:
                data = photo(identity) if photo else None
            except Exception:  # noqa: BLE001 - a photo that the service cannot give is a placeholder, not a failed save.
                data = None
            kind = next((kind for magic, kind in TYPES.items() if data and data.startswith(magic)), None)
            found[identity] = (f'data:{kind};base64,{base64.b64encode(data).decode()}'
                               if kind and len(data) <= PHOTO_BYTES else MISSING)
        if len(found[identity]) > left:
            return MISSING
        left -= len(found[identity])
        return found[identity]
    return PHOTO.sub(address, content)


def _body(markdown: str) -> str:
    """A Markdown page without its first `# ` heading, as the apps show it (BotDocument.body): the header has the title."""
    lines = markdown.split('\n')
    first = next((number for number, line in enumerate(lines) if line.strip()), None)
    if first is None or not lines[first].startswith('# '):
        return markdown
    rest = lines[first + 1:]
    while rest and not rest[0].strip():
        rest.pop(0)
    return '\n'.join(rest)


def page(fields: dict, content: str, photo=None, app: bool = False) -> str:
    """The text of index.html for a page: its fields (title, format, updated_at) and its content. `photo(id)` gives the
    bytes of a `coconut-file://` photo or None. `app` is the file for the web view of an app, where a tapped link asks
    the app with a message `{"type": "link", "url": …}` in place of the link bar."""
    markdown = fields['format'] == 'markdown'
    content = _photos(content, photo)
    lower = content.lower()
    charts = re.search(r'(```|~~~)\s*chart', lower) if markdown else re.search(r'\bplot\b|data-spec', lower)
    # Plot needs d3. An HTML page that uses only d3 does without Plot (200 KB).
    d3 = charts or (not markdown and re.search(r'\bd3\b', lower))
    start = ((['d3.min.js'] if d3 else []) + (['plot.umd.min.js'] if charts else [])
             + (['marked.min.js'] if markdown else []) + ['tokens.js'])
    end = (['mermaid.min.js'] if 'mermaid' in lower else []) + ['page.js']
    script = lambda text: f'<script>{text}</script>'  # noqa: E731
    if markdown:
        # The Markdown travels as JSON text in a data block, as in the app. With no "<" in it, no "</script" or
        # "<!--" can end the block early or hide its end.
        content = ('<script type="application/json" id="coconut-markdown">'
                   + json.dumps(_body(content)).replace('<', '\\u003c') + '</script>')
    try:
        # The date in the time zone of this Mac, as the app shows it.
        updated = datetime.fromisoformat(fields['updated_at'].replace('Z', '+00:00')).astimezone().strftime(
            'Updated %-d %b %Y')
    except (KeyError, TypeError, ValueError):
        updated = ''
    title = html.escape(fields['title'], quote=False)
    inner = (f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
             f'content="{POLICY}"><style>{_kit("page.css")}</style>{script(GUARD)}'
             f'{"".join(script(_kit(name)) for name in start)}'
             f'</head><body><header><h1>{title}</h1><p class="meta">{updated}</p></header><main>{content}</main>'
             f'{"".join(script(_kit(name)) for name in end)}{script(FRAME)}</body></html>')
    # The libraries have far fewer ' than ", so the attribute takes ' and the file is about 10% smaller.
    framed = inner.replace('&', '&amp;').replace("'", '&#39;')
    return (f'<!doctype html>\n<html{" data-app" if app else ""}><head><meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">\n'
            f'<meta name="referrer" content="no-referrer">\n<title>{title}</title>\n<style>{STYLE}</style>\n'
            f'</head><body>\n<!-- Coconuts writes this file from page.json and the content file. Do not edit it.\n'
            f'The libraries in this file and their licenses:\n{_kit("Library-LICENSE.txt").replace("--", "- -")}-->\n'
            f'<iframe sandbox="allow-scripts" title="{html.escape(fields["title"])}" '
            f"srcdoc='{framed}'></iframe>\n"
            f'<nav hidden><a target="_blank" rel="noopener noreferrer"></a><button>Close</button></nav>\n'
            f'<script>{OUTER}</script>\n</body></html>\n')
