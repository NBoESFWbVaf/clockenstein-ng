"""Abstract window contract decoupling backend logic from GTK3/GTK4 widgets."""

from __future__ import annotations

from abc import ABC, abstractmethod


class BaseMainWindow(ABC):
    """Interface implemented by both the GTK3 primary UI and GTK4 adapter."""

    @abstractmethod
    def present_window(self, timestamp: int = 0) -> None:
        """Show and focus the main Kanban window in the foreground."""

    @abstractmethod
    def hide_window(self) -> None:
        """Hide the window without terminating the resident D-Bus service."""

    @abstractmethod
    def is_visible_window(self) -> bool:
        """Return True if the Kanban window is currently mapped and visible."""

    @abstractmethod
    def is_active_window(self) -> bool:
        """Return True if the Kanban window currently holds top-level focus."""

    @abstractmethod
    def apply_system_theme(self, is_dark: bool, theme_name: str) -> None:
        """Adapt GTK settings and CSS accents to the active Mint-Y mode."""
