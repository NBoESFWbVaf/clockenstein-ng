"""GTK3 card creation and editing dialog with dual Rendered WebView and Nextcloud Markdown Code editor."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk

WebKit2: Any = None
_WEBKIT2_CHECKED: bool = False


def _get_webkit2() -> Any:
    """Lazy-load WebKit2 4.1 on first card editor open instead of at app startup."""
    global WebKit2, _WEBKIT2_CHECKED
    if not _WEBKIT2_CHECKED:
        _WEBKIT2_CHECKED = True
        try:
            # Require WebKit2 4.1 exclusively because it links libsoup-3.0, matching our Soup 3.0 client.
            # Loading WebKit2 4.0 (libsoup-2.4) in the same process as Soup 3.0 triggers a fatal ABI abort.
            gi.require_version("WebKit2", "4.1")
            from gi.repository import WebKit2 as _WebKit2Module  # type: ignore[no-redef]

            WebKit2 = _WebKit2Module
        except (ImportError, ValueError):
            WebKit2 = None
    return WebKit2

from clockenstein_ng.deck_kanban.core.i18n import Translator
from clockenstein_ng.deck_kanban.plugins.manager import PluginManager

_WEEKDAYS_DE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
_WEEKDAYS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS_DE = (
    "Jan", "Feb", "Mär", "Apr", "Mai", "Jun",
    "Jul", "Aug", "Sep", "Okt", "Nov", "Dez",
)
_MONTHS_EN = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)
_TIME_PRESETS = ((8, 0), (9, 0), (12, 0), (14, 0), (17, 0), (18, 0))
_DECK_TAG_PALETTE = (
    "31CC7C",
    "317CCC",
    "FF7A66",
    "F1DB50",
    "8E44AD",
    "F09B4B",
)


def _build_nextcloud_webview_html(
    initial_markdown: str,
    colors: dict[str, str],
    labels: dict[str, str],
) -> str:
    """Build a hardened, CSP-locked HTML document for editing strict Nextcloud Deck Markdown.

    Security invariants:
    - Content-Security-Policy blocks all network requests, remote assets, and plugins.
    - DOM rendering uses exclusively document.createElement / createTextNode (never innerHTML).
    - Links strictly allow only http://, https://, and mailto: schemes.
    - Serializer emits exclusively Nextcloud Deck Markdown (CommonMark + GFM strikethrough & checklists),
      stripping all raw HTML tags and inline styles to prevent conflicts in the Nextcloud web app.
    """
    initial_md_json = json.dumps(initial_markdown).replace("</", "<\\/")
    labels_json = json.dumps(labels).replace("</", "<\\/")
    return rf"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';">
<style>
  :root {{
    --bg: {colors["base"]};
    --fg: {colors["fg"]};
    --toolbar-bg: {colors["toolbar"]};
    --border: {colors["border"]};
    --accent: {colors["accent"]};
    --code-bg: {colors["code_bg"]};
    --muted: {colors["muted"]};
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    height: 100%;
    background: var(--bg);
    color: var(--fg);
    font-family: system-ui, -apple-system, "Ubuntu", "Noto Sans", sans-serif;
    font-size: 13px;
    line-height: 1.5;
  }}
  .wrap {{
    display: flex;
    flex-direction: column;
    height: 100%;
  }}
  .toolbar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 2px;
    padding: 4px 6px;
    background: var(--toolbar-bg);
    border-bottom: 1px solid var(--border);
    user-select: none;
  }}
  .toolbar button {{
    border: 1px solid transparent;
    background: transparent;
    color: var(--fg);
    font-size: 11.5px;
    font-weight: 600;
    padding: 3px 6px;
    border-radius: 3px;
    cursor: pointer;
    line-height: 1.2;
  }}
  .toolbar button:hover {{
    background: var(--code-bg);
    border-color: var(--border);
  }}
  .toolbar .sep {{
    width: 1px;
    height: 16px;
    background: var(--border);
    margin: 0 3px;
  }}
  .link-bar {{
    display: none;
    align-items: center;
    gap: 6px;
    padding: 6px 8px;
    background: var(--toolbar-bg);
    border-bottom: 1px solid var(--border);
  }}
  .link-bar.open {{ display: flex; }}
  .link-bar input {{
    background: var(--bg);
    color: var(--fg);
    border: 1px solid var(--border);
    border-radius: 3px;
    padding: 4px 6px;
    font-size: 12px;
    outline: none;
  }}
  .link-bar input:focus {{ border-color: var(--accent); }}
  .link-bar input.err {{ border-color: #dc2626; }}
  .link-bar .url {{ flex: 1; font-family: monospace; }}
  .link-bar .ok {{
    background: var(--accent);
    color: #ffffff;
    border: none;
    border-radius: 3px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}
  .link-bar .cancel {{
    background: transparent;
    color: var(--fg);
    border: 1px solid var(--border);
    border-radius: 3px;
    padding: 4px 8px;
    font-size: 12px;
    cursor: pointer;
  }}
  #editor {{
    flex: 1;
    overflow-y: auto;
    padding: 10px 12px;
    outline: none;
    word-wrap: break-word;
  }}
  #editor h1 {{ font-size: 1.35em; font-weight: 700; margin: 0.45em 0 0.25em; }}
  #editor h2 {{ font-size: 1.18em; font-weight: 700; margin: 0.45em 0 0.25em; }}
  #editor h3 {{ font-size: 1.05em; font-weight: 700; margin: 0.4em 0 0.2em; }}
  #editor p {{ margin: 0.25em 0; }}
  #editor ul, #editor ol {{ margin: 0.3em 0; padding-left: 1.4em; }}
  #editor ul[data-task-list] {{ list-style: none; padding-left: 0.2em; }}
  #editor li[data-task-item] {{ display: flex; align-items: flex-start; gap: 6px; margin: 2px 0; }}
  #editor li[data-task-item] input[type="checkbox"] {{ margin-top: 3px; accent-color: var(--accent); }}
  #editor blockquote {{
    margin: 0.4em 0;
    padding-left: 10px;
    border-left: 3px solid var(--accent);
    color: var(--muted);
    font-style: italic;
  }}
  #editor code {{
    font-family: monospace;
    font-size: 0.92em;
    background: var(--code-bg);
    padding: 1px 4px;
    border-radius: 3px;
  }}
  #editor pre {{
    margin: 0.4em 0;
    padding: 8px 10px;
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-radius: 4px;
    overflow-x: auto;
  }}
  #editor pre code {{ background: transparent; padding: 0; }}
  #editor a {{ color: var(--accent); text-decoration: underline; }}
  #editor hr {{ border: none; border-top: 1px solid var(--border); margin: 0.6em 0; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="toolbar" id="toolbar">
    <button type="button" data-cmd="h1" title="# H1">H1</button>
    <button type="button" data-cmd="h2" title="## H2">H2</button>
    <button type="button" data-cmd="h3" title="### H3">H3</button>
    <span class="sep"></span>
    <button type="button" data-cmd="bold" title="**Bold**"><b>B</b></button>
    <button type="button" data-cmd="italic" title="*Italic*"><i>I</i></button>
    <button type="button" data-cmd="strike" title="~~Strike~~"><s>S</s></button>
    <button type="button" data-cmd="code" title="`Code`">&lt;&gt;</button>
    <span class="sep"></span>
    <button type="button" data-cmd="ul" title="- List">&bull;</button>
    <button type="button" data-cmd="ol" title="1. List">1.</button>
    <button type="button" data-cmd="task" title="- [ ] Checklist">&#9745;</button>
    <span class="sep"></span>
    <button type="button" data-cmd="quote" title="&gt; Quote">&ldquo;</button>
    <button type="button" data-cmd="codeblock" title="``` Code Block">{{ }}</button>
    <button type="button" data-cmd="link" title="[Text](https://...)">Link</button>
    <button type="button" data-cmd="hr" title="---">&mdash;</button>
  </div>
  <div class="link-bar" id="linkBar">
    <input type="text" id="linkText" style="width:130px" />
    <input type="url" id="linkUrl" class="url" />
    <button type="button" class="ok" id="linkOk"></button>
    <button type="button" class="cancel" id="linkCancel">&times;</button>
  </div>
  <div id="editor" contenteditable="true" spellcheck="true"></div>
</div>
<script>
(function() {{
  "use strict";
  var LABELS = {labels_json};
  var SAFE_URL_RE = /^(https?:\/\/|mailto:)/i;
  var editor = document.getElementById("editor");
  var linkBar = document.getElementById("linkBar");
  var linkTextEl = document.getElementById("linkText");
  var linkUrlEl = document.getElementById("linkUrl");
  var linkOkBtn = document.getElementById("linkOk");
  var linkCancelBtn = document.getElementById("linkCancel");
  var savedRange = null;
  var lastPosted = null;

  linkTextEl.placeholder = LABELS.linkText || "Link label";
  linkUrlEl.placeholder = LABELS.linkUrl || "https://...";
  linkOkBtn.textContent = LABELS.insertLink || "Insert";

  function isSafeUrl(raw) {{
    var s = String(raw || "").trim();
    if (!s || /[\u0000-\u001f\s]/.test(s)) return false;
    return SAFE_URL_RE.test(s);
  }}

  function sanitizeUrl(raw) {{
    var s = String(raw || "").trim();
    if (!s) return null;
    if (!/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(s) && /^[\w.-]+\.[a-zA-Z]{{2,}}(\/|$)/.test(s)) {{
      s = "https://" + s;
    }}
    return isSafeUrl(s) ? s : null;
  }}

  function appendInline(parent, text) {{
    var re = /(`[^`\n]+`|\*\*[^*\n]+?\*\*|~~[^~\n]+?~~|\*[^*\n]+?\*|\[([^\]\n]+)\]\(([^)\s]+)\))/g;
    var last = 0;
    var m;
    while ((m = re.exec(text)) !== null) {{
      if (m.index > last) {{
        parent.appendChild(document.createTextNode(text.slice(last, m.index)));
      }}
      var tok = m[0];
      if (tok.charAt(0) === "`" && tok.charAt(tok.length - 1) === "`" && tok.length >= 3) {{
        var c = document.createElement("code");
        c.textContent = tok.slice(1, -1);
        parent.appendChild(c);
      }} else if (tok.slice(0, 2) === "**" && tok.slice(-2) === "**" && tok.length >= 5) {{
        var st = document.createElement("strong");
        appendInline(st, tok.slice(2, -2));
        parent.appendChild(st);
      }} else if (tok.slice(0, 2) === "~~" && tok.slice(-2) === "~~" && tok.length >= 5) {{
        var dl = document.createElement("del");
        appendInline(dl, tok.slice(2, -2));
        parent.appendChild(dl);
      }} else if (tok.charAt(0) === "*" && tok.charAt(tok.length - 1) === "*" && tok.length >= 3) {{
        var em = document.createElement("em");
        appendInline(em, tok.slice(1, -1));
        parent.appendChild(em);
      }} else if (m[2] !== undefined && m[3] !== undefined) {{
        if (isSafeUrl(m[3])) {{
          var a = document.createElement("a");
          a.setAttribute("href", m[3]);
          a.textContent = m[2];
          parent.appendChild(a);
        }} else {{
          parent.appendChild(document.createTextNode(m[2]));
        }}
      }} else {{
        parent.appendChild(document.createTextNode(tok));
      }}
      last = m.index + tok.length;
    }}
    if (last < text.length) {{
      parent.appendChild(document.createTextNode(text.slice(last)));
    }}
  }}

  function makeTaskLi(checked, text) {{
    var li = document.createElement("li");
    li.setAttribute("data-task-item", "true");
    var cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !!checked;
    if (checked) cb.setAttribute("checked", "checked");
    cb.setAttribute("contenteditable", "false");
    li.appendChild(cb);
    li.appendChild(document.createTextNode(" "));
    var sp = document.createElement("span");
    appendInline(sp, text);
    if (!sp.childNodes.length) sp.appendChild(document.createElement("br"));
    li.appendChild(sp);
    return li;
  }}

  function populateDom(md) {{
    while (editor.firstChild) editor.removeChild(editor.firstChild);
    var norm = String(md || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    if (!norm.trim()) {{
      var emptyP = document.createElement("p");
      emptyP.appendChild(document.createElement("br"));
      editor.appendChild(emptyP);
      return;
    }}
    var lines = norm.split("\n");
    var i = 0;
    while (i < lines.length) {{
      var line = lines[i];
      if (!line.trim()) {{ i += 1; continue; }}
      var fence = line.match(/^```([a-zA-Z0-9_+-]*)\s*$/);
      if (fence) {{
        var lang = fence[1] || "";
        var codeLines = [];
        i += 1;
        while (i < lines.length && !/^```\s*$/.test(lines[i])) {{
          codeLines.push(lines[i]);
          i += 1;
        }}
        if (i < lines.length) i += 1;
        var pre = document.createElement("pre");
        if (lang) pre.setAttribute("data-lang", lang);
        var codeEl = document.createElement("code");
        codeEl.textContent = codeLines.join("\n");
        pre.appendChild(codeEl);
        editor.appendChild(pre);
        continue;
      }}
      if (/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line)) {{
        editor.appendChild(document.createElement("hr"));
        i += 1;
        continue;
      }}
      var hm = line.match(/^(#{{1,6}})\s+(.*)$/);
      if (hm) {{
        var h = document.createElement("h" + Math.min(6, hm[1].length));
        appendInline(h, hm[2].trim());
        editor.appendChild(h);
        i += 1;
        continue;
      }}
      if (/^\s*>\s?/.test(line)) {{
        var qLines = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {{
          qLines.push(lines[i].replace(/^\s*>\s?/, ""));
          i += 1;
        }}
        var bq = document.createElement("blockquote");
        var qp = document.createElement("p");
        for (var qi = 0; qi < qLines.length; qi++) {{
          if (qi > 0) qp.appendChild(document.createElement("br"));
          appendInline(qp, qLines[qi]);
        }}
        bq.appendChild(qp);
        editor.appendChild(bq);
        continue;
      }}
      if (/^\s*[-*+]\s+/.test(line)) {{
        var ul = document.createElement("ul");
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {{
          var tm = lines[i].match(/^\s*[-*+]\s+\[([ xX])\]\s*(.*)$/);
          if (tm) {{
            ul.setAttribute("data-task-list", "true");
            ul.appendChild(makeTaskLi(tm[1].toLowerCase() === "x", tm[2]));
          }} else {{
            var li = document.createElement("li");
            appendInline(li, lines[i].replace(/^\s*[-*+]\s+/, ""));
            ul.appendChild(li);
          }}
          i += 1;
        }}
        editor.appendChild(ul);
        continue;
      }}
      if (/^\s*\d+\.\s+/.test(line)) {{
        var ol = document.createElement("ol");
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {{
          var oli = document.createElement("li");
          appendInline(oli, lines[i].replace(/^\s*\d+\.\s+/, ""));
          ol.appendChild(oli);
          i += 1;
        }}
        editor.appendChild(ol);
        continue;
      }}
      var pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !/^```/.test(lines[i]) &&
        !/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(lines[i]) &&
        !/^(#{{1,6}})\s+/.test(lines[i]) &&
        !/^\s*>\s?/.test(lines[i]) &&
        !/^\s*[-*+]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i])
      ) {{
        pLines.push(lines[i]);
        i += 1;
      }}
      var p = document.createElement("p");
      for (var pi = 0; pi < pLines.length; pi++) {{
        if (pi > 0) p.appendChild(document.createElement("br"));
        appendInline(p, pLines[pi]);
      }}
      editor.appendChild(p);
    }}
  }}

  function serInline(node) {{
    if (node.nodeType === 3) return (node.textContent || "").replace(/\u00a0/g, " ");
    if (node.nodeType !== 1) return "";
    var tag = node.tagName.toLowerCase();
    if (tag === "script" || tag === "style" || tag === "iframe" || tag === "input") return "";
    if (tag === "br") return "\n";
    if (tag === "code") {{
      var raw = (node.textContent || "").replace(/\u00a0/g, " ").replace(/`/g, "");
      return raw ? "`" + raw + "`" : "";
    }}
    var out = "";
    for (var i = 0; i < node.childNodes.length; i++) out += serInline(node.childNodes[i]);
    if (tag === "strong" || tag === "b") {{
      var t = out.trim();
      if (!t) return out;
      return (out.match(/^\s*/)[0]) + "**" + t + "**" + (out.match(/\s*$/)[0]);
    }}
    if (tag === "em" || tag === "i") {{
      var t2 = out.trim();
      if (!t2) return out;
      return (out.match(/^\s*/)[0]) + "*" + t2 + "*" + (out.match(/\s*$/)[0]);
    }}
    if (tag === "del" || tag === "s" || tag === "strike") {{
      var t3 = out.trim();
      if (!t3) return out;
      return (out.match(/^\s*/)[0]) + "~~" + t3 + "~~" + (out.match(/\s*$/)[0]);
    }}
    if (tag === "a") {{
      var href = node.getAttribute("href") || "";
      var lbl = out.trim();
      if (lbl && isSafeUrl(href)) return "[" + lbl + "](" + href.trim() + ")";
      return out;
    }}
    return out;
  }}

  function serList(listEl, indent) {{
    var ordered = listEl.tagName.toLowerCase() === "ol";
    var rows = [];
    var num = 1;
    for (var i = 0; i < listEl.childNodes.length; i++) {{
      var ch = listEl.childNodes[i];
      if (ch.nodeType !== 1 || ch.tagName.toLowerCase() !== "li") continue;
      var cb = ch.querySelector(":scope > input[type='checkbox']");
      var prefix = cb ? (cb.checked ? "- [x] " : "- [ ] ") : (ordered ? (num + ". ") : "- ");
      var parts = [];
      var nested = [];
      for (var j = 0; j < ch.childNodes.length; j++) {{
        var sub = ch.childNodes[j];
        if (sub.nodeType === 1) {{
          var st = sub.tagName.toLowerCase();
          if (st === "input") continue;
          if (st === "ul" || st === "ol") {{
            var subMd = serList(sub, indent + "  ");
            if (subMd) nested.push(subMd);
            continue;
          }}
        }}
        parts.push(serInline(sub));
      }}
      var line = indent + prefix + parts.join("").replace(/\n+$/, "").trim();
      rows.push(nested.length ? (line + "\n" + nested.join("\n")) : line);
      num += 1;
    }}
    return rows.join("\n");
  }}

  function serBlocks(root) {{
    var blocks = [];
    var buf = "";
    function flush() {{
      var c = buf.replace(/\n+$/, "").trim();
      if (c) blocks.push(c);
      buf = "";
    }}
    for (var i = 0; i < root.childNodes.length; i++) {{
      var n = root.childNodes[i];
      if (n.nodeType === 3) {{ buf += (n.textContent || "").replace(/\u00a0/g, " "); continue; }}
      if (n.nodeType !== 1) continue;
      var tag = n.tagName.toLowerCase();
      if (tag === "script" || tag === "style" || tag === "iframe") continue;
      if (/^h[1-6]$/.test(tag)) {{
        flush();
        var lv = parseInt(tag.charAt(1), 10);
        var txt = serInline(n).replace(/\n+/g, " ").trim();
        if (txt) blocks.push(Array(lv + 1).join("#") + " " + txt);
        continue;
      }}
      if (tag === "hr") {{ flush(); blocks.push("---"); continue; }}
      if (tag === "pre") {{
        flush();
        var lang = (n.getAttribute("data-lang") || "").replace(/[^a-zA-Z0-9_+-]/g, "");
        var ce = n.querySelector("code");
        var ct = (ce ? ce.textContent : n.textContent || "").replace(/\u00a0/g, " ").replace(/\n+$/, "");
        blocks.push("```" + lang + "\n" + ct + "\n```");
        continue;
      }}
      if (tag === "blockquote") {{
        flush();
        var bqInner = serBlocks(n);
        if (bqInner) {{
          blocks.push(bqInner.split("\n").map(function(l) {{ return l.trim() ? ("> " + l) : ">"; }}).join("\n"));
        }}
        continue;
      }}
      if (tag === "ul" || tag === "ol") {{
        flush();
        var lmd = serList(n, "");
        if (lmd) blocks.push(lmd);
        continue;
      }}
      if (tag === "p" || tag === "div") {{
        flush();
        var hasBlock = false;
        for (var k = 0; k < n.children.length; k++) {{
          var ct2 = n.children[k].tagName.toLowerCase();
          if (["p","div","ul","ol","blockquote","pre","hr","h1","h2","h3","h4","h5","h6"].indexOf(ct2) >= 0) {{
            hasBlock = true;
            break;
          }}
        }}
        var content = hasBlock ? serBlocks(n) : serInline(n).replace(/\n+$/, "").trim();
        if (content) blocks.push(content);
        continue;
      }}
      buf += serInline(n);
    }}
    flush();
    return blocks.join("\n\n").replace(/\n{{3,}}/g, "\n\n").trim();
  }}

  function postMarkdown() {{
    var md = serBlocks(editor);
    if (md === lastPosted) return;
    lastPosted = md;
    if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.deckMarkdown) {{
      window.webkit.messageHandlers.deckMarkdown.postMessage(md);
    }}
  }}

  function ensureSelection() {{
    editor.focus();
    var sel = window.getSelection();
    if (!sel) return null;
    if (sel.rangeCount === 0 || !editor.contains(sel.getRangeAt(0).commonAncestorContainer)) {{
      var r = document.createRange();
      r.selectNodeContents(editor);
      r.collapse(false);
      sel.removeAllRanges();
      sel.addRange(r);
      return {{ sel: sel, range: r }};
    }}
    return {{ sel: sel, range: sel.getRangeAt(0) }};
  }}

  function toggleBlock(tag) {{
    var info = ensureSelection();
    if (!info) return;
    var cur = info.range.startContainer;
    var active = false;
    while (cur && cur !== editor) {{
      if (cur.nodeType === 1 && cur.tagName.toLowerCase() === tag) {{ active = true; break; }}
      cur = cur.parentNode;
    }}
    document.execCommand("formatBlock", false, active ? "p" : tag);
    postMarkdown();
  }}

  document.getElementById("toolbar").addEventListener("mousedown", function(e) {{
    if (e.target.closest("button")) e.preventDefault();
  }});

  document.getElementById("toolbar").addEventListener("click", function(e) {{
    var btn = e.target.closest("button[data-cmd]");
    if (!btn) return;
    var cmd = btn.getAttribute("data-cmd");
    if (cmd === "h1" || cmd === "h2" || cmd === "h3") {{ toggleBlock(cmd); return; }}
    if (cmd === "quote") {{ toggleBlock("blockquote"); return; }}
    if (cmd === "bold") {{ editor.focus(); document.execCommand("bold"); postMarkdown(); return; }}
    if (cmd === "italic") {{ editor.focus(); document.execCommand("italic"); postMarkdown(); return; }}
    if (cmd === "strike") {{ editor.focus(); document.execCommand("strikeThrough"); postMarkdown(); return; }}
    if (cmd === "ul") {{ editor.focus(); document.execCommand("insertUnorderedList"); postMarkdown(); return; }}
    if (cmd === "ol") {{ editor.focus(); document.execCommand("insertOrderedList"); postMarkdown(); return; }}
    if (cmd === "code") {{
      var info = ensureSelection();
      if (!info) return;
      var txt = info.range.toString();
      var ce = document.createElement("code");
      ce.textContent = txt || "code";
      info.range.deleteContents();
      info.range.insertNode(ce);
      var nr = document.createRange();
      if (txt) {{ nr.setStartAfter(ce); nr.collapse(true); }} else {{ nr.selectNodeContents(ce); }}
      info.sel.removeAllRanges();
      info.sel.addRange(nr);
      postMarkdown();
      return;
    }}
    if (cmd === "codeblock") {{
      var info2 = ensureSelection();
      if (!info2) return;
      var txt2 = info2.range.toString();
      var pre = document.createElement("pre");
      var c2 = document.createElement("code");
      c2.textContent = txt2;
      if (!txt2) c2.appendChild(document.createElement("br"));
      pre.appendChild(c2);
      var tp = document.createElement("p");
      tp.appendChild(document.createElement("br"));
      info2.range.deleteContents();
      info2.range.insertNode(tp);
      info2.range.insertNode(pre);
      var nr2 = document.createRange();
      nr2.selectNodeContents(c2);
      nr2.collapse(false);
      info2.sel.removeAllRanges();
      info2.sel.addRange(nr2);
      postMarkdown();
      return;
    }}
    if (cmd === "task") {{
      var info3 = ensureSelection();
      if (!info3) return;
      var ul = document.createElement("ul");
      ul.setAttribute("data-task-list", "true");
      var li = makeTaskLi(false, info3.range.toString().trim());
      ul.appendChild(li);
      info3.range.deleteContents();
      info3.range.insertNode(ul);
      var sp = li.querySelector("span");
      if (sp) {{
        var nr3 = document.createRange();
        nr3.selectNodeContents(sp);
        nr3.collapse(false);
        info3.sel.removeAllRanges();
        info3.sel.addRange(nr3);
      }}
      postMarkdown();
      return;
    }}
    if (cmd === "hr") {{
      var info4 = ensureSelection();
      if (!info4) return;
      var hr = document.createElement("hr");
      var p4 = document.createElement("p");
      p4.appendChild(document.createElement("br"));
      info4.range.deleteContents();
      info4.range.insertNode(p4);
      info4.range.insertNode(hr);
      var nr4 = document.createRange();
      nr4.selectNodeContents(p4);
      nr4.collapse(true);
      info4.sel.removeAllRanges();
      info4.sel.addRange(nr4);
      postMarkdown();
      return;
    }}
    if (cmd === "link") {{
      var info5 = ensureSelection();
      savedRange = info5 ? info5.range.cloneRange() : null;
      linkTextEl.value = info5 ? info5.range.toString() : "";
      linkUrlEl.value = "";
      linkUrlEl.classList.remove("err");
      linkBar.classList.add("open");
      linkUrlEl.focus();
    }}
  }});

  function applyLink() {{
    var safe = sanitizeUrl(linkUrlEl.value);
    if (!safe) {{ linkUrlEl.classList.add("err"); return; }}
    var label = linkTextEl.value.trim() || safe;
    linkBar.classList.remove("open");
    editor.focus();
    var sel = window.getSelection();
    if (!sel) return;
    var r = savedRange && editor.contains(savedRange.commonAncestorContainer) ? savedRange : null;
    if (!r) {{
      r = document.createRange();
      r.selectNodeContents(editor);
      r.collapse(false);
    }}
    sel.removeAllRanges();
    sel.addRange(r);
    var a = document.createElement("a");
    a.setAttribute("href", safe);
    a.textContent = label;
    r.deleteContents();
    r.insertNode(a);
    var sp = document.createTextNode(" ");
    var ar = document.createRange();
    ar.setStartAfter(a);
    ar.collapse(true);
    ar.insertNode(sp);
    ar.setStartAfter(sp);
    ar.collapse(true);
    sel.removeAllRanges();
    sel.addRange(ar);
    savedRange = null;
    postMarkdown();
  }}

  linkOkBtn.addEventListener("click", applyLink);
  linkCancelBtn.addEventListener("click", function() {{ linkBar.classList.remove("open"); editor.focus(); }});
  linkUrlEl.addEventListener("keydown", function(e) {{
    if (e.key === "Enter") {{ e.preventDefault(); applyLink(); }}
    else if (e.key === "Escape") {{ e.preventDefault(); linkBar.classList.remove("open"); editor.focus(); }}
  }});

  editor.addEventListener("paste", function(e) {{
    e.preventDefault();
    var plain = (e.clipboardData && e.clipboardData.getData("text/plain")) || "";
    if (!plain) return;
    var info = ensureSelection();
    if (!info) return;
    info.range.deleteContents();
    var tn = document.createTextNode(plain);
    info.range.insertNode(tn);
    var nr = document.createRange();
    nr.setStartAfter(tn);
    nr.collapse(true);
    info.sel.removeAllRanges();
    info.sel.addRange(nr);
    postMarkdown();
  }});

  editor.addEventListener("keydown", function(e) {{
    if (e.key !== "Enter" || e.shiftKey) return;
    var sel = window.getSelection();
    if (!sel || sel.rangeCount === 0) return;
    var cur = sel.getRangeAt(0).startContainer;
    var taskLi = null;
    while (cur && cur !== editor) {{
      if (cur.nodeType === 1 && cur.tagName.toLowerCase() === "li" && cur.querySelector(":scope > input[type='checkbox']")) {{
        taskLi = cur;
        break;
      }}
      cur = cur.parentNode;
    }}
    if (!taskLi || !taskLi.parentNode) return;
    e.preventDefault();
    if (!(taskLi.textContent || "").trim()) {{
      var ul = taskLi.parentNode;
      var p = document.createElement("p");
      p.appendChild(document.createElement("br"));
      ul.parentNode.insertBefore(p, ul.nextSibling);
      taskLi.remove();
      if (!ul.children.length) ul.remove();
      var rExit = document.createRange();
      rExit.selectNodeContents(p);
      rExit.collapse(true);
      sel.removeAllRanges();
      sel.addRange(rExit);
      postMarkdown();
      return;
    }}
    var nextLi = makeTaskLi(false, "");
    taskLi.parentNode.insertBefore(nextLi, taskLi.nextSibling);
    var sp = nextLi.querySelector("span");
    var rNext = document.createRange();
    rNext.selectNodeContents(sp);
    rNext.collapse(true);
    sel.removeAllRanges();
    sel.addRange(rNext);
    postMarkdown();
  }});

  editor.addEventListener("click", function(e) {{
    if (e.target && e.target.tagName && e.target.tagName.toLowerCase() === "a") {{
      e.preventDefault();
    }}
    if (e.target && e.target.tagName && e.target.tagName.toLowerCase() === "input" && e.target.type === "checkbox") {{
      setTimeout(postMarkdown, 0);
    }}
  }});

  editor.addEventListener("input", postMarkdown);
  editor.addEventListener("blur", postMarkdown);

  window.__deckSetMarkdown = function(md) {{
    lastPosted = String(md || "");
    populateDom(lastPosted);
  }};

  var initial = {initial_md_json};
  lastPosted = initial;
  populateDom(initial);
}})();
</script>
</body>
</html>"""


class CardEditorDialogGtk3(Gtk.Dialog):
    """GTK3 dialog for creating or modifying Nextcloud Deck cards with a primary Rendered WebView
    and secondary raw Nextcloud Markdown Code editor."""

    def __init__(
        self,
        parent: Gtk.Window,
        plugin_manager: PluginManager,
        translator: Translator,
        card: dict[str, Any] | None = None,
        board_labels: list[dict[str, Any]] | None = None,
    ) -> None:
        title = translator._("Edit Deck Card") if card else translator._("Create Deck Card")
        super().__init__(title=title, transient_for=parent, flags=Gtk.DialogFlags.MODAL)
        self._plugins = plugin_manager
        self._tr = translator
        self._is_german = translator._("Due") == "Fällig"
        self._board_labels: list[dict[str, Any]] = list(board_labels or [])
        self._existing_tag_buttons: list[tuple[int, str, Gtk.ToggleButton]] = []
        self._custom_tags: list[dict[str, Any]] = []
        self._new_tag_color_hex: str = _DECK_TAG_PALETTE[1]
        self._swatch_buttons: list[tuple[str, Gtk.Button]] = []
        self._markdown_text: str = str(card.get("description", "")) if card else ""
        self._syncing_desc: bool = False
        self._webview: Any = None
        self._webview_loaded: bool = False
        self.set_default_size(640, 580)

        self.add_button(translator._("Cancel"), Gtk.ResponseType.CANCEL)
        save_btn = self.add_button(translator._("Save"), Gtk.ResponseType.OK)
        save_btn.get_style_context().add_class("suggested-action")

        area = self.get_content_area()
        area.set_spacing(12)
        area.set_margin_start(16)
        area.set_margin_end(16)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        self._title_entry = Gtk.Entry()
        self._title_entry.set_placeholder_text(translator._("Card title"))
        if card:
            self._title_entry.set_text(str(card.get("title", "")))
        area.pack_start(self._title_entry, False, False, 0)

        # Modern two-column Start & Due Date/Time pickers with unified popover controls.
        schedule_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        schedule_row.set_homogeneous(True)

        self._start_state, start_widget = self._build_modern_datetime_picker(
            label_text=translator._("Start Date"),
            initial_iso=card.get("startdate") if card else None,
            default_hour=9,
            default_minute=0,
        )
        self._due_state, due_widget = self._build_modern_datetime_picker(
            label_text=translator._("Due Date"),
            initial_iso=card.get("duedate") if card else None,
            default_hour=17,
            default_minute=0,
        )
        schedule_row.pack_start(start_widget, True, True, 0)
        schedule_row.pack_start(due_widget, True, True, 0)
        area.pack_start(schedule_row, False, False, 0)

        # Nextcloud Deck Tag selector + inline custom tag creator synchronized with the board.
        tags_section = self._build_tags_section(card)
        area.pack_start(tags_section, False, False, 0)

        # Dual-mode Description Editor:
        # Page 0 (PRIMARY / DEFAULT): Rendered WebView (strict Nextcloud Deck Markdown syntax)
        # Page 1: Raw Nextcloud Markdown Code editor
        desc_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._notebook = Gtk.Notebook()

        rendered_page = self._build_rendered_webview_page(parent)
        self._notebook.append_page(
            rendered_page,
            Gtk.Label(label=translator._("Rendered (WebView)")),
        )

        self._desc_view = Gtk.TextView()
        self._desc_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._desc_view.get_style_context().add_class("deck-markdown-editor")
        self._desc_view.get_buffer().set_text(self._markdown_text)
        self._desc_view.get_buffer().connect("changed", self._on_markdown_buffer_changed)

        markdown_scroller = Gtk.ScrolledWindow()
        markdown_scroller.set_min_content_height(190)
        markdown_scroller.add(self._desc_view)
        self._notebook.append_page(
            markdown_scroller,
            Gtk.Label(label=translator._("Markdown Code")),
        )

        self._notebook.connect("switch-page", self._on_switch_page)
        desc_container.pack_start(self._notebook, True, True, 0)

        syntax_hint = Gtk.Label(
            label=translator._("Strictly Nextcloud Deck Markdown syntax (no raw HTML)")
        )
        syntax_hint.set_xalign(0.0)
        syntax_hint.get_style_context().add_class("deck-syntax-hint")
        desc_container.pack_start(syntax_hint, False, False, 0)

        area.pack_start(desc_container, True, True, 0)

        self.show_all()
        self._notebook.set_current_page(0)

    @staticmethod
    def _lookup_theme_hex(widget: Gtk.Widget, name: str, fallback: str) -> str:
        ctx = widget.get_style_context()
        found, rgba = ctx.lookup_color(name)
        if not found:
            return fallback
        r = max(0, min(255, int(round(rgba.red * 255))))
        g = max(0, min(255, int(round(rgba.green * 255))))
        b = max(0, min(255, int(round(rgba.blue * 255))))
        return f"#{r:02x}{g:02x}{b:02x}"

    def _build_rendered_webview_page(self, theme_source: Gtk.Widget) -> Gtk.Widget:
        """Build the primary Rendered WebView editor using WebKit2GTK (with safe GTK fallback)."""
        wk = _get_webkit2()
        if wk is not None:
            ucm = wk.UserContentManager()
            ucm.register_script_message_handler("deckMarkdown")
            ucm.connect("script-message-received::deckMarkdown", self._on_webview_markdown_changed)

            webview = wk.WebView.new_with_user_content_manager(ucm)
            webview.set_hexpand(True)
            webview.set_vexpand(True)
            webview.set_size_request(-1, 210)

            settings = webview.get_settings()
            settings.set_enable_javascript(True)
            for setter, val in (
                ("set_enable_plugins", False),
                ("set_enable_java", False),
                ("set_allow_file_access_from_file_urls", False),
                ("set_allow_universal_access_from_file_urls", False),
                ("set_enable_developer_extras", False),
                ("set_enable_write_console_messages_to_stdout", False),
            ):
                if hasattr(settings, setter):
                    getattr(settings, setter)(val)

            webview.connect("decide-policy", self._on_webview_decide_policy)
            webview.connect("context-menu", self._on_webview_context_menu)
            webview.connect("load-changed", self._on_webview_load_changed)

            base_hex = self._lookup_theme_hex(theme_source, "theme_base_color", "#ffffff")
            fg_hex = self._lookup_theme_hex(theme_source, "theme_text_color", "#232629")
            bg_hex = self._lookup_theme_hex(theme_source, "theme_bg_color", "#eceef0")
            border_hex = self._lookup_theme_hex(theme_source, "borders", "#cfd4dc")
            accent_hex = self._lookup_theme_hex(theme_source, "theme_selected_bg_color", "#35a854")
            is_dark = int(base_hex[1:3], 16) < 90
            colors = {
                "base": base_hex,
                "fg": fg_hex,
                "toolbar": bg_hex,
                "border": border_hex,
                "accent": accent_hex,
                "code_bg": "#2b2d30" if is_dark else "#e6e8ec",
                "muted": "#a0a6af" if is_dark else "#5c636b",
            }
            labels = {
                "linkText": self._tr._("Link label"),
                "linkUrl": "https://...",
                "insertLink": self._tr._("Insert Link"),
            }
            html = _build_nextcloud_webview_html(self._markdown_text, colors, labels)
            webview.load_html(html, None)
            self._webview = webview

            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            frame.get_style_context().add_class("deck-webview-frame")
            frame.pack_start(webview, True, True, 0)
            return frame

        # Graceful fallback when gir1.2-webkit2-4.1 is not installed yet.
        fallback_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        fallback_box.set_margin_start(8)
        fallback_box.set_margin_end(8)
        fallback_box.set_margin_top(8)
        fallback_box.set_margin_bottom(8)

        notice = Gtk.Label(
            label=self._tr._("Install gir1.2-webkit2-4.1 for live WebView editing (showing Pango preview).")
        )
        notice.set_xalign(0.0)
        notice.set_line_wrap(True)
        notice.get_style_context().add_class("deck-syntax-hint")
        fallback_box.pack_start(notice, False, False, 0)

        self._fallback_preview_label = Gtk.Label()
        self._fallback_preview_label.set_xalign(0.0)
        self._fallback_preview_label.set_yalign(0.0)
        self._fallback_preview_label.set_line_wrap(True)
        scroller = Gtk.ScrolledWindow()
        scroller.set_min_content_height(170)
        scroller.add(self._fallback_preview_label)
        fallback_box.pack_start(scroller, True, True, 0)
        self._refresh_fallback_preview()
        return fallback_box

    def _on_webview_decide_policy(self, _webview: Any, decision: Any, decision_type: Any) -> bool:
        """Block all external navigation and popup windows inside the card editor WebView."""
        if WebKit2 is None:
            return False
        if decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            return True
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            nav_action = decision.get_navigation_action()
            nav_type = nav_action.get_navigation_type()
            uri = nav_action.get_request().get_uri() or ""
            if nav_type == WebKit2.NavigationType.OTHER and (uri == "" or uri.startswith("about:blank")):
                decision.use()
                return True
            decision.ignore()
            return True
        return False

    @staticmethod
    def _on_webview_context_menu(_webview: Any, context_menu: Any, _event: Any, _hit_test: Any) -> bool:
        """Restrict WebView context menu strictly to text-editing clipboard actions."""
        if WebKit2 is None:
            return True
        allowed = {
            WebKit2.ContextMenuAction.CUT,
            WebKit2.ContextMenuAction.COPY,
            WebKit2.ContextMenuAction.PASTE,
            WebKit2.ContextMenuAction.DELETE,
            WebKit2.ContextMenuAction.SELECT_ALL,
            WebKit2.ContextMenuAction.UNDO,
            WebKit2.ContextMenuAction.REDO,
        }
        for item in list(context_menu.get_items()):
            if item.get_stock_action() not in allowed:
                context_menu.remove(item)
        return False

    def _on_webview_load_changed(self, _webview: Any, load_event: Any) -> None:
        if WebKit2 is not None and load_event == WebKit2.LoadEvent.FINISHED:
            self._webview_loaded = True
            self._push_markdown_to_webview()

    def _on_webview_markdown_changed(self, _ucm: Any, js_result: Any) -> None:
        try:
            js_val = js_result.get_js_value()
            new_md = js_val.to_string() if js_val is not None else ""
        except Exception:
            return
        if new_md == self._markdown_text:
            return
        self._markdown_text = new_md
        self._syncing_desc = True
        try:
            self._desc_view.get_buffer().set_text(new_md)
        finally:
            self._syncing_desc = False

    def _on_markdown_buffer_changed(self, buf: Gtk.TextBuffer) -> None:
        if self._syncing_desc:
            return
        self._markdown_text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)

    def _push_markdown_to_webview(self) -> None:
        if self._webview is None or not self._webview_loaded:
            return
        script = f"if (window.__deckSetMarkdown) {{ window.__deckSetMarkdown({json.dumps(self._markdown_text)}); }}"
        if hasattr(self._webview, "evaluate_javascript"):
            self._webview.evaluate_javascript(script, -1, None, None, None, None, None)
        else:
            self._webview.run_javascript(script, None, None, None)

    def _refresh_fallback_preview(self) -> None:
        lbl = getattr(self, "_fallback_preview_label", None)
        if lbl is None:
            return
        results = self._plugins.dispatch("on_card_detail_open", markdown=self._markdown_text)
        pango_markup = next((r for r in results if isinstance(r, str)), None)
        if pango_markup:
            lbl.set_markup(pango_markup)
        else:
            lbl.set_text(self._markdown_text)

    @staticmethod
    def _normalize_hex6(raw: Any, fallback: str = "317CCC") -> str:
        text = str(raw or "").strip().lstrip("#").upper()
        if len(text) == 6 and all(ch in "0123456789ABCDEF" for ch in text):
            return text
        return fallback

    @staticmethod
    def _contrast_fg(hex6: str) -> str:
        r = int(hex6[0:2], 16) / 255.0
        g = int(hex6[2:4], 16) / 255.0
        b = int(hex6[4:6], 16) / 255.0
        return "#1f2328" if (0.299 * r + 0.587 * g + 0.114 * b) > 0.62 else "#ffffff"

    def _create_tag_toggle_button(self, title: str, hex6: str, active: bool) -> Gtk.ToggleButton:
        fg = self._contrast_fg(hex6)
        btn = Gtk.ToggleButton()
        btn.set_can_focus(False)
        btn.get_style_context().add_class("deck-tag-toggle")

        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        swatch = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        swatch.set_size_request(10, 10)
        swatch.set_valign(Gtk.Align.CENTER)
        sw_prov = Gtk.CssProvider()
        sw_prov.load_from_data(
            f"* {{ background-color: #{hex6}; border-radius: 2px; }}".encode("utf-8")
        )
        swatch.get_style_context().add_provider(sw_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 4)

        lbl = Gtk.Label(label=title)
        inner.pack_start(swatch, False, False, 0)
        inner.pack_start(lbl, False, False, 0)
        btn.add(inner)

        btn_prov = Gtk.CssProvider()
        btn_prov.load_from_data(
            (
                f"button.deck-tag-toggle:checked {{ background-color: #{hex6}; "
                f"border-color: #{hex6}; color: {fg}; }}"
            ).encode("utf-8")
        )
        btn.get_style_context().add_provider(btn_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 4)
        btn.set_active(active)
        return btn

    def _build_tags_section(self, card: dict[str, Any] | None) -> Gtk.Box:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        heading = Gtk.Label(label=self._tr._("Tags (Nextcloud Deck)"))
        heading.set_xalign(0.0)
        heading.get_style_context().add_class("deck-datetime-label")
        section.pack_start(heading, False, False, 0)

        self._tags_flow = Gtk.FlowBox()
        self._tags_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._tags_flow.set_homogeneous(False)
        self._tags_flow.set_row_spacing(6)
        self._tags_flow.set_column_spacing(6)
        self._tags_flow.set_max_children_per_line(8)
        self._tags_flow.set_can_focus(False)
        self._tags_flow.get_style_context().add_class("deck-card-tags-flow")

        assigned_ids: set[int] = set()
        merged_labels: list[dict[str, Any]] = list(self._board_labels)
        seen_ids = {int(l["id"]) for l in merged_labels if isinstance(l, dict) and "id" in l}
        if card:
            for clbl in card.get("labels") or []:
                if isinstance(clbl, dict) and "id" in clbl:
                    lid = int(clbl["id"])
                    assigned_ids.add(lid)
                    if lid not in seen_ids:
                        seen_ids.add(lid)
                        merged_labels.append(
                            {
                                "id": lid,
                                "title": str(clbl.get("title") or "").strip(),
                                "color": self._normalize_hex6(clbl.get("color")),
                            }
                        )

        self._empty_tags_lbl = Gtk.Label(label=self._tr._("No tags defined on this board yet"))
        self._empty_tags_lbl.set_xalign(0.0)
        self._empty_tags_lbl.get_style_context().add_class("deck-card-muted")
        self._empty_tags_lbl.set_no_show_all(True)
        section.pack_start(self._empty_tags_lbl, False, False, 0)

        for lbl in merged_labels:
            lid = int(lbl["id"])
            ltitle = str(lbl.get("title") or "").strip()
            if not ltitle:
                continue
            hex6 = self._normalize_hex6(lbl.get("color"))
            tbtn = self._create_tag_toggle_button(ltitle, hex6, lid in assigned_ids)
            self._tags_flow.add(tbtn)
            self._existing_tag_buttons.append((lid, ltitle, tbtn))

        self._empty_tags_lbl.set_visible(len(self._existing_tag_buttons) == 0)
        section.pack_start(self._tags_flow, False, False, 0)

        # Inline custom tag creator synchronized directly with Nextcloud Deck on save.
        create_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        self._new_tag_entry = Gtk.Entry()
        self._new_tag_entry.set_placeholder_text(self._tr._("Create custom tag..."))
        self._new_tag_entry.set_hexpand(True)
        self._new_tag_entry.connect("activate", lambda *_: self._on_add_custom_tag())
        create_row.pack_start(self._new_tag_entry, True, True, 0)

        self._tag_color_btn = Gtk.ColorButton()
        self._tag_color_btn.set_tooltip_text(self._tr._("Tag Color"))
        rgba = Gdk.RGBA()
        rgba.parse(f"#{self._new_tag_color_hex}")
        self._tag_color_btn.set_rgba(rgba)

        def _select_tag_color(hex6: str) -> None:
            self._new_tag_color_hex = hex6
            c_rgba = Gdk.RGBA()
            if c_rgba.parse(f"#{hex6}"):
                self._tag_color_btn.set_rgba(c_rgba)
            for sw_hex, sw_btn in self._swatch_buttons:
                ctx = sw_btn.get_style_context()
                if sw_hex == hex6:
                    ctx.add_class("deck-tag-swatch-btn-active")
                else:
                    ctx.remove_class("deck-tag-swatch-btn-active")

        for sw_hex in _DECK_TAG_PALETTE:
            sw_btn = Gtk.Button()
            sw_btn.set_can_focus(False)
            sw_btn.set_tooltip_text(f"#{sw_hex}")
            sw_btn.get_style_context().add_class("deck-tag-swatch-btn")
            if sw_hex == self._new_tag_color_hex:
                sw_btn.get_style_context().add_class("deck-tag-swatch-btn-active")
            sw_prov = Gtk.CssProvider()
            sw_prov.load_from_data(
                f"button {{ background-color: #{sw_hex}; }}".encode("utf-8")
            )
            sw_btn.get_style_context().add_provider(sw_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 4)
            sw_btn.connect("clicked", lambda _b, h=sw_hex: _select_tag_color(h))
            self._swatch_buttons.append((sw_hex, sw_btn))
            create_row.pack_start(sw_btn, False, False, 0)

        def _on_color_btn_set(btn: Gtk.ColorButton) -> None:
            c = btn.get_rgba()
            hex6 = f"{int(c.red * 255):02X}{int(c.green * 255):02X}{int(c.blue * 255):02X}"
            self._new_tag_color_hex = hex6
            for sw_hex, sw_btn in self._swatch_buttons:
                ctx = sw_btn.get_style_context()
                if sw_hex == hex6:
                    ctx.add_class("deck-tag-swatch-btn-active")
                else:
                    ctx.remove_class("deck-tag-swatch-btn-active")

        self._tag_color_btn.connect("color-set", _on_color_btn_set)
        create_row.pack_start(self._tag_color_btn, False, False, 0)

        add_tag_btn = Gtk.Button.new_with_label(self._tr._("Add Tag"))
        add_tag_btn.set_can_focus(False)
        add_tag_btn.connect("clicked", lambda *_: self._on_add_custom_tag())
        create_row.pack_start(add_tag_btn, False, False, 0)

        section.pack_start(create_row, False, False, 0)
        return section

    def _on_add_custom_tag(self) -> None:
        title = self._new_tag_entry.get_text().strip()
        if not title:
            return
        lower = title.lower()
        for _lid, existing_title, btn in self._existing_tag_buttons:
            if existing_title.lower() == lower:
                btn.set_active(True)
                self._new_tag_entry.set_text("")
                return
        for item in self._custom_tags:
            if item["title"].lower() == lower:
                item["button"].set_active(True)
                self._new_tag_entry.set_text("")
                return

        hex6 = self._normalize_hex6(self._new_tag_color_hex)
        tbtn = self._create_tag_toggle_button(title, hex6, True)
        self._tags_flow.add(tbtn)
        tbtn.show_all()
        self._empty_tags_lbl.set_visible(False)
        self._custom_tags.append({"title": title, "color": hex6, "button": tbtn})
        self._new_tag_entry.set_text("")

    @staticmethod
    def _parse_iso_to_local(raw: Any) -> tuple[date, int, int] | None:
        if not raw:
            return None
        text = str(raw).strip()
        if not text:
            return None
        try:
            normalized = text.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone()
            return parsed.date(), parsed.hour, parsed.minute
        except ValueError:
            try:
                parsed_date = date.fromisoformat(text[:10])
                return parsed_date, 0, 0
            except ValueError:
                return None

    def _format_human_datetime(self, d: date | None, hour: int, minute: int) -> str:
        if d is None:
            return self._tr._("Pick date & time...")
        if self._is_german:
            wd = _WEEKDAYS_DE[d.weekday()]
            mo = _MONTHS_DE[d.month - 1]
            return f"{wd}, {d.day}. {mo} {d.year} · {hour:02d}:{minute:02d}"
        wd = _WEEKDAYS_EN[d.weekday()]
        mo = _MONTHS_EN[d.month - 1]
        return f"{wd}, {d.day} {mo} {d.year} · {hour:02d}:{minute:02d}"

    def _build_modern_datetime_picker(
        self,
        label_text: str,
        initial_iso: Any,
        default_hour: int,
        default_minute: int,
    ) -> tuple[dict[str, Any], Gtk.Box]:
        parsed = self._parse_iso_to_local(initial_iso)
        state: dict[str, Any] = {
            "date": parsed[0] if parsed is not None else None,
            "hour": parsed[1] if parsed is not None else default_hour,
            "minute": parsed[2] if parsed is not None else default_minute,
            "syncing": False,
        }

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        heading = Gtk.Label(label=label_text)
        heading.set_xalign(0.0)
        heading.get_style_context().add_class("deck-datetime-label")
        container.pack_start(heading, False, False, 0)

        control_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        trigger_btn = Gtk.MenuButton()
        trigger_btn.set_hexpand(True)
        trigger_btn.get_style_context().add_class("deck-datetime-trigger")

        trigger_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cal_icon = Gtk.Image.new_from_icon_name("x-office-calendar-symbolic", Gtk.IconSize.MENU)
        trigger_lbl = Gtk.Label()
        trigger_lbl.set_xalign(0.0)
        trigger_lbl.set_ellipsize(3)
        trigger_inner.pack_start(cal_icon, False, False, 0)
        trigger_inner.pack_start(trigger_lbl, True, True, 0)
        trigger_btn.add(trigger_inner)

        clear_inline_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        clear_inline_btn.set_relief(Gtk.ReliefStyle.NONE)
        clear_inline_btn.set_tooltip_text(self._tr._("Clear"))
        clear_inline_btn.get_style_context().add_class("deck-datetime-clear")
        clear_inline_btn.set_no_show_all(True)

        control_row.pack_start(trigger_btn, True, True, 0)
        control_row.pack_start(clear_inline_btn, False, False, 0)
        container.pack_start(control_row, False, False, 0)

        # Build modern unified popover with quick presets, single-click calendar, and time chips.
        popover = Gtk.Popover.new(trigger_btn)
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        pop_box.get_style_context().add_class("deck-datetime-popover")

        # 1. Quick Date Presets bar (Today, Tomorrow, +1 Week).
        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        preset_row.set_homogeneous(True)
        preset_specs = [
            (self._tr._("Today"), 0),
            (self._tr._("Tomorrow"), 1),
            (self._tr._("+1 Week"), 7),
        ]

        # 2. Interactive Month Calendar.
        calendar = Gtk.Calendar()

        # 3. Quick Time Chips (08:00 .. 18:00) + precision -15m / HH:MM / +15m stepper.
        time_title = Gtk.Label(label=self._tr._("Time"))
        time_title.set_xalign(0.0)
        time_title.get_style_context().add_class("deck-datetime-label")

        chips_grid = Gtk.Grid()
        chips_grid.set_row_spacing(4)
        chips_grid.set_column_spacing(4)
        chips_grid.set_column_homogeneous(True)
        chip_buttons: list[tuple[int, int, Gtk.Button]] = []

        stepper_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        minus_btn = Gtk.Button.new_with_label("-15m")
        minus_btn.get_style_context().add_class("deck-datetime-preset")

        time_entry = Gtk.Entry()
        time_entry.set_width_chars(6)
        time_entry.set_alignment(0.5)
        time_entry.set_placeholder_text("HH:MM")
        time_entry.get_style_context().add_class("deck-datetime-time-entry")

        plus_btn = Gtk.Button.new_with_label("+15m")
        plus_btn.get_style_context().add_class("deck-datetime-preset")

        stepper_row.pack_start(minus_btn, False, False, 0)
        stepper_row.pack_start(time_entry, True, True, 0)
        stepper_row.pack_start(plus_btn, False, False, 0)

        # 4. Popover Footer (Clear + Done).
        footer_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pop_clear_btn = Gtk.Button.new_with_label(self._tr._("Clear"))
        pop_done_btn = Gtk.Button.new_with_label(self._tr._("Done"))
        pop_done_btn.get_style_context().add_class("suggested-action")
        footer_row.pack_start(pop_clear_btn, False, False, 0)
        footer_row.pack_end(pop_done_btn, False, False, 0)

        def _refresh_ui() -> None:
            has_date = state["date"] is not None
            trigger_lbl.set_text(
                self._format_human_datetime(state["date"], state["hour"], state["minute"])
            )
            lbl_ctx = trigger_lbl.get_style_context()
            if has_date:
                lbl_ctx.remove_class("deck-datetime-trigger-muted")
            else:
                lbl_ctx.add_class("deck-datetime-trigger-muted")
            clear_inline_btn.set_visible(has_date)

            state["syncing"] = True
            try:
                target_d = state["date"] or date.today()
                calendar.select_month(target_d.month - 1, target_d.year)
                calendar.select_day(target_d.day)
                time_entry.set_text(f"{state['hour']:02d}:{state['minute']:02d}")
                for h_val, m_val, chip_btn in chip_buttons:
                    ctx = chip_btn.get_style_context()
                    if has_date and state["hour"] == h_val and state["minute"] == m_val:
                        ctx.add_class("deck-datetime-time-chip-active")
                    else:
                        ctx.remove_class("deck-datetime-time-chip-active")
            finally:
                state["syncing"] = False

        def _apply_date(new_d: date) -> None:
            state["date"] = new_d
            _refresh_ui()

        def _apply_time(new_h: int, new_m: int) -> None:
            if state["date"] is None:
                state["date"] = date.today()
            state["hour"] = new_h % 24
            state["minute"] = new_m % 60
            _refresh_ui()

        def _step_minutes(delta_minutes: int) -> None:
            if state["date"] is None:
                state["date"] = date.today()
            total = (state["hour"] * 60 + state["minute"] + delta_minutes) % (24 * 60)
            state["hour"] = total // 60
            state["minute"] = total % 60
            _refresh_ui()

        def _clear_value(*_args) -> None:
            state["date"] = None
            state["hour"] = default_hour
            state["minute"] = default_minute
            _refresh_ui()
            popover.popdown()

        def _on_calendar_day_selected(_cal: Gtk.Calendar) -> None:
            if state["syncing"]:
                return
            y, m, d = calendar.get_date()
            _apply_date(date(y, m + 1, d))

        def _on_calendar_double_click(_cal: Gtk.Calendar) -> None:
            _on_calendar_day_selected(_cal)
            popover.popdown()

        def _on_time_entry_commit(*_args) -> None:
            if state["syncing"]:
                return
            match = re.match(r"^\s*(\d{1,2})\s*[:.,]?\s*(\d{2})\s*$", time_entry.get_text())
            if match:
                hh = min(23, max(0, int(match.group(1))))
                mm = min(59, max(0, int(match.group(2))))
                _apply_time(hh, mm)

        for preset_lbl, offset_days in preset_specs:
            p_btn = Gtk.Button.new_with_label(preset_lbl)
            p_btn.get_style_context().add_class("deck-datetime-preset")
            p_btn.connect("clicked", lambda _b, d_off=offset_days: _apply_date(date.today() + timedelta(days=d_off)))
            preset_row.pack_start(p_btn, True, True, 0)

        for idx, (h_val, m_val) in enumerate(_TIME_PRESETS):
            chip = Gtk.Button.new_with_label(f"{h_val:02d}:{m_val:02d}")
            chip.get_style_context().add_class("deck-datetime-time-chip")
            chip.connect("clicked", lambda _b, hh=h_val, mm=m_val: _apply_time(hh, mm))
            chips_grid.attach(chip, idx % 3, idx // 3, 1, 1)
            chip_buttons.append((h_val, m_val, chip))

        calendar.connect("day-selected", _on_calendar_day_selected)
        calendar.connect("day-selected-double-click", _on_calendar_double_click)
        minus_btn.connect("clicked", lambda *_: _step_minutes(-15))
        plus_btn.connect("clicked", lambda *_: _step_minutes(15))
        time_entry.connect("activate", _on_time_entry_commit)
        time_entry.connect("focus-out-event", lambda *_: _on_time_entry_commit() or False)
        clear_inline_btn.connect("clicked", _clear_value)
        pop_clear_btn.connect("clicked", _clear_value)
        pop_done_btn.connect("clicked", lambda *_: (_on_time_entry_commit(), popover.popdown()))
        trigger_btn.connect("clicked", lambda *_: _refresh_ui())

        pop_box.pack_start(preset_row, False, False, 0)
        pop_box.pack_start(calendar, False, False, 0)
        pop_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        pop_box.pack_start(time_title, False, False, 0)
        pop_box.pack_start(chips_grid, False, False, 0)
        pop_box.pack_start(stepper_row, False, False, 0)
        pop_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        pop_box.pack_start(footer_row, False, False, 0)

        popover.add(pop_box)
        pop_box.show_all()
        trigger_btn.set_popover(popover)

        _refresh_ui()
        return state, container

    @staticmethod
    def _compose_utc_iso(state: dict[str, Any]) -> str | None:
        selected_date = state.get("date")
        if not isinstance(selected_date, date):
            return None
        local_tz = datetime.now().astimezone().tzinfo or timezone.utc
        local_dt = datetime.combine(
            selected_date,
            time(int(state.get("hour", 0)), int(state.get("minute", 0))),
            tzinfo=local_tz,
        )
        return local_dt.astimezone(timezone.utc).isoformat()

    def _on_switch_page(self, _notebook: Gtk.Notebook, _page: Gtk.Widget, page_num: int) -> None:
        if page_num == 0:
            if self._webview is not None:
                self._push_markdown_to_webview()
            else:
                self._refresh_fallback_preview()
        elif page_num == 1:
            buf = self._desc_view.get_buffer()
            current_buf = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
            if current_buf != self._markdown_text:
                self._syncing_desc = True
                try:
                    buf.set_text(self._markdown_text)
                finally:
                    self._syncing_desc = False

    def get_card_payload(self) -> dict[str, Any]:
        if self._notebook.get_current_page() == 1 or self._webview is None:
            buf = self._desc_view.get_buffer()
            description = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        else:
            description = self._markdown_text
        selected_label_ids = [
            lid for lid, _title, btn in self._existing_tag_buttons if btn.get_active()
        ]
        new_labels = [
            {
                "title": item["title"],
                "color": item["color"],
                "selected": bool(item["button"].get_active()),
            }
            for item in self._custom_tags
        ]
        return {
            "title": self._title_entry.get_text().strip(),
            "description": description.strip(),
            "startdate": self._compose_utc_iso(self._start_state),
            "duedate": self._compose_utc_iso(self._due_state),
            "label_ids": selected_label_ids,
            "new_labels": new_labels,
        }
