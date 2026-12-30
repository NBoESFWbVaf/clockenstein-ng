"""Dynamic plugin loader and fault-isolated hook dispatcher."""

from __future__ import annotations

import importlib
import importlib.util
import logging
from pathlib import Path
from typing import Any

from clockenstein_ng.deck_kanban.plugins.base import DeckPlugin

LOG = logging.getLogger("deck_kanban.plugins")

BUILTIN_PLUGIN_MODULES = (
    "clockenstein_ng.deck_kanban.plugins.builtin.due_date_notifier",
    "clockenstein_ng.deck_kanban.plugins.builtin.markdown_preview",
    "clockenstein_ng.deck_kanban.plugins.builtin.wip_limits",
)


class PluginManager:
    """Discovers built-in and user plugins and dispatches lifecycle hooks safely."""

    def __init__(self, user_plugin_dir: Path, app: Any) -> None:
        self._user_dir = user_plugin_dir
        self._app = app
        self._plugins: dict[str, DeckPlugin] = {}
        self._enabled_ids: set[str] = set()

    def load_all(self) -> None:
        """Load built-in plugins and scan ~/.local/share/deck-kanban/plugins/*.py."""
        for module_path in BUILTIN_PLUGIN_MODULES:
            self._load_builtin(module_path)

        if self._user_dir.exists():
            for py_file in sorted(self._user_dir.glob("*.py")):
                if not py_file.name.startswith("_"):
                    self._load_external_file(py_file)

    def _load_builtin(self, module_path: str) -> None:
        try:
            module = importlib.import_module(module_path)
            self._register_module(module)
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Failed loading built-in plugin %s: %s", module_path, exc)

    def _load_external_file(self, py_file: Path) -> None:
        try:
            spec = importlib.util.spec_from_file_location(py_file.stem, py_file)
            if spec is None or spec.loader is None:
                return
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self._register_module(module)
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Failed loading user plugin %s: %s", py_file, exc)

    def _register_module(self, module: Any) -> None:
        factory = getattr(module, "create_plugin", None)
        if not callable(factory):
            return
        instance: DeckPlugin = factory(self._app)
        pid = instance.metadata.plugin_id
        self._plugins[pid] = instance
        self._enabled_ids.add(pid)
        instance.on_load()
        LOG.info("Activated plugin %s v%s", pid, instance.metadata.version)

    def set_enabled(self, plugin_id: str, enabled: bool) -> None:
        """Toggle a plugin at runtime without restarting the GTK application."""
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            return
        if enabled and plugin_id not in self._enabled_ids:
            self._enabled_ids.add(plugin_id)
            plugin.on_load()
        elif not enabled and plugin_id in self._enabled_ids:
            self._enabled_ids.remove(plugin_id)
            plugin.on_unload()

    def dispatch(self, hook_name: str, **kwargs: Any) -> list[Any]:
        """Execute a named hook across all enabled plugins with error isolation."""
        results: list[Any] = []
        for pid in tuple(self._enabled_ids):
            plugin = self._plugins.get(pid)
            if plugin is None or hook_name not in plugin.metadata.hooks:
                continue
            handler = getattr(plugin, hook_name, None)
            if not callable(handler):
                continue
            try:
                res = handler(**kwargs)
                if res is not None:
                    results.append(res)
            except Exception as exc:  # noqa: BLE001
                LOG.error("Plugin %s raised in %s: %s", pid, hook_name, exc)
        return results

    def unload_all(self) -> None:
        """Cleanly unload all active plugins on application exit."""
        for pid in list(self._enabled_ids):
            self.set_enabled(pid, False)
