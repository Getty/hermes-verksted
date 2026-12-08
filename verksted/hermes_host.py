"""The tool handler's view of Hermes. Every Hermes import is inside a method, so importing the
plugin stays cheap and the tool tests run against a fake host without Hermes.

Interfaces read at Hermes ad2b705 and re-checked at v0.23.6 = a6d60eda (k12; docs/hermes-interfaces.md
§0, §4); line numbers are v0.23.6's:

- dispatch kwargs ``session_id``/``task_id``/``user_task`` (``tools.calls._execute_tool``, :238);
- ``gateway.session_context.get_session_env`` — ``HERMES_SESSION_KEY`` is the stable route key
  of the calling session (canonical local sessions: built from the session id as chat id),
  ``HERMES_SESSION_CHAT_ID`` the canonical session id;
- ``ctx.profile_name`` and ``hermes_constants.get_hermes_home()`` (both follow a context-local
  home override, so a multiplexed profile's turn sees its own home);
- ``hermes_cli.plugin_events.broadcast_plugin_event`` (doorbell, C15);
- ``tools.context.is_interrupted`` (C18; moved from ``tools.interrupt`` in v0.23.6, Hermes 9c5fe135c6,
  the old name only through the compat finder; not on the public plugin list, the lint warns);
- ``ctx.get_config`` — the calling profile's ``plugins.entries.verksted.settings.<key>`` from the
  ``config.yaml`` under ``get_hermes_home()`` (hermes_cli/plugins_context.py:75), declared in
  ``plugin.yaml`` ``config_schema`` (card k5);
- ``hermes_constants.PROFILE_ID_RE`` / ``get_default_hermes_root`` / ``named_profile_is_live``
  (:316-447): a profile's home, the way ``hermes_cli.profiles.get_profile_dir`` and
  ``profile_exists`` resolve it (:442-457; that module is not public);
- ``hermes_constants.is_wsl`` / ``translate_cwd_for_wsl_backend`` (:1354, :1388; card k6);
- hooks ``on_session_prompt`` / ``on_session_prompt_settled`` (card k14; hermes_cli/plugins.py:155-159,
  gateway/session_prompt_hooks.py, Hermes 06296e269e): kwargs ``session_id``, ``kind``, ``prompt_id``,
  ``execution_generation``, then ``params`` (force-redacted) or ``reason``; called off-thread, one at a
  time, in the owning profile's scope, return value ignored.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any, Optional

from . import paths as vpaths
from .config import SETTING_KEYS
from .store import PLUGIN_NAME, Store

logger = logging.getLogger(__name__)


class HermesHost:
    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx

    def caller(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        from gateway.session_context import get_session_env
        from hermes_constants import get_hermes_home
        session_id = kwargs.get("session_id") or get_session_env("HERMES_SESSION_ID")
        return {
            "session_id": str(session_id or ""),
            "session_key": get_session_env("HERMES_SESSION_KEY"),
            "chat_id": get_session_env("HERMES_SESSION_CHAT_ID"),
            "source": get_session_env("HERMES_SESSION_SOURCE") or get_session_env("HERMES_SESSION_PLATFORM"),
            "profile": self._ctx.profile_name,
            "profile_home": str(get_hermes_home().resolve()),
            "backend_platform": sys.platform,
        }

    def store(self) -> Store:
        return Store.for_active_profile()

    def settings(self) -> dict[str, Any]:
        """The calling profile's plugin settings; raw, ``config.read_settings`` validates them."""
        return {key: self._ctx.get_config(key, None) for key in SETTING_KEYS}

    def profile_home(self, name: str) -> Optional[str]:
        """The home of profile ``name`` next to the calling profile, or None when it is not a live
        profile there."""
        from hermes_constants import PROFILE_ID_RE, get_default_hermes_root, get_hermes_home, named_profile_is_live
        if not isinstance(name, str) or not PROFILE_ID_RE.fullmatch(name):
            return None
        root = get_default_hermes_root(home=get_hermes_home())
        if name == "default":
            return str(root.resolve())
        home = root / "profiles" / name
        return str(home.resolve()) if named_profile_is_live(home) else None

    def backend(self) -> vpaths.Backend:
        """This process's path space; on WSL with Hermes' own Windows-path translation."""
        wsl = None
        if sys.platform.startswith("linux"):
            from hermes_constants import is_wsl, translate_cwd_for_wsl_backend
            if is_wsl():
                wsl = vpaths.Wsl(translate=translate_cwd_for_wsl_backend,
                                 distro=os.environ.get("WSL_DISTRO_NAME", ""))
        return vpaths.Backend(wsl=wsl)

    def ring(self) -> None:
        """Tell connected windows that work is waiting; the payload carries no run data."""
        try:
            from hermes_cli.plugin_events import broadcast_plugin_event
            broadcast_plugin_event(PLUGIN_NAME, "work", {})
        except Exception:  # the run is stored; windows also poll on load, reconnect and a timer
            logger.warning("verksted: doorbell failed", exc_info=True)

    def is_interrupted(self) -> bool:
        from tools.context import is_interrupted
        return bool(is_interrupted())

    def yield_requested(self) -> bool:
        """A mid-turn user message: ``redirect()`` asks the tool worker threads to yield
        (agent/interrupt_control.py:323-359). Taken like ``process_registry.wait`` does
        (terminal_backends/process_registry.py:1640-1669), also for a deadline worker acting for the tool thread."""
        import threading

        from tools.context import acting_for_tid, consume_yield
        return bool(consume_yield(threading.current_thread().ident) or consume_yield(acting_for_tid.get()))

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def monotonic(self) -> float:
        return time.monotonic()

    def now(self) -> float:
        return time.time()

    def on_session_prompt(self, session_id: str = "", kind: str = "", prompt_id: str = "",
                          execution_generation: Any = None, params: Any = None, **_: Any) -> None:
        """A session of this profile opened a prompt a person answers. Recorded only when the session
        is the child of a running Verksted run; observed, never answered (invariant 9)."""
        try:
            Store.for_active_profile().prompt_opened(session_id, prompt_id, kind, execution_generation, params)
        except Exception:
            logger.warning("verksted: could not record the prompt %s of session %s", prompt_id, session_id,
                           exc_info=True)

    def on_session_prompt_settled(self, session_id: str = "", kind: str = "", prompt_id: str = "",
                                  reason: str = "", **_: Any) -> None:
        """That prompt stopped being open; ``reason`` ``timeout`` = a Rückfrage expired unanswered."""
        try:
            Store.for_active_profile().prompt_settled(session_id, prompt_id, reason)
        except Exception:
            logger.warning("verksted: could not record the end of prompt %s of session %s", prompt_id, session_id,
                           exc_info=True)

    def on_post_compaction(self, session_id: str = "", old_session_id: str = "", **_: Any) -> None:
        """A compaction rotated ``old_session_id`` to ``session_id``; keep parent binding and
        recursion guard on the rotated id."""
        if not old_session_id or not session_id:
            return
        try:
            Store.for_active_profile().add_session_alias(old_session_id, session_id)
        except Exception:
            logger.warning("verksted: could not record compaction %s -> %s", old_session_id, session_id,
                           exc_info=True)
