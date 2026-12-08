"""Wave 2 (k14, k15, k17) on the Linux harness: real Hermes backend at v0.23.6 (a6d60eda), real agent plugin,
real plugin API, the real desktop/plugin.js; the Desktop renderer is the Node shim.

LINUX STAND-INS, none of them "Desktop tested"; not exercised on Windows.
- k14: the real gateway fires on_session_prompt / on_session_prompt_settled (gateway/session_prompt_hooks.py) when a
  viewer transport is attached (session_server_requests._ask); the shim window that created the child is one.
- k15: tests/e2e/fixtures/ccs_standin registers a tool in the toolset `claude_code_sessions`.
- k17: the unknown run's folder lock and its release through POST /runs/{id}/resolve (the Desktop button).
"""
from __future__ import annotations

import time

import pytest

from conftest import FIXTURES
from test_verksted_e2e import (_child_calls, _parent_call, _terminal, assert_never_answers, folder_for, parent_run,
                               parent_turn, pump, run_by_state, sent_methods, store_rows, tool_result)
from vk_e2e.backend import REPO
from vk_e2e.model import Call, Clarify, Final

VERKSTED_ONLY = {"verksted": REPO / "verksted"}
WITH_CCS = {"verksted": REPO / "verksted", "e2eprobe": FIXTURES / "e2eprobe", "ccs_standin": FIXTURES / "ccs_standin"}


@pytest.fixture
def env(shared_e2e_factory):
    e = shared_e2e_factory(VERKSTED_ONLY)
    e.model.rules.clear()
    e.model.requests.clear()
    yield e
    e.close_clients()


@pytest.fixture
def ccs_env(shared_e2e_factory):
    e = shared_e2e_factory(WITH_CCS)
    e.model.rules.clear()
    e.model.requests.clear()
    yield e
    e.close_clients()


def _until_model_asked(env, marker, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if any(marker in r["user"] for r in env.model.requests):
            return
        time.sleep(0.2)
    raise AssertionError(f"the model never saw {marker}")


# k15 ----------------------------------------------------------------------------------------------------
def test_k15_default_case_with_claude_code_sessions_enabled_is_refused_before_submit(ccs_env):
    env = ccs_env
    win = env.window("verksted")
    folder = folder_for(env, "k15-default")  # no .verksted.yaml: no toolsets list
    env.model.when("CHILD_K15D", Final("must never run"))
    parent_run(env, "K15D", folder, "CHILD_K15D answer", wait=60)
    psid, adm = parent_turn(env, win, "PARENT_K15D go", "k15d")
    out = tool_result(_terminal(win, psid, adm))
    assert out["state"] == "refused" and out["reason"] == "toolsets_exceeded", out
    assert out["extra"] == ["claude_code_sessions"], out
    assert [c for c in win.rpc_calls("session.create") if c["params_in"].get("cwd") == str(folder)], "the session was created"
    assert [c for c in win.rpc_calls("prompt.submit") if "CHILD_K15D" in str(c["params_in"].get("text", ""))] == []
    assert not [r for r in env.model.requests if "CHILD_K15D" in r["user"]], "the child model was never asked"


def test_k15_naming_the_toolset_grants_it_and_a_short_list_leaves_it_out(ccs_env):
    env = ccs_env
    win = env.window("verksted")
    named = folder_for(env, "k15-named")
    (named / ".verksted.yaml").write_text("version: 1\ntoolsets: [file, claude_code_sessions]\n", encoding="utf-8")
    plain = folder_for(env, "k15-file")
    (plain / ".verksted.yaml").write_text("version: 1\ntoolsets: [file]\n", encoding="utf-8")
    outs = {}
    for tag, folder in (("NAMED", named), ("PLAIN", plain)):
        env.model.when(f"CHILD_K15{tag}", Final(f"{tag} done"))
        parent_run(env, f"K15{tag}", folder, f"CHILD_K15{tag} answer")
        psid, adm = parent_turn(env, win, f"PARENT_K15{tag} go", f"k15{tag.lower()}")
        outs[tag] = tool_result(_terminal(win, psid, adm))
    assert outs["NAMED"]["state"] == "finished" and outs["NAMED"]["outcome"] == "completed", outs["NAMED"]
    assert set(outs["NAMED"]["effective_toolsets"]) == {"file", "claude_code_sessions"}, outs["NAMED"]
    assert outs["PLAIN"]["state"] == "finished" and outs["PLAIN"]["effective_toolsets"] == ["file"], outs["PLAIN"]
    tools = {t: [r for r in env.model.requests if f"CHILD_K15{t}" in r["user"]][0]["tools"] for t in outs}
    assert "ccs_probe" in tools["NAMED"] and "ccs_probe" not in tools["PLAIN"], tools
    assert not {"verksted", "e2e_ping"} & set(tools["PLAIN"]), tools


# k14 ----------------------------------------------------------------------------------------------------
def test_k14_a_rueckfrage_ends_a_running_wait_at_once(env):
    win = env.window("verksted")
    folder = folder_for(env, "k14-wait")
    env.model.when("CHILD_K14W", Clarify("Which color?", gate="k14w"), Final(lambda c: "went on: " + c.last_tool))
    parent_run(env, "K14W", folder, "CHILD_K14W ask", wait=0)
    psid, adm = parent_turn(env, win, "PARENT_K14W go", "k14w")
    handle = tool_result(_terminal(win, psid, adm))["handle"]
    pump(win, lambda: env.model.gate_hit("k14w", 0.1) and True, what="child at its first round")
    budget = 120
    env.model.when("WAIT_K14W", Call("verksted", {"action": "wait", "handle": handle, "wait_seconds": budget}),
                   Final(lambda c: "RESULT:" + c.last_tool))
    from vk_e2e.flows import submit
    adm2 = submit(win, psid, "WAIT_K14W go", "sub-k14w-wait")
    _until_model_asked(env, "WAIT_K14W")
    for _ in range(4):  # the wait is now running inside the tool call, the child still before its question
        win.tick()
        time.sleep(1)
    asked_at = time.monotonic()
    env.model.release("k14w")
    # No window tick from here on: the Desktop part's own poll must not be what tells the tool about the question,
    # only the gateway's on_session_prompt hook can (card k14).
    receipt = None
    while time.monotonic() - asked_at < 60 and receipt is None:
        r = win.request_profile("prompt.receipt", session_id=psid, admission_id=adm2["admission_id"], include_result=True)
        receipt = r if r["status"] == "terminal" else None
        time.sleep(0.5)
    assert receipt, "the wait did not return within 60 s of the question"
    out = tool_result(receipt)
    took = time.monotonic() - asked_at
    assert out["wait_end"] == "needs_user" and out["state"] == "running", out
    assert out["label"] == "Rückfrage" and out["waiting_for"] == "clarify", out
    assert took < 40 < budget, f"the wait took {took:.0f}s of a {budget}s budget"
    # the question is answered by the user in the child chat; nothing from the Desktop part answers
    user = env.user()
    user.open_chat(out["session_id"])
    user.answer_clarify(out["session_id"], "blue")
    pump(win, run_by_state(win, handle, "finished"), what="run finished")
    assert_never_answers(win, env)


def test_k14_an_unanswered_rueckfrage_shows_frage_abgelaufen(e2e):
    # agent.clarify_timeout is set short in THIS throwaway home only (default 90 s, config_defaults.py:219)
    env = e2e(VERKSTED_ONLY, config={"agent": {"clarify_timeout": 5}}).start()
    win = env.window("verksted")
    folder = folder_for(env, "k14-expire")
    env.model.when("CHILD_K14E", Clarify("Which color?"), Final("carried on after the timeout", gate="k14e"))
    parent_run(env, "K14E", folder, "CHILD_K14E ask", wait=0)
    psid, adm = parent_turn(env, win, "PARENT_K14E go", "k14e")
    handle = tool_result(_terminal(win, psid, adm))["handle"]
    assert env.model.gate_hit("k14e", 90), "the child went on after its question timed out"
    for _ in range(3):
        win.tick()
        time.sleep(1)
    out = _parent_call(env, win, psid, "STATUS_K14E", {"action": "status", "handle": handle}, "k14e2")
    assert out["state"] == "running" and out["label"] == "Frage abgelaufen", out
    assert out["questions_expired"] == [{"question": "Which color?"}], out
    assert "waiting_for" not in out, out
    env.model.release("k14e")
    pump(win, run_by_state(win, handle, "finished"), what="run finished")
    assert_never_answers(win, env)
