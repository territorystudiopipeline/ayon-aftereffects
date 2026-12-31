"""Studio additions to the After Effects integration, driven by the environment.

Studio packages (for example rez packages resolved into the After Effects
launch) add themselves without changing this addon:

``TS_AYON_AE_TOOLS``
    Panel buttons, ``os.pathsep`` separated (as rez joins appended values),
    each ``Label=package.module.function``: the last dotted part is the
    function, e.g.
    ``Render Queue...=ts_ae_comp_to_render_queue.integrations.ayon.launch.show``.
    (No ``module:function``: ``:`` is the separator on Linux and macOS.)
    They show in the panel's "Studio Tools" group; a click imports the module
    and calls the function on the main thread.

``TS_AYON_CREATE_PATHS``
    Creator plugin folders (``os.pathsep`` separated), registered when the
    host is installed. Publish plugins don't need this: pyblish already reads
    ``PYBLISHPLUGINPATH``.

``TS_AYON_AE_ON_WORKFILE``
    Functions to call after a work file is opened or saved, ``os.pathsep``
    separated, each ``package.module.function``, e.g.
    ``ts_ae_project_tools.integrations.ayon.launch.offer_setup``. They run on
    the main thread, in order; one that fails is logged and the rest still
    run.

Nothing here runs when none of these variables is set.
"""
from __future__ import annotations

import importlib
import logging
import os
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)

TOOLS_ENV = "TS_AYON_AE_TOOLS"
CREATE_PATHS_ENV = "TS_AYON_CREATE_PATHS"
WORKFILE_HOOKS_ENV = "TS_AYON_AE_ON_WORKFILE"

_FUNCTION_RE = re.compile(r"^\s*(?P<module>\w+(?:\.\w+)*)\.(?P<function>\w+)\s*$")
_ENTRY_RE = re.compile(
    r"^\s*(?P<label>[^=]+?)\s*=\s*(?P<module>\w+(?:\.\w+)*)\.(?P<function>\w+)\s*$"
)


@dataclass(frozen=True)
class StudioTool:
    tool_id: str
    label: str
    module: str
    function: str


def _split(value: str | None) -> list[str]:
    return [part for part in (value or "").split(os.pathsep) if part.strip()]


def parse_tools(value: str | None) -> list[StudioTool]:
    """Studio tools from the ``TS_AYON_AE_TOOLS`` value, in order.

    Entries that don't parse are logged and skipped; duplicate labels keep
    the first entry (the same package resolved twice).
    """
    tools = []
    seen = set()
    for entry in _split(value):
        match = _ENTRY_RE.match(entry)
        if not match:
            log.warning("Ignoring %s entry %r: expected Label=package.module.function",
                        TOOLS_ENV, entry)
            continue
        label = match.group("label")
        if label in seen:
            continue
        seen.add(label)
        tools.append(StudioTool(
            tool_id="tool{}".format(len(tools)),
            label=label,
            module=match.group("module"),
            function=match.group("function"),
        ))
    return tools


def get_tools() -> list[StudioTool]:
    return parse_tools(os.environ.get(TOOLS_ENV))


def tools_for_panel() -> list[dict]:
    """Plain data for the panel: [{"id", "label"}]."""
    return [{"id": tool.tool_id, "label": tool.label} for tool in get_tools()]


def run_tool(tool_id: str):
    """Import a studio tool's module and call its function (main thread)."""
    for tool in get_tools():
        if tool.tool_id == tool_id:
            module = importlib.import_module(tool.module)
            return getattr(module, tool.function)()
    raise ValueError("Unknown studio tool: {}".format(tool_id))


def create_plugin_paths() -> list[str]:
    """Existing folders listed in ``TS_AYON_CREATE_PATHS``."""
    paths = []
    for path in _split(os.environ.get(CREATE_PATHS_ENV)):
        if os.path.isdir(path):
            paths.append(path)
        else:
            log.warning("%s lists a missing folder: %s", CREATE_PATHS_ENV, path)
    return paths


def register_plugin_paths(register_creator_plugin_path) -> list[str]:
    """Register the studio creator folders. Returns the registered paths."""
    paths = create_plugin_paths()
    for path in paths:
        register_creator_plugin_path(path)
        log.info("Registered studio creator plugins: %s", path)
    return paths


def workfile_hooks(value: str | None = None) -> list[tuple[str, str]]:
    """``(module, function)`` for each ``TS_AYON_AE_ON_WORKFILE`` entry.

    Entries that don't parse are logged and skipped; repeats keep the first.
    """
    if value is None:
        value = os.environ.get(WORKFILE_HOOKS_ENV)
    hooks = []
    for entry in _split(value):
        match = _FUNCTION_RE.match(entry)
        if not match:
            log.warning("Ignoring %s entry %r: expected package.module.function",
                        WORKFILE_HOOKS_ENV, entry)
            continue
        hook = (match.group("module"), match.group("function"))
        if hook not in hooks:
            hooks.append(hook)
    return hooks


def run_workfile_hooks():
    """Call the ``TS_AYON_AE_ON_WORKFILE`` functions (work file opened or saved).

    Never raises: a failing hook mustn't get in the way of opening or saving.
    """
    for module_name, function in workfile_hooks():
        try:
            module = importlib.import_module(module_name)
            getattr(module, function)()
        except Exception:
            log.exception("Work file hook %s.%s failed", module_name, function)
