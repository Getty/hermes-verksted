"""Build store_v2.sql with the schema-2 store of commit 05ebd01 (not a test).

    git show 05ebd01:verksted/store.py > /tmp/store_v2.py
    .dev/venv/bin/python tests/agent/fixtures/make_store_v2.py /tmp/store_v2.py > tests/agent/fixtures/store_v2.sql
"""
import importlib.util, sqlite3, sys, tempfile, os
spec = importlib.util.spec_from_file_location("store_v2", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert m.SCHEMA_VERSION == 2
t = [1000.0]
db = os.path.join(tempfile.mkdtemp(), "v2.db")
st = m.Store.at_path(db, clock=lambda: t[0])
IDENT = {"connection_id": "local", "route_profile": "default", "target_profile": "default",
         "profile_id": "/homes/default", "instance_id": "inst-1"}
PRINC = {"subject": "user-1", "instance_id": "inst-1", "profile_id": "/homes/default"}
def rec(n, folder):
    rid = f"vk-{n:04d}"
    return {"run_id": rid, "parent_session_id": "parent-sid", "parent_session_key": "route-key",
            "parent_profile": "default", "parent_profile_home": "/homes/default", "parent_source": "desktop",
            "backend_platform": "linux", "target_dir": folder, "target_key": folder, "task": f"task {n}",
            "resolved_config": {"version": 1, "workspace": folder, "profile": "default", "toolsets": ["file"], "files": []},
            "config_fingerprint": "sha256:x", "expected_toolsets": ["file"], "request_id": f"{rid}.create",
            "create_params": {"cwd": folder, "cwd_explicit": True, "request_id": f"{rid}.create", "toolsets": ["file", "no_mcp"]},
            "submission_id": f"{rid}.submit.1", "prompt_text": f"task {n}"}
def to_running(rid, sid):
    g = st.claim(rid, "w1", principal=PRINC, lease_s=600)["generation"]
    st.record_step(rid, "w1", g, "create_requested", {"identity": IDENT}, principal=PRINC)
    st.record_step(rid, "w1", g, "session_created", {"identity": IDENT, "session_id": sid}, principal=PRINC)
    st.record_step(rid, "w1", g, "toolsets_checked", {"identity": IDENT, "enabled_toolsets": ["file"], "check": {}}, principal=PRINC)
    st.record_step(rid, "w1", g, "submit_requested", {"identity": IDENT}, principal=PRINC)
    st.record_step(rid, "w1", g, "running", {"identity": IDENT, "admission_id": f"adm-{sid}"}, principal=PRINC)
    return g
# Schema 2 let an unknown run's folder go: /work/lost holds two unknown runs and, after them, a
# running one; /work/alone one unknown run nothing else uses.
for n in (1, 2):
    st.create_run(rec(n, "/work/lost"), max_active=4)
    g = to_running(f"vk-{n:04d}", f"child-{n}")
    st.record_step(f"vk-{n:04d}", "w1", g, "unknown", {"reason": "admission_unknown", "detail": "gateway stopped"})
st.create_run(rec(3, "/work/lost"), max_active=4)
to_running("vk-0003", "child-3")
st.create_run(rec(4, "/work/alone"), max_active=4)
g = to_running("vk-0004", "child-4")
st.record_step("vk-0004", "w1", g, "unknown", {"reason": "receipt_refused", "detail": "x"})
conn = sqlite3.connect(db)
lines = list(conn.iterdump())
assert "schema_version" in "\n".join(lines)
sys.stdout.write("-- A schema-2 Verksted store, built with verksted/store.py of commit 05ebd01 by\n"
                 "-- tests/agent/fixtures/make_store_v2.py: vk-0001, vk-0002 unknown and vk-0003 running in\n"
                 "-- /work/lost, vk-0004 unknown in /work/alone. Loaded by tests/agent/test_store.py (k14/k17).\n")
for line in lines:
    sys.stdout.write(line + "\n")
