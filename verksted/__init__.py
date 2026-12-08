"""Verksted agent plugin: registers the ``verksted`` tool.

Hermes imports this package as ``hermes_plugins.verksted`` and calls ``register(ctx)`` once per
profile. Import stays cheap: Hermes modules are imported only when a handler runs.
"""

from __future__ import annotations


def register(ctx) -> None:
    from .hermes_host import HermesHost
    from .tool import DESCRIPTION, SCHEMA, TOOL_NAME, TOOLSET, make_handler

    host = HermesHost(ctx)
    ctx.register_tool(
        name=TOOL_NAME,
        toolset=TOOLSET,
        schema=SCHEMA,
        handler=make_handler(host),
        description=DESCRIPTION,
        emoji="🛠",
    )
    # A compaction can rotate a child's session id; the recursion guard follows the rotation.
    ctx.register_hook("post_compaction", host.on_post_compaction)
    # A child's Rückfrage or Freigabe, seen on the agent side also with no window following the run
    # (card k14): ``verksted wait`` returns at once, and a question that expired is reported.
    ctx.register_hook("on_session_prompt", host.on_session_prompt)
    ctx.register_hook("on_session_prompt_settled", host.on_session_prompt_settled)
    _register_skill(ctx)


def _register_skill(ctx) -> None:
    """The bundled Hermes skill skills/verksted/SKILL.md, served as ``verksted:verksted``.

    A native plugin's skills/ directory is not discovered at Hermes ad2b705 nor at v0.23.6 (there
    only portable plugin.json packages get it, plugins_loader.py:786-801); only
    ``ctx.register_skill`` (hermes_cli/plugins_content.py:32) lists it. A broken or missing SKILL.md
    is logged and costs the tool nothing: the tool stays registered without its guidance.
    """
    import logging
    from pathlib import Path

    try:
        from ruamel.yaml import YAML  # a Hermes core dependency, like config.py's

        skill_md = Path(__file__).parent / "skills" / "verksted" / "SKILL.md"
        frontmatter = YAML(typ="safe", pure=True).load(skill_md.read_text(encoding="utf-8").split("---", 2)[1])
        ctx.register_skill("verksted", skill_md, frontmatter["description"], frontmatter)
    except Exception:
        logging.getLogger(__name__).warning("verksted: the bundled skill was not registered", exc_info=True)
