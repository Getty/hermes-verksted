"""Runs inside a real Hermes (the pinned checkout) with a throwaway HERMES_HOME; driven by
test_hermes_contract.py. Writes one JSON object to the file named by argv[2] (importing
tui_gateway takes stdout over for its JSON-RPC channel). Not a test module itself."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

home = Path(os.environ["HERMES_HOME"]).resolve()
assert ".dev/test-homes/" in str(home), f"refusing to run against {home}"
workspace = sys.argv[1]
result_file = Path(sys.argv[2])
extra = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}  # k5: folders for the settings checks
out: dict = {"home": str(home)}

import model_tools  # noqa: E402  (loads the plugin system like an agent process does)
from hermes_cli.plugins import get_plugin_manager  # noqa: E402
from tools.registry import registry  # noqa: E402

manager = get_plugin_manager()
loaded = manager._plugins.get("verksted")
out["plugin"] = {"found": loaded is not None, "enabled": getattr(loaded, "enabled", None),
                 "error": str(getattr(loaded, "error", None) or "") or None}
entry = registry.get_entry("verksted", scope=manager.scope_key)
out["entry"] = entry and {"toolset": entry.toolset, "is_async": entry.is_async,
                          "schema_name": entry.schema.get("name")}

frames: list = []


class Transport:
    def write(self, frame):
        frames.append(frame if isinstance(frame, dict) else json.loads(frame))
        return True


from tui_gateway import server as tui_server  # noqa: E402

tui_server.register_live_transport(Transport())

from gateway.session_context import clear_session_vars, set_session_vars  # noqa: E402

# What a canonical local turn binds for the primary profile (gateway/run.py _set_session_env).
tokens = set_session_vars(session_key="agent:main:local:dm:parent", session_id="parent-sid", source="desktop",
                          profile="", cwd=workspace)
try:
    def call(args, **kw):
        raw = model_tools.handle_function_call("verksted", args, task_id="task-1", session_id="parent-sid",
                                               tool_call_id="tc-1", user_task="contract", **kw)
        return json.loads(raw)

    out["forged"] = call({"action": "run", "folder": workspace, "task": "x", "session_id": "FORGED"})
    # Defense in depth: past the dispatcher's closed-schema gate, straight into the handler.
    from tools.registry import registry  # noqa: E402
    out["forged_direct"] = json.loads(registry.get_entry("verksted").handler(
        {"action": "run", "folder": workspace, "task": "x", "session_id": "FORGED", "wait_seconds": 0},
        task_id="task-1", session_id="parent-sid"))
    out["run"] = call({"action": "run", "folder": workspace, "task": "Say hello", "wait_seconds": 0})
    out["status"] = call({"action": "status", "handle": out["run"].get("handle")})
    out["busy"] = call({"action": "run", "folder": workspace, "task": "again", "wait_seconds": 0})
    # k5: plugin settings through ctx.get_config, a profile switch resolved with hermes_constants.
    if extra.get("switched"):
        out["switched"] = call({"action": "run", "folder": extra["switched"], "task": "Research", "wait_seconds": 0})
    if extra.get("outside"):
        out["outside"] = call({"action": "run", "folder": extra["outside"], "task": "x", "wait_seconds": 0})
    # With the default tools.tool_search.enabled: auto a plugin tool is deferred: the model reaches it
    # through the bridge, which must keep the caller's ids (the parent binding).
    from tools.tool_search import is_deferrable_tool_name, load_config_readonly  # noqa: E402
    out["deferrable"] = is_deferrable_tool_name("verksted", load_config_readonly().effective_defer_tools)
    out["searched"] = json.loads(model_tools.handle_function_call(
        "tool_search", {"queries": ["verksted workspace folder"]}, task_id="task-1", session_id="parent-sid"))
    out["bridged"] = json.loads(model_tools.handle_function_call(
        "tool_call", {"calls": [{"name": "verksted", "arguments": {"action": "status",
                                                                    "handle": out["run"].get("handle")}}]},
        task_id="task-1", session_id="parent-sid", tool_call_id="tc-2", user_task="contract"))
finally:
    clear_session_vars(tokens)
out["frames"] = [f for f in frames if "plugin." in json.dumps(f)]
import sqlite3  # noqa: E402
_db = sqlite3.connect(str(home / "plugin-data" / "verksted" / "data.db"))
out["parents"] = sorted({r[0] for r in _db.execute("SELECT parent_session_id FROM runs")})
_db.close()
out["store_file"] = (home / "plugin-data" / "verksted" / "data.db").is_file()

# The same store through the real dashboard host: auth middleware, mount, plugin API.
from fastapi.testclient import TestClient  # noqa: E402

import hermes_cli.web_server as ws  # noqa: E402

ws.app.state.bound_host = "127.0.0.1"
client = TestClient(ws.app, base_url="http://127.0.0.1")
token = {ws._SESSION_HEADER_NAME: ws._SESSION_TOKEN}
base = "/api/plugins/verksted"
out["mounted"] = sorted(r.path for r in ws.app.router.routes if str(getattr(r, "path", "")).startswith(base))
out["no_auth"] = client.get(f"{base}/runs/claimable").status_code
out["bogus_ticket"] = client.get(f"{base}/runs/claimable", headers={"X-Hermes-Gateway-Ticket": "bogus"}).status_code
claimable = client.get(f"{base}/runs/claimable", headers=token)
out["claimable"] = {"status": claimable.status_code, "body": claimable.json()}
handle = out["run"].get("handle")
claim = client.post(f"{base}/runs/{handle}/claim", headers=token,
                    json={"owner": "contract-window", "profile_id": str(home), "lease_s": 60}).json()
out["claim"] = {k: claim.get(k) for k in ("ok", "generation", "mode", "code")}
out["claim_run_keys"] = sorted((claim.get("run") or {}).keys())
identity = {"connection_id": "local", "route_profile": "default", "target_profile": "default",
            "profile_id": str(home), "instance_id": "contract"}
out["step"] = client.post(f"{base}/runs/{handle}/step", headers=token,
                          json={"owner": "contract-window", "generation": claim.get("generation"),
                                "step": "create_requested", "data": {"identity": identity}}).json()
out["stale"] = client.post(f"{base}/runs/{handle}/step", headers=token,
                           json={"owner": "contract-window", "generation": (claim.get("generation") or 0) - 1,
                                 "step": "session_created",
                                 "data": {"identity": identity, "session_id": "s"}}).json()
out["mismatch"] = client.post(f"{base}/runs/{handle}/claim", headers=token,
                              json={"owner": "w2", "profile_id": "/somewhere/else"}).json()
switched = (out.get("switched") or {}).get("handle")
if switched:
    # A switched run is claimed with the session profile's route: the parent's own home is refused.
    out["switched_parent_route"] = client.post(f"{base}/runs/{switched}/claim", headers=token,
                                               json={"owner": "w3", "profile_id": str(home)}).json()
    granted = client.post(f"{base}/runs/{switched}/claim", headers=token,
                          json={"owner": "w3", "profile_id": extra["research_home"]}).json()
    out["switched_claim"] = {"ok": granted.get("ok"), "code": granted.get("code"),
                             "session_profile": (granted.get("run") or {}).get("session_profile"),
                             "own_toolset_tolerated": (granted.get("run") or {}).get("own_toolset_tolerated")}

# k14: the child's prompts through Hermes' own code paths and the real hook dispatch (the plugin's
# on_session_prompt / on_session_prompt_settled registered by the loader above).
for name, data in (("session_created", {"session_id": "child-contract"}), ("toolsets_checked", {}),
                   ("submit_requested", {}), ("running", {"admission_id": "adm-contract"})):
    client.post(f"{base}/runs/{handle}/step", headers=token,
                json={"owner": "contract-window", "generation": claim.get("generation"), "step": name,
                      "data": {"identity": identity, **data}})
import threading  # noqa: E402
import time  # noqa: E402

from gateway import session_server_requests  # noqa: E402
from gateway.session_pending_controls import PendingControls  # noqa: E402
from gateway.session_prompt_hooks import control_opened  # noqa: E402


class Fanout:
    def transports(self):
        return [object()]  # a viewer is attached: _ask writes the frame and fires the hook

    def write(self, frame):
        return True


class Events:
    def __init__(self):
        self.fanout = Fanout()
        self.lock = threading.RLock()

    def publish(self, *args, **kwargs):
        return True


events = Events()
questions = [{"qid": "q1", "question": "Which file?"}]
# The Desktop turn's batch clarify (gateway/session_clarify_batch.py), timed out after 0.5 s.
out["clarify_result"] = session_server_requests.ask_viewer_result(
    events, "child-contract", "clarify", {"questions": questions}, timeout=0.5, qids=["q1"])
session_server_requests.ask_viewer_result(events, "stranger-session", "clarify", {"questions": questions},
                                          timeout=0.25, qids=["q1"])
# An approval as register_approval registers it (gateway/session_authority.py:1121-1126); it settles
# when it leaves PendingControls.pending.
controls = PendingControls(events)
controls.register("child-contract", object(), 1, {"request_id": "ap-contract", "command": "rm -rf build",
                                                  "description": "dangerous"}, timeout_s=300)
control_opened(None, "child-contract", controls, "ap-contract")


def prompt_rows():
    db = sqlite3.connect(str(home / "plugin-data" / "verksted" / "data.db"))
    try:
        return [list(r) for r in db.execute(
            "SELECT prompt_id, session_id, kind, method, settled_reason, detail FROM prompts ORDER BY opened_at")]
    finally:
        db.close()


deadline = time.time() + 10  # the hooks run on Hermes' session-prompt-hooks worker thread
while time.time() < deadline and len(prompt_rows()) < 2:
    time.sleep(0.1)
out["prompts_open"] = prompt_rows()
del controls.pending["ap-contract"]
deadline = time.time() + 10
while time.time() < deadline and any(r[4] is None for r in prompt_rows()):
    time.sleep(0.1)
out["prompts_settled"] = prompt_rows()
tokens = set_session_vars(session_key="agent:main:local:dm:parent", session_id="parent-sid", source="desktop",
                          profile="", cwd=workspace)
try:
    out["expired_status"] = json.loads(model_tools.handle_function_call(
        "verksted", {"action": "status", "handle": handle}, task_id="task-1", session_id="parent-sid",
        tool_call_id="tc-3", user_task="contract"))
finally:
    clear_session_vars(tokens)
result_file.write_text(json.dumps(out, default=str), encoding="utf-8")
