"""Built-in lightweight Markdown-to-Pango renderer (zero WebKitGTK RAM overhead)."""

from __future__ import annotations

import re
from typing import Any

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib

from clockenstein_ng.deck_kanban.plugins.base import DeckPlugin, PluginMetadata

BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")
STRIKE_RE = re.compile(r"~~([^~\n]+?)~~")
CODE_RE = re.compile(r"`([^`\n]+)`")
LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+|mailto:[^)\s]+)\)")


class MarkdownPangoPlugin(DeckPlugin):
    """Converts official Nextcloud Deck Markdown syntax into safe, escaped Pango markup."""

    metadata = PluginMetadata(
        plugin_id="markdown_preview",
        name="Pango Markdown Renderer",
        version="1.1.0",
        author="Deck Kanban Core",
        hooks=("on_card_render", "on_card_detail_open"),
    )

    def on_card_detail_open(self, markdown: str) -> str:
        return self.to_pango(markdown)

    def on_card_render(self, card: dict[str, Any], container: Any) -> None:
        description = str(card.get("description", "")).strip()
        if not description:
            return
        from gi.repository import Gtk, Pango

        lbl = Gtk.Label()
        lbl.set_xalign(0.0)
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl.set_width_chars(1)
        lbl.set_max_width_chars(24)
        lbl.set_markup(self.to_pango(description))
        container.pack_start(lbl, False, False, 0)

    @classmethod
    def _format_inline(cls, text: str) -> str:
        escaped = GLib.markup_escape_text(text)
        formatted = CODE_RE.sub(r"<tt>\1</tt>", escaped)
        formatted = BOLD_RE.sub(r"<b>\1</b>", formatted)
        formatted = STRIKE_RE.sub(r"<s>\1</s>", formatted)
        formatted = ITALIC_RE.sub(r"<i>\1</i>", formatted)
        formatted = LINK_RE.sub(r'<a href="\2">\1</a>', formatted)
        return formatted

    @classmethod
    def to_pango(cls, markdown: str) -> str:
        """Escape untrusted text first, then apply safe Pango tags for Nextcloud Deck Markdown."""
        out_lines: list[str] = []
        in_code_block = False
        for raw_line in markdown.replace("\r\n", "\n").splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block:
                out_lines.append(f"<tt>{GLib.markup_escape_text(raw_line)}</tt>")
                continue
            if re.match(r"^(?:---+|\*\*\*+|___+)$", stripped):
                out_lines.append("────────")
                continue
            h_match = re.match(r"^(#{1,6})\s+(.*)$", stripped)
            if h_match:
                out_lines.append(f"<b>{cls._format_inline(h_match.group(2))}</b>")
                continue
            task_match = re.match(r"^[-*+]\s+\[([ xX])\]\s*(.*)$", stripped)
            if task_match:
                checked = task_match.group(1).lower() == "x"
                box = "☑" if checked else "☐"
                content = cls._format_inline(task_match.group(2))
                out_lines.append(f"{box} <s>{content}</s>" if checked else f"{box} {content}")
                continue
            if re.match(r"^[-*+]\s+", stripped):
                bullet_body = re.sub(r"^[-*+]\s+", "", stripped)
                out_lines.append(f"• {cls._format_inline(bullet_body)}")
                continue
            if stripped.startswith(">"):
                q_body = re.sub(r"^>\s?", "", stripped)
                out_lines.append(f"│ <i>{cls._format_inline(q_body)}</i>")
                continue
            out_lines.append(cls._format_inline(raw_line))
        return "\n".join(out_lines)


def create_plugin(app: Any) -> DeckPlugin:
    return MarkdownPangoPlugin(app)
