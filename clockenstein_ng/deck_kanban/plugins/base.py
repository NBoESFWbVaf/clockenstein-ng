"""Plugin base contract for extending Deck Kanban without core modifications."""

from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class PluginMetadata:
    """Declarative metadata exposed by every plugin module."""

    plugin_id: str
    name: str
    version: str
    author: str
    hooks: tuple[str, ...]


class DeckPlugin(ABC):
    """Base class for built-in and user-installed Deck Kanban plugins.

    Subclasses only implement the hook methods listed in ``metadata.hooks``.
    All hook invocations are isolated by ``PluginManager`` so unhandled exceptions
    never destabilize the GTK main loop.
    """

    metadata: PluginMetadata

    def __init__(self, app: Any) -> None:
        self.app = app

    def on_load(self) -> None:
        """Called once when the plugin is activated."""

    def on_unload(self) -> None:
        """Called during graceful shutdown or live plugin deactivation."""

    def on_toolbar_build(self, header: Any) -> None:
        """Optional hook to attach custom buttons to the GTK HeaderBar."""

    def on_stack_render(self, stack: dict[str, Any], card_count: int, header_widget: Any) -> None:
        """Optional hook invoked when each Kanban column header is rendered."""

    def on_card_render(self, card: dict[str, Any], container: Any) -> None:
        """Optional hook invoked when each card row is built."""

    def on_card_detail_open(self, markdown: str) -> str | None:
        """Optional hook transforming card Markdown into Pango markup."""
        return None

    def on_card_moved(
        self,
        board_id: int,
        card_id: int,
        source_stack_id: int,
        target_stack_id: int,
    ) -> None:
        """Optional hook invoked whenever a card changes stack."""

    def on_sync_complete(self, board_id: int, stacks: list[dict[str, Any]]) -> None:
        """Optional hook fired after every successful Nextcloud Deck sync."""
