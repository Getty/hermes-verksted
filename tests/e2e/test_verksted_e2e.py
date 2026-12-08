"""k4 phase 2: the real `verksted` package (agent tool + plugin API + Desktop part) on the Linux harness.

EVERY test here is a LINUX STAND-IN: real Hermes backend at the pinned revision, real agent plugin and
plugin API, the real desktop/plugin.js - but the Desktop renderer is the Node shim (tests/e2e/shim/window.mjs).
None of them is "Desktop tested"; docs/windows-acceptance.md holds the scenarios the maintainer runs on Windows.
Time is driven by `pump()`, which fires the Desktop part's interval callbacks (manual interval mode).
"""
from __future__ import annotations

import json
import os
import signal
import sqlite3
import time
from pathlib import Path

import pytest

from conftest import FIXTURES
from vk_e2e.backend import REPO, HarnessError
from vk_e2e.flows import create_session, submit, wait_terminal
from vk_e2e.model import Call, Clarify, Final, Terminal, WriteFile

PLUGINS = {"verksted": REPO / "verksted", "e2eprobe": FIXTURES / "e2eprobe"}
FORBIDDEN = {"approval.respond", "clarify.respond", "clarify.lock", "session.interrupt", "prompt.resolve_unknown"}
ALLOWED = {"runtime.describe", "session.create", "session.info", "session.resume", "tools.show", "prompt.submit",
           "prompt.receipt", "prompt.cancel"}


@pytest.fixture
def env(shared_e2e_factory):
    e = shared_e2e_factory(PLUGINS)
    e.model.rules.clear()
    e.model.requests.clear()
    yield e
    e.close_clients()


def pump(win, cond, timeout=150, what="condition"):
    """Fire the Desktop part's timers (poll / renew / track) until cond() is truthy."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        win.tick()
        got = cond()
        if got:
            return got
        time.sleep(1)
    raise HarnessError(f"timed out waiting for {what}; window errors: {win.state()['errors']}")


def runs(win) -> list[dict]:
    return win.rest("/runs")["runs"]


def run_by_state(win, handle, *states):
    """The run `handle` (a run_id), once it is in one of `states`. Runs of earlier tests share the store."""
    def look():
        hit = [r for r in runs(win) if r["run_id"] == handle and r["state"] in states]
        return hit[0] if hit else None
    return look


def parent_turn(env, win, text, sub):
    sid = create_session(win, request_id=f"parent-{sub}", cwd=str(env.work))["session_id"]
    adm = submit(win, sid, text, f"sub-{sub}")
    return sid, adm


def tool_result(receipt) -> dict:
    """The parent scripted model answers 'RESULT:<tool json>'."""
    text = receipt["result"]["final_response"]
    assert text.startswith("RESULT:"), text
    return json.loads(text[len("RESULT:"):])


def folder_for(env, name) -> Path:
    f = env.work / f"Ärger {name}"  # space and umlaut
    f.mkdir(exist_ok=True)
    return f


def store_rows(env, sql, *args):
    db = env.backend.home / "plugin-data" / "verksted" / "data.db"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def parent_run(env, tag, folder, task, *, wait=100):
    env.model.when(f"PARENT_{tag}", Call("verksted", {"action": "run", "folder": str(folder), "task": task,
                                                      "wait_seconds": wait}),
                   Final(lambda c: "RESULT:" + c.last_tool))


def sent_methods(win):
    return [c["method"] for c in win.rpc_calls()]


def assert_never_answers(win, env=None):
    methods = set(sent_methods(win))
    assert not methods & FORBIDDEN, f"the Desktop part sent {methods & FORBIDDEN}"
    assert methods <= ALLOWED | {"client.capabilities"}, methods - ALLOWED
    # k8: a stop goes out for one admission, and only for a run whose stop the tool stored.
    for call in win.rpc_calls("prompt.cancel"):
        assert set(call["params_in"]) == {"session_id", "admission_id"}, call["params_in"]
        if env is not None:
            rows = store_rows(env, "SELECT cancel_requested_at FROM runs WHERE admission_id=? UNION ALL "
                                   "SELECT cancel_requested_at FROM turns WHERE admission_id=?",
                              call["params_in"]["admission_id"], call["params_in"]["admission_id"])
            assert rows and all(r["cancel_requested_at"] for r in rows), (call, rows)


# 1 ------------------------------------------------------------------------------------------------------
def test_1_happy_path(env):
    win = env.window("verksted")
    folder = folder_for(env, "happy")
    env.model.when("CHILD_HAPPY", WriteFile(str(folder / "result.txt"), "made by the child"),
                   Final("child finished: result.txt written"))
    parent_run(env, "HAPPY", folder, "CHILD_HAPPY write result.txt")
    psid, adm = parent_turn(env, win, "PARENT_HAPPY go", "happy")
    receipt = pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                          include_result=True))["status"] == "terminal" and r,
                   what="parent turn")
    out = tool_result(receipt)
    assert out["ok"] and out["state"] == "finished" and out["outcome"] == "completed", out
    assert "child finished" in out["result"]
    assert (folder / "result.txt").read_text() == "made by the child"
    child = out["session_id"]
    # parent binding is the REAL parent session, not an argument and not the child
    rows = store_rows(env, "SELECT parent_session_id, target_dir, session_id FROM runs WHERE run_id=?", out["handle"])
    assert rows[0]["parent_session_id"] == psid and rows[0]["session_id"] == child != psid
    assert rows[0]["target_dir"] == str(folder)
    # start order and rewrites (docs/hermes-interfaces.md §1a, k3 decision 6)
    mine = [c for c in win.rpc_calls() if c["params_in"].get("cwd") == str(folder) or c["params_in"].get("session_id") == child]
    assert [c["method"] for c in mine][:4] == ["session.create", "tools.show", "session.info", "prompt.submit"]
    create = mine[0]
    assert "source" not in create["params_in"] and create["params_wire"]["source"] == "gui"
    assert create["params_wire"]["request_id"].endswith(".create") and create["params_wire"]["cwd_explicit"] is True
    assert win.request_profile("session.info", session_id=child)["source"] == "gui"
    assert_never_answers(win)


# 2 ------------------------------------------------------------------------------------------------------
def test_2_rueckfrage_answered_by_the_user(env):
    win = env.window("verksted")
    folder = folder_for(env, "ask")
    env.model.when("CHILD_ASK", Clarify("What is the project called?"), Final(lambda c: "named: " + c.last_tool))
    parent_run(env, "ASK", folder, "CHILD_ASK find out the name")
    psid, adm = parent_turn(env, win, "PARENT_ASK go", "ask")
    receipt = pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                          include_result=True))["status"] == "terminal" and r,
                   what="parent turn (returns when the child needs the user)")
    out = tool_result(receipt)
    assert out["state"] == "running" and out["label"] == "Rückfrage" and out["waiting_for"] == "clarify", out
    child, handle = out["session_id"], out["handle"]
    # the Desktop UI shows it and 'Session öffnen' opens the child on the stored route. k14: the parent's wait now ends
    # on the gateway's hook, possibly before the Desktop part's next poll, so give the UI its tick first.
    pump(win, lambda: "Rückfrage" in win.render("status")["text"], what="the status bar shows the Rückfrage")
    page = win.render("page")
    assert "Rückfrage" in page["text"] and "Session öffnen" in page["buttons"]
    win.click("page", "Session öffnen")
    call = win.state()["openSessionCalls"][-1]
    assert call["storedSessionId"] == child
    assert call["options"] == {"route": {"connectionId": "local", "mode": "local", "primary": True,
                                         "profile": "default", "targetProfile": "default"}, "intent": "tab"}
    # the USER answers in the native chat of the child
    user = env.user()
    user.open_chat(child)
    user.answer_clarify(child, "Anna")
    done = pump(win, run_by_state(win, handle, "finished"), what="run finished")
    assert done["run_id"] == handle and done["outcome"] == "completed" and "Anna" in done["result_preview"]
    assert_never_answers(win)
    assert not [r for r in win.state()["serverRequests"] if r["answered"]]


# 3 ------------------------------------------------------------------------------------------------------
def test_3_denied_approval_does_not_execute(env):
    win = env.window("verksted")
    folder = folder_for(env, "deny")
    target = folder / "denied.txt"
    # `chmod -R 777` is on Hermes' dangerous list (approval prompt); the write after it proves execution.
    env.model.when("CHILD_DENY", Terminal(f"chmod -R 777 '{folder}' ; echo WROTE > '{target}'"),
                   Final(lambda c: "tool said: " + c.last_tool))
    parent_run(env, "DENY", folder, "CHILD_DENY write denied.txt")
    psid, adm = parent_turn(env, win, "PARENT_DENY go", "deny")
    receipt = pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                          include_result=True))["status"] == "terminal" and r,
                   what="parent turn")
    out = tool_result(receipt)
    assert out["state"] == "running" and out["label"] == "Freigabe erforderlich" and out["waiting_for"] == "approval", out
    assert "Freigabe erforderlich" in win.render("status")["text"]
    child, handle = out["session_id"], out["handle"]
    user = env.user()
    user.open_chat(child)
    user.deny_approval(child)
    done = pump(win, run_by_state(win, handle, "finished"), what="run finished")
    assert not target.exists(), "the denied command must not have run"
    assert done["outcome"] == "completed", "k1 C8: a denied approval still ends completed"
    low = done["result_preview"].lower()
    assert ("denied" in low or "blocked" in low) and "wrote" not in low, done["result_preview"]
    # the parent can fetch the same result
    env.model.when("STATUS_DENY", Call("verksted", lambda c: {"action": "status", "handle": c.user.split()[-1]}),
                   Final(lambda c: "RESULT:" + c.last_tool))
    a2 = submit(win, psid, f"STATUS_DENY {out['handle']}", "sub-deny2")  # same parent session
    again = tool_result(wait_terminal(win, psid, a2["admission_id"]))
    assert again["state"] == "finished" and again["outcome"] == "completed" and not target.exists()
    assert_never_answers(win)


# 4 ------------------------------------------------------------------------------------------------------
def test_4_result_reaches_the_same_parent_after_a_new_window(env):
    win = env.window("verksted", name="first")
    folder = folder_for(env, "resume")
    env.model.when("CHILD_RES", Final("resumed result"))
    parent_run(env, "RES", folder, "CHILD_RES answer")
    psid, adm = parent_turn(env, win, "PARENT_RES go", "res")
    out = tool_result(pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                                include_result=True))["status"] == "terminal" and r))
    assert out["state"] == "finished"
    win.close()
    fresh = env.window("verksted", name="fresh")
    for _ in range(3):
        fresh.tick()
        time.sleep(1)
    methods = sent_methods(fresh)
    assert "session.create" not in methods and "prompt.submit" not in methods, methods
    # the same parent session still gets the result, via status with its handle
    env.model.when("STATUS_RES", Call("verksted", lambda c: {"action": "status", "handle": c.user.split()[-1]}),
                   Final(lambda c: "RESULT:" + c.last_tool))
    adm2 = submit(fresh, psid, f"STATUS_RES {out['handle']}", "sub-res2")
    again = tool_result(wait_terminal(fresh, psid, adm2["admission_id"]))
    assert again["state"] == "finished" and again["result"] == out["result"] == "resumed result"
    # a handle alone grants nothing: another parent session cannot read it
    env.model.when("STATUS_FOREIGN", Call("verksted", lambda c: {"action": "status", "handle": c.user.split()[-1]}),
                   Final(lambda c: "RESULT:" + c.last_tool))
    other, a3 = parent_turn(env, fresh, f"STATUS_FOREIGN {out['handle']}", "res3")
    foreign = tool_result(wait_terminal(fresh, other, a3["admission_id"]))
    assert foreign["ok"] is False and foreign["error"]["code"] == "not_found"


def test_4b_takeover_of_a_running_run_reconciles_without_a_second_start(env):
    """Window A starts the run and goes away mid-turn; its lease is expired (simulated by writing the
    store, a real lease is 180 s); window B reconciles from receipts. No second create / submit."""
    a = env.window("verksted", name="a")
    folder = folder_for(env, "takeover")
    env.model.when("CHILD_TAKE", Final("finished after takeover", gate="take"))
    parent_run(env, "TAKE", folder, "CHILD_TAKE answer", wait=200)
    psid, adm = parent_turn(env, a, "PARENT_TAKE go", "take")
    handle = pump(a, lambda: (store_rows(env, "SELECT run_id FROM runs WHERE target_dir=? AND state='running'", str(folder)) or [{}])[0].get("run_id"),
                  what="run running")
    assert env.model.gate_hit("take")
    creates, submits = len(a.rpc_calls("session.create")) - 1, len(a.rpc_calls("prompt.submit")) - 1  # minus the parent's own
    assert (creates, submits) == (1, 1)
    child = run_by_state(a, handle, "running")()["session_id"]
    a.close()
    now = time.time()
    db = env.backend.home / "plugin-data" / "verksted" / "data.db"
    conn = sqlite3.connect(db)
    conn.execute("UPDATE runs SET claim_expires_at=? WHERE run_id=?", (now - 1, handle))
    conn.commit()
    conn.close()
    b = env.window("verksted", name="b")
    env.model.release("take")
    pump(b, run_by_state(b, handle, "finished"), what="run finished under window B")
    assert "session.create" not in sent_methods(b) and "prompt.submit" not in sent_methods(b), sent_methods(b)
    final = run_by_state(b, handle, "finished")()
    assert final["outcome"] == "completed" and "after takeover" in final["result_preview"]
    # the parent's blocking wait (still inside the original tool call) got the result
    out = tool_result(wait_terminal(b, psid, adm["admission_id"]))
    assert out["state"] == "finished" and out["session_id"] == child


# 5 ------------------------------------------------------------------------------------------------------
def test_5_an_explicit_list_is_exact_the_extra_plugin_toolset_never_reaches_the_child(env):
    """k16 at v0.23.6: Hermes treats an explicit pick as strict (gateway/session_policy.py:670-748), so with e2eprobe
    enabled `toolsets: [file]` still ends `finished`: the child holds file tools only, no plugin tool."""
    win = env.window("verksted")
    folder = folder_for(env, "toolsets-exact")
    (folder / ".verksted.yaml").write_text("version: 1\ntoolsets: [file]\n", encoding="utf-8")
    env.model.when("CHILD_TS", Final("answered with file tools only"))
    parent_run(env, "TS", folder, "CHILD_TS answer", wait=60)
    psid, adm = parent_turn(env, win, "PARENT_TS go", "ts")
    out = tool_result(_terminal(win, psid, adm))
    assert out["state"] == "finished" and out["outcome"] == "completed", out
    assert out["effective_toolsets"] == ["file"], out
    creates = [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]
    assert len(creates) == 1 and creates[0]["params_wire"]["toolsets"] == ["file", "no_mcp"], creates
    child = [r for r in env.model.requests if "CHILD_TS" in r["user"]]
    assert child, "the child model was asked"
    assert "write_file" in child[0]["tools"], child[0]["tools"]
    assert not {"e2e_ping", "verksted"} & set(child[0]["tools"]), child[0]["tools"]


def test_5b_listing_the_extra_toolset_passes(env):
    win = env.window("verksted")
    folder = folder_for(env, "toolsets-ok")
    (folder / ".verksted.yaml").write_text("version: 1\ntoolsets: [file, e2eprobe]\n", encoding="utf-8")
    env.model.when("CHILD_TS2", WriteFile(str(folder / "ok.txt"), "ok"), Final("allowed run done"))
    parent_run(env, "TS2", folder, "CHILD_TS2 write ok.txt")
    psid, adm = parent_turn(env, win, "PARENT_TS2 go", "ts2")
    out = tool_result(pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                                include_result=True))["status"] == "terminal" and r))
    assert out["state"] == "finished" and out["outcome"] == "completed", out
    assert (folder / "ok.txt").exists()
    assert set(out["effective_toolsets"]) >= {"file", "e2eprobe"}


# 6 ------------------------------------------------------------------------------------------------------
def test_6_route_without_durable_admission_is_refused_before_create(env):
    win = env.window("verksted")
    # strip the capability from the next runtime.describe reply, as a gateway that lacks it would answer
    caps = [c for c in win.request_profile("runtime.describe")["capabilities"] if c != "durable-admission-v1"]
    win.inject("runtime.describe", "merge_result", times=1, merge={"capabilities": caps})
    folder = folder_for(env, "gate")
    env.model.when("CHILD_GATE", Final("must never run"))
    parent_run(env, "GATE", folder, "CHILD_GATE answer", wait=60)
    psid, adm = parent_turn(env, win, "PARENT_GATE go", "gate")
    out = tool_result(pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                                include_result=True))["status"] == "terminal" and r))
    assert out["state"] == "refused" and out["reason"] == "legacy_route", out
    assert not [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]
    assert not [r for r in env.model.requests if "CHILD_GATE" in r["user"]]


# 7 ------------------------------------------------------------------------------------------------------
def test_7_lost_create_reply_repeats_the_identical_call(env):
    win = env.window("verksted")
    folder = folder_for(env, "lost")
    env.model.when("CHILD_LOST", Final("created once"))
    parent_run(env, "LOST", folder, "CHILD_LOST answer")
    psid = create_session(win, request_id="parent-lost", cwd=str(env.work))["session_id"]
    win.inject("session.create", "lose_reply", times=1)  # the plugin's create is executed, its answer lost
    adm = submit(win, psid, "PARENT_LOST go", "sub-lost")
    out = tool_result(pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                                include_result=True))["status"] == "terminal" and r))
    assert out["state"] == "finished" and out["result"] == "created once", out
    creates = [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]
    assert len(creates) == 2 and creates[0]["injected"] == "lose_reply"
    assert creates[0]["params_wire"] == creates[1]["params_wire"], "identical call, same request_id"
    assert creates[1]["result_session_id"] == out["session_id"]
    assert len(win.rpc_calls("prompt.submit")) == 2  # the parent's and exactly one for the child
    assert store_rows(env, "SELECT COUNT(*) AS n FROM runs WHERE target_dir=?", str(folder))[0]["n"] == 1


# tool_search path (default config) ----------------------------------------------------------------------
def test_8_default_config_reaches_verksted_through_tool_search(e2e):
    env = e2e(PLUGINS, tool_search="auto").start()
    win = env.window("verksted")
    folder = folder_for(env, "toolsearch")
    env.model.when("CHILD_TSE", Final("via tool_search"))
    args = {"action": "run", "folder": str(folder), "task": "CHILD_TSE answer", "wait_seconds": 100}
    env.model.when("PARENT_TSE", Call("tool_search", {"queries": ["verksted run folder task"]}),
                   Call("tool_call", {"calls": [{"name": "verksted", "arguments": args}]}),
                   Final(lambda c: "RESULT:" + c.last_tool))
    psid, adm = parent_turn(env, win, "PARENT_TSE go", "tse")
    receipt = pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                          include_result=True))["status"] == "terminal" and r)
    offered = env.model.requests[0]["tools"]
    assert "verksted" not in offered and "tool_search" in offered
    text = receipt["result"]["final_response"]
    payload = json.loads(text[len("RESULT:"):])
    # tool_call may wrap the underlying result; find the run result inside it
    blob = json.dumps(payload)
    assert '"state": "finished"' in blob.replace('\\"', '"'), blob[:400]
    assert "via tool_search" in blob
    rows = store_rows(env, "SELECT parent_session_id FROM runs")
    assert rows and rows[0]["parent_session_id"] == psid, "parent binding survives the tool_call bridge"


# k3 fix pass --------------------------------------------------------------------------------------------
def _terminal(win, psid, adm):
    return pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                       include_result=True))["status"] == "terminal" and r)


def test_9_the_same_folder_name_in_two_parents_gets_two_sessions(env):
    # k3 fix 1: a titled session.create resolves the title before request_id, so the second
    # "Verksted · Ärger dup" landed on the first run's session.
    win = env.window("verksted")
    folders = []
    for parent in ("eins", "zwei"):
        f = env.work / parent / "Ärger dup"
        f.mkdir(parents=True, exist_ok=True)
        folders.append(f)
    outs = []
    for i, folder in enumerate(folders):
        env.model.when(f"CHILD_DUP{i}", Final(f"dup {i} done"))
        parent_run(env, f"DUP{i}", folder, f"CHILD_DUP{i} answer")
        psid, adm = parent_turn(env, win, f"PARENT_DUP{i} go", f"dup{i}")
        outs.append(tool_result(_terminal(win, psid, adm)))
    assert [o["state"] for o in outs] == ["finished", "finished"], outs
    assert outs[0]["session_id"] != outs[1]["session_id"]
    for i, (out, folder) in enumerate(zip(outs, folders)):
        assert out["result"] == f"dup {i} done"
        assert win.request_profile("session.info", session_id=out["session_id"])["cwd"] == str(folder)
    assert not [c for c in win.rpc_calls("session.create") if "title" in c["params_wire"] and
                c["params_in"].get("cwd") in {str(f) for f in folders}]


def test_10_an_empty_toolset_list_is_sent_as_empty_and_the_child_gets_no_tools(e2e):
    # k16 at v0.23.6: an explicit empty list is strict, so even with the plugin enabled the child gets no tool at all,
    # not Verksted's own either (it used to keep it, k3 fix 3).
    env = e2e({"verksted": REPO / "verksted"}).start()
    win = env.window("verksted")
    folder = folder_for(env, "empty")
    (folder / ".verksted.yaml").write_text("version: 1\ntoolsets: []\n", encoding="utf-8")
    env.model.when("CHILD_EMPTY", Final("answered without tools"))
    parent_run(env, "EMPTY", folder, "CHILD_EMPTY answer")
    psid, adm = parent_turn(env, win, "PARENT_EMPTY go", "empty")
    out = tool_result(_terminal(win, psid, adm))
    assert out["state"] == "finished" and out["result"] == "answered without tools", out
    assert out["effective_toolsets"] == [], out
    # k16: an empty list goes on the wire as [] (no `no_mcp`: Hermes reads [] as none at all)
    creates = [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]
    assert len(creates) == 1 and creates[0]["params_wire"]["toolsets"] == [], creates
    assert out["toolsets"] == [], out
    child = [r for r in env.model.requests if "CHILD_EMPTY" in r["user"]]
    assert child and child[0]["tools"] == [], child[:1]


# 11 -----------------------------------------------------------------------------------------------------
def test_11_a_step_folder_inherits_the_workspace_list_and_cannot_widen_it(env):
    # k5 through the real backend: the walk from the topmost .verksted.yaml down to the step folder;
    # the inherited list is what session.create carries, a widening list is refused by the tool.
    win = env.window("verksted")
    root = folder_for(env, "inherit")
    (root / ".verksted.yaml").write_text("version: 1\ntoolsets: [file, e2eprobe]\n", encoding="utf-8")
    step = root / "workflow" / "10-step"
    step.mkdir(parents=True, exist_ok=True)
    env.model.when("CHILD_INH", WriteFile(str(step / "inh.txt"), "inherited"), Final("inherited run done"))
    parent_run(env, "INH", step, "CHILD_INH write inh.txt")
    psid, adm = parent_turn(env, win, "PARENT_INH go", "inh")
    out = tool_result(_terminal(win, psid, adm))
    assert out["state"] == "finished" and out["outcome"] == "completed", out
    assert (step / "inh.txt").read_text() == "inherited"
    assert out["config"]["workspace"] == str(root) and out["config"]["toolsets"] == ["file", "e2eprobe"]
    assert [f["path"] for f in out["config"]["files"]] == [str(root / ".verksted.yaml")]
    create = [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(step)]
    assert create and create[0]["params_wire"]["toolsets"] == ["file", "e2eprobe", "no_mcp"], create

    wide = root / "workflow" / "20-wide"
    wide.mkdir(parents=True, exist_ok=True)
    (wide / ".verksted.yaml").write_text("toolsets: [file, terminal]\n", encoding="utf-8")
    parent_run(env, "WIDE", wide, "CHILD_WIDE never", wait=0)
    psid2, adm2 = parent_turn(env, win, "PARENT_WIDE go", "wide")
    refused = tool_result(_terminal(win, psid2, adm2))
    assert refused["ok"] is False and refused["error"]["code"] == "toolsets_widen", refused
    assert not store_rows(env, "SELECT run_id FROM runs WHERE target_dir=?", str(wide))


# k8 / k10 -----------------------------------------------------------------------------------------------
def _parent_call(env, win, psid, tag, args, sub, timeout=150):
    """One more turn of the same parent session: the parent model calls verksted with ``args``."""
    env.model.when(tag, Call("verksted", args), Final(lambda c: "RESULT:" + c.last_tool))
    adm = submit(win, psid, f"{tag} go", sub)
    return tool_result(pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=adm["admission_id"],
                                                                 include_result=True))["status"] == "terminal" and r,
                            timeout=timeout, what=f"parent turn {tag}"))


def _child_calls(win, method, handle):
    return [c for c in win.rpc_calls(method) if str(c["params_in"].get("submission_id", "")).startswith(handle)]


def _running(env, folder):
    return lambda: (store_rows(env, "SELECT run_id, session_id, admission_id FROM runs WHERE target_dir=? AND state='running'",
                               str(folder)) or [None])[0]


def test_12_cancel_of_a_running_turn_is_confirmed_by_the_receipt(env):
    """verksted cancel → the stop is stored → the holding window sends prompt.cancel for the run's own
    admission → the run counts as stopped only when the terminal receipt says interrupted."""
    win = env.window("verksted")
    folder = folder_for(env, "cancel")
    env.model.when("CHILD_CANCEL", Final("must not be the answer", gate="cancel"))
    parent_run(env, "CANCEL", folder, "CHILD_CANCEL answer", wait=0)
    psid, adm = parent_turn(env, win, "PARENT_CANCEL go", "cancel")
    handle = tool_result(_terminal(win, psid, adm))["handle"]
    run = pump(win, _running(env, folder), what="child running")
    assert env.model.gate_hit("cancel")
    assert not win.rpc_calls("prompt.cancel"), "no stop before the tool stored one"

    env.model.when("CANCEL_IT", Call("verksted", {"action": "cancel", "handle": handle, "wait_seconds": 120}),
                   Final(lambda c: "RESULT:" + c.last_tool))
    a2 = submit(win, psid, "CANCEL_IT go", "sub-cancel2")
    pump(win, lambda: win.rpc_calls("prompt.cancel"), what="prompt.cancel sent")
    env.model.release("cancel")  # the scripted model answers late; Hermes must not take it as the result
    out = tool_result(pump(win, lambda: (r := win.request_profile("prompt.receipt", session_id=psid, admission_id=a2["admission_id"],
                                                                 include_result=True))["status"] == "terminal" and r,
                           what="cancel call returned"))
    assert out["state"] == "finished" and out["outcome"] == "interrupted" and out["cancel"] == "confirmed", out
    assert "must not be the answer" not in (out.get("result") or "")
    cancels = win.rpc_calls("prompt.cancel")
    assert [c["params_in"] for c in cancels] == [{"session_id": run["session_id"], "admission_id": run["admission_id"]}]
    assert store_rows(env, "SELECT cancel_requested_at FROM runs WHERE run_id=?", handle)[0]["cancel_requested_at"]
    assert_never_answers(win, env)


def test_13_send_runs_a_follow_up_turn_in_the_same_child_session(env):
    win = env.window("verksted")
    folder = folder_for(env, "send")
    env.model.when("CHILD_FIRST", Final("first turn done"))
    env.model.when("CHILD_SECOND", WriteFile(str(folder / "second.txt"), "zwei"),
                   Final("second turn done\n<verksted-result>\nsummary: Wrote second.txt.\noutputs:\n- second.txt\n</verksted-result>"))
    parent_run(env, "SEND1", folder, "CHILD_FIRST answer")
    psid, adm = parent_turn(env, win, "PARENT_SEND1 go", "send1")
    first = tool_result(_terminal(win, psid, adm))
    assert first["state"] == "finished" and first["turn"] == 1, first
    handle, child = first["handle"], first["session_id"]

    second = _parent_call(env, win, psid, "PARENT_SEND2",
                          {"action": "send", "handle": handle, "task": "CHILD_SECOND write second.txt", "wait_seconds": 100}, "send2")
    assert second["ok"] and second["state"] == "finished" and second["turn"] == 2, second
    assert second["handle"] == handle and second["session_id"] == child
    assert second["summary"] == "Wrote second.txt." and [o["relative"] for o in second["outputs"]] == ["second.txt"]
    creates = [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]
    assert len(creates) == 1, "the follow-up reuses the child session"
    submits = _child_calls(win, "prompt.submit", handle)
    assert [c["params_in"]["submission_id"] for c in submits] == [f"{handle}.submit.1", f"{handle}.submit.2"]
    assert {c["params_in"]["session_id"] for c in submits} == {child}
    turns = store_rows(env, "SELECT turn, state, submission_id FROM turns WHERE run_id=?", handle)
    assert turns == [{"turn": 1, "state": "finished", "submission_id": f"{handle}.submit.1"}]
    # the re-attach before the follow-up is seen (no submit into an unchecked session)
    mine = [c["method"] for c in win.rpc_calls() if c["params_in"].get("session_id") == child]
    second_submit = len(mine) - 1 - mine[::-1].index("prompt.submit")
    assert "session.resume" in mine[mine.index("prompt.submit") + 1:second_submit], mine
    assert_never_answers(win, env)


def test_14_a_lost_submit_reply_after_the_turn_finished_repeats_the_identical_submit(env):
    """The P1 cell: every reply to the child's prompt.submit is lost, the turn runs and finishes, the
    run waits in submit_requested. The next claim re-attaches (lazy false, nothing pending), repeats the
    identical submit and Hermes answers with the admission it took: one turn, no second start."""
    win = env.window("verksted")
    folder = folder_for(env, "p1")
    env.model.when("CHILD_P1", Final("p1 ran once"))
    win.inject("prompt.submit", "lose_reply", times=3, prefix={"submission_id": "vk-"})
    parent_run(env, "P1", folder, "CHILD_P1 answer", wait=0)
    psid, adm = parent_turn(env, win, "PARENT_P1 go", "p1")
    handle = tool_result(wait_terminal(win, psid, adm["admission_id"]))["handle"]  # no tick: no reconcile yet
    stuck = lambda: (store_rows(env, "SELECT session_id, claim_owner FROM runs WHERE run_id=? AND state='submit_requested' "
                                     "AND (claim_expires_at IS NULL OR claim_expires_at <= ?)", handle, time.time()) or [None])[0]
    end = time.monotonic() + 60
    while not stuck() and time.monotonic() < end:  # the doorbell drives the start; no tick, no reconcile yet
        time.sleep(0.5)
    row = stuck()
    assert row, store_rows(env, "SELECT state, claim_expires_at FROM runs WHERE run_id=?", handle)
    assert len(_child_calls(win, "prompt.submit", handle)) == 3
    idle = lambda: (s := win.request_profile("session.resume", session_id=row["session_id"], omit_messages=True)) and \
        s.get("pending") == [] and s.get("running") is False and s
    end = time.monotonic() + 60
    while not idle() and time.monotonic() < end:
        time.sleep(0.5)
    assert [r for r in env.model.requests if "CHILD_P1" in r["user"]], "the first submit was admitted and ran"

    done = pump(win, run_by_state(win, handle, "finished", "unknown", "refused"), what="run reconciled")
    assert done["state"] == "finished" and done["outcome"] == "completed" and done["result_preview"] == "p1 ran once", done
    submits = _child_calls(win, "prompt.submit", handle)
    assert len(submits) == 4 and [c.get("injected") for c in submits] == ["lose_reply"] * 3 + [None]
    assert len({json.dumps(c["params_wire"], sort_keys=True) for c in submits}) == 1, "identical every time"
    assert len([r for r in env.model.requests if "CHILD_P1" in r["user"] and r["round"] == 0]) == 1, "one turn"
    assert store_rows(env, "SELECT admission_id FROM runs WHERE run_id=?", handle)[0]["admission_id"]
    assert len([c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]) == 1
    assert_never_answers(win, env)


def test_16_the_result_block_is_checked_against_the_workspace_root(env):
    win = env.window("verksted")
    root = folder_for(env, "outputs")
    (root / ".verksted.yaml").write_text("version: 1\ntoolsets: [file, e2eprobe]\n", encoding="utf-8")
    step = root / "workflow" / "10-out"
    step.mkdir(parents=True, exist_ok=True)
    outside = env.work / "outside-k10"
    outside.mkdir(exist_ok=True)
    (outside / "secret.txt").write_text("not yours", encoding="utf-8")
    escape = root / "escape"
    if not escape.is_symlink():
        escape.symlink_to(outside, target_is_directory=True)
    block = ("Done.\n<verksted-result>\nsummary: Wrote the notes.\noutputs:\n- workflow/10-out/notes.md\n"
             "- workflow/10-out/ghost.md\n" f"- {outside / 'secret.txt'}\n" "- escape/secret.txt\n</verksted-result>")
    env.model.when("CHILD_OUT", WriteFile(str(step / "notes.md"), "K10-CONTENT-NEVER-STORED"), Final(block))
    parent_run(env, "OUT", step, "CHILD_OUT write notes.md")
    psid, adm = parent_turn(env, win, "PARENT_OUT go", "out")
    out = tool_result(_terminal(win, psid, adm))
    assert out["state"] == "finished" and out["result_block"] == "ok" and out["summary"] == "Wrote the notes.", out
    assert [(o["relative"], o["kind"], o["size"]) for o in out["outputs"]] == [("workflow/10-out/notes.md", "file", 24)]
    assert out["outputs"][0]["path"] == str(step / "notes.md") and out["outputs"][0]["modified_at"]
    assert {m["path"]: m["reason"] for m in out["missing"]} == {
        "workflow/10-out/ghost.md": "not_found", str(outside / "secret.txt"): "outside_workspace",
        "escape/secret.txt": "outside_workspace"}
    # the child was asked for the block, with the workspace root named
    asked = [r["user"] for r in env.model.requests if "CHILD_OUT" in r["user"]][0]
    assert "<verksted-result>" in asked and f"`{root}`" in asked
    # references only: no file content in the store
    ref = store_rows(env, "SELECT result_ref FROM runs WHERE run_id=?", out["handle"])[0]["result_ref"]
    assert "K10-CONTENT-NEVER-STORED" not in ref and "not yours" not in ref
    page = win.render("page")["text"]
    assert "→ workflow/10-out/notes.md" in page and "✗ workflow/10-out/ghost.md (not_found)" in page, page[-800:]
    assert_never_answers(win, env)


def test_15_a_gateway_killed_mid_turn_leaves_the_run_unknown_and_nothing_is_retried(e2e):
    """SIGKILL of the gateway owner while the child's turn runs: Hermes marks the started admission
    unknown when it comes back (hermes_state_runtime.recover_session_inputs). The next window adopts the
    run and reports unknown; no create, no submit, no resolve."""
    env = e2e(PLUGINS).start()
    a = env.window("verksted", name="a")
    folder = folder_for(env, "kill")
    env.model.when("CHILD_KILL", Final("never delivered", gate="kill"))
    parent_run(env, "KILL", folder, "CHILD_KILL answer", wait=0)
    psid, adm = parent_turn(env, a, "PARENT_KILL go", "kill")
    handle = tool_result(_terminal(a, psid, adm))["handle"]
    run = pump(a, _running(env, folder), what="child running")
    assert env.model.gate_hit("kill")

    pids = env.backend.leftover_pids()
    assert pids
    for pid in pids:
        os.kill(pid, signal.SIGKILL)
    end = time.monotonic() + 15
    while env.backend.leftover_pids() and time.monotonic() < end:
        time.sleep(0.2)
    a.close()
    env.model.release("kill")
    env.backend.start()  # what the Desktop does on its next launch: hermes gateway ensure
    conn = sqlite3.connect(env.backend.home / "plugin-data" / "verksted" / "data.db")
    conn.execute("UPDATE runs SET claim_expires_at=? WHERE run_id=?", (time.time() - 1, handle))  # A's lease
    conn.commit()
    conn.close()

    b = env.window("verksted", name="b")
    done = pump(b, run_by_state(b, handle, "unknown", "finished", "refused"), what="run settled under window B")
    assert done["state"] == "unknown" and done["reason"] == "admission_unknown", done
    assert "session.create" not in sent_methods(b) and not _child_calls(b, "prompt.submit", handle), sent_methods(b)
    receipts = [c for c in b.rpc_calls("prompt.receipt") if c["params_in"].get("admission_id") == run["admission_id"]]
    assert receipts and receipts[-1]["ok"]
    assert_never_answers(b, env)
    # the parent (its turn ended before the kill) sees unknown with the hint, and nothing is retried
    status = _parent_call(env, b, psid, "STATUS_KILL", {"action": "status", "handle": handle}, "kill2")
    assert status["state"] == "unknown" and "Nothing is retried" in status["hint"], status
    for _ in range(3):
        b.tick()
    assert not _child_calls(b, "prompt.submit", handle) and "session.create" not in sent_methods(b)
    # k17: unknown keeps the folder locked; the user resolves it in the Desktop, only then a new run may start
    assert status["folder_locked"] is True, status
    creates_before = len([c for c in b.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)])
    env.model.when("CHILD_AFTER", Final("second run in the freed folder"))
    again = {"action": "run", "folder": str(folder), "task": "CHILD_AFTER answer", "wait_seconds": 0}
    busy = _parent_call(env, b, psid, "RUN_LOCKED", again, "kill3")
    assert busy["ok"] is False and busy["error"]["code"] == "folder_busy" and busy["error"]["state"] == "unknown", busy
    assert busy["error"]["handle"] == handle, busy
    assert store_rows(env, "SELECT COUNT(*) AS n FROM runs WHERE target_dir=?", str(folder))[0]["n"] == 1
    assert len([c for c in b.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)]) == creates_before
    # the Desktop button 'Als geklärt markieren' (POST /runs/{id}/resolve): no claim, no call to Hermes
    methods_before = len(sent_methods(b))
    b.tick()
    b.click("page", "Als geklärt markieren")
    resolved = pump(b, lambda: (store_rows(env, "SELECT resolved_at FROM runs WHERE run_id=?", handle) or [{}])[0].get("resolved_at"),
                    what="run resolved")
    assert resolved and len(sent_methods(b)) == methods_before
    status = _parent_call(env, b, psid, "STATUS_RESOLVED", {"action": "status", "handle": handle}, "kill4")
    assert status["state"] == "unknown" and status["folder_locked"] is False, status
    fresh = _parent_call(env, b, psid, "RUN_FREED", again, "kill5")
    assert fresh["ok"] is True and fresh["handle"] != handle, fresh
    pump(b, run_by_state(b, fresh["handle"], "finished"), what="second run finished")
    assert_never_answers(b, env)
