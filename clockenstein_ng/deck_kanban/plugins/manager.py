"""Dynamic plugin loader and fault-isolated hook dispatcher."""

from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import stat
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

    @staticmethod
    def _is_owned_by_current_user(st: os.stat_result) -> bool:
        if not hasattr(os, "getuid"):
            return True
        return st.st_uid == os.getuid()

    @staticmethod
    def _has_unsafe_write_bits(st: os.stat_result) -> bool:
        return bool(st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))

    def _validate_user_plugin_dir(self) -> Path | None:
        """Verify that the user plugin directory is not a symlink, owned by current user, and not group/world-writable."""
        if not self._user_dir.exists():
            return None
        try:
            dir_lstat = os.lstat(self._user_dir)
        except OSError as exc:
            LOG.warning("Skipping user plugins: cannot stat %s (%s)", self._user_dir, exc)
            return None
        if stat.S_ISLNK(dir_lstat.st_mode) or not stat.S_ISDIR(dir_lstat.st_mode):
            LOG.warning("Skipping user plugins: %s must be a real directory (not a symlink)", self._user_dir)
            return None
        if not self._is_owned_by_current_user(dir_lstat):
            LOG.warning("Skipping user plugins: %s is not owned by the current user", self._user_dir)
            return None
        if self._has_unsafe_write_bits(dir_lstat):
            LOG.warning(
                "Skipping user plugins: %s is group- or world-writable (run: chmod 700 %s)",
                self._user_dir,
                self._user_dir,
            )
            return None
        try:
            return self._user_dir.resolve(strict=True)
        except OSError as exc:
            LOG.warning("Skipping user plugins: cannot resolve %s (%s)", self._user_dir, exc)
            return None

    def _validate_external_file(self, py_file: Path, resolved_dir: Path) -> Path | None:
        """Ensure an external plugin file stays inside resolved_dir, is a regular file, owned by current user, and not group/world-writable."""
        try:
            entry_lstat = os.lstat(py_file)
        except OSError as exc:
            LOG.warning("Skipping user plugin %s: cannot stat entry (%s)", py_file, exc)
            return None
        if not self._is_owned_by_current_user(entry_lstat):
            LOG.warning("Skipping user plugin %s: entry is not owned by the current user", py_file)
            return None
        try:
            resolved_file = py_file.resolve(strict=True)
        except OSError as exc:
            LOG.warning("Skipping user plugin %s: cannot resolve path (%s)", py_file, exc)
            return None
        if not resolved_file.is_relative_to(resolved_dir):
            LOG.warning(
                "Skipping user plugin %s: resolved path %s escapes plugin directory",
                py_file,
                resolved_file,
            )
            return None
        try:
            target_stat = os.stat(resolved_file)
        except OSError as exc:
            LOG.warning("Skipping user plugin %s: cannot stat target (%s)", py_file, exc)
            return None
        if not stat.S_ISREG(target_stat.st_mode):
            LOG.warning("Skipping user plugin %s: target is not a regular file", py_file)
            return None
        if not self._is_owned_by_current_user(target_stat):
            LOG.warning("Skipping user plugin %s: target is not owned by the current user", py_file)
            return None
        if self._has_unsafe_write_bits(target_stat):
            LOG.warning(
                "Skipping user plugin %s: file is group- or world-writable (run: chmod 600 %s)",
                py_file,
                resolved_file,
            )
            return None
        return resolved_file

    def load_all(self) -> None:
        """Load built-in plugins and safely scan user plugins/*.py."""
        for module_path in BUILTIN_PLUGIN_MODULES:
            self._load_builtin(module_path)

        resolved_dir = self._validate_user_plugin_dir()
        if resolved_dir is not None:
            for py_file in sorted(resolved_dir.glob("*.py")):
                if not py_file.name.startswith("_"):
                    self._load_external_file(py_file, resolved_dir)

    def _load_builtin(self, module_path: str) -> None:
        try:
            module = importlib.import_module(module_path)
            self._register_module(module)
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Failed loading built-in plugin %s: %s", module_path, exc)

    def _load_external_file(self, py_file: Path, resolved_dir: Path | None = None) -> None:
        try:
            base_dir = resolved_dir if resolved_dir is not None else self._validate_user_plugin_dir()
            if base_dir is None:
                return
            safe_file = self._validate_external_file(py_file, base_dir)
            if safe_file is None:
                return
            module_name = f"clockenstein_user_plugin_{safe_file.stem}"
            spec = importlib.util.spec_from_file_location(module_name, safe_file)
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
