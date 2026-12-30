"""Built-in plugin enforcing soft Work-In-Progress (WIP) limits on Kanban stacks."""

from __future__ import annotations

from typing import Any

from clockenstein_ng.deck_kanban.plugins.base import DeckPlugin, PluginMetadata


class WipLimitsPlugin(DeckPlugin):
    """Highlights stacks exceeding the configured card limit."""

    metadata = PluginMetadata(
        plugin_id="wip_limits",
        name="Stack WIP Limits",
        version="1.0.0",
        author="Deck Kanban Core",
        hooks=("on_stack_render",),
    )

    def __init__(self, app: Any) -> None:
        super().__init__(app)

    def on_stack_render(self, stack: dict[str, Any], card_count: int, header_widget: Any) -> None:
        limit = int(stack.get("wipLimit") or 0)
        if limit <= 0 or card_count <= limit:
            return

        from gi.repository import Gtk

        warning = Gtk.Label(label=f"WIP {card_count}/{limit}")
        warning.get_style_context().add_class("deck-wip-warning")
        header_widget.pack_end(warning, False, False, 0)


def create_plugin(app: Any) -> DeckPlugin:
    return WipLimitsPlugin(app)
