"""Stand-in for the hermes-claude-code-sessions plugin: the toolset name `claude_code_sessions` is what Verksted
guards (card k15). The tool does nothing."""
import json


def _probe(args, **kwargs):
    return json.dumps({"ok": True})


SCHEMA = {"name": "ccs_probe", "description": "Harness stand-in; does nothing.",
          "parameters": {"type": "object", "properties": {}}}


def register(ctx):
    ctx.register_tool(name="ccs_probe", toolset="claude_code_sessions", schema=SCHEMA, handler=_probe)
