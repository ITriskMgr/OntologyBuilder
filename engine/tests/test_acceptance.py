"""Increment A acceptance tests for the part 7 dependency example.

Every test here is a real test of the engine unless its docstring says "simulated".
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import rdflib
import rdflib.compare
import yaml
from conftest import DEMO, REPO, build_demo

from obai.authority import OwnerAuthority
from obai.service import ApplicationService, run_oracle
from obai.testing import fixture_owner
from obai.util import ObaiError

R2 = "https://example.org/fixture/skillS_release2"


def scen(report, name):
    return next(s for s in report["cqs"][0]["scenarios"] if s["scenario"] == name)


# ---------------------------------------------------------------- oracle (QA-001 / CQ-01)
def test_mention_only_yields_no_declared_dependency(demo):
    demo.build()
    rep = demo.check()
    assert scen(rep, "mention-only")["rows"] == [] and scen(rep, "mention-only")["status"] == "passed"
    # adding a mention of release 1 leaves the positive answer unchanged
    assert scen(rep, "positive")["rows"] == [[R2]]
    assert scen(rep, "positive-plus-mention")["rows"] == [[R2]]
    assert rep["ok"] is True


def test_reversed_dependency_fails_the_oracle_not_errors(demo):
    demo.build()
    s = scen(demo.check(), "reversed")
    assert s["status"] == "failed" and s["rows"] == [] and s["check_ok"] is True


def test_wrong_but_valid_query_fails(demo):
    demo.build()
    onto = demo.store.read_bytes("ontology/core.ttl").decode()
    content = demo.accepted_cqs()[0]
    cq = content["cq"]
    fx = demo.materialize(content["fixtures"]["positive-plus-mention.ttl"], demo._bindings(cq))
    wrong = ("PREFIX f: <https://example.org/fixture/>\nSELECT DISTINCT ?release WHERE { "
             f"f:agentA_revision1 <{demo.term_iri('P-0004')}> ?release . }}")
    res = run_oracle(onto, fx, wrong, cq["oracle"], [[R2]])
    assert res["status"] == "failed" and res["rows"] == [["https://example.org/fixture/skillS_release1"]]
    stub = run_oracle(onto, fx, "SELECT ?release WHERE { ?a ?b ?release }", cq["oracle"], [[R2]])
    assert stub["status"] == "failed"  # a stub that returns too much does not pass
    assert run_oracle(onto, fx, "SELECT nonsense", cq["oracle"], [[R2]])["status"] == "error"


def test_missing_manifest_is_unknown_not_zero(demo):
    """Declared absent-data scenario (simulate_missing_sources): simulated by declaration."""
    demo.build()
    s = scen(demo.check(), "absent-manifest")
    assert s["status"] == "blocked_missing_data" and s["rows"] is None
    assert "unknown" in s["detail"]


def test_manifest_file_really_missing_makes_coverage_unknown(tmp_path):
    """Real case: the registered manifest file disappears after approval."""
    src = tmp_path / "sources"
    shutil.copytree(DEMO / "sources", src)
    svc = build_demo(tmp_path / "p", src_dir=src)
    svc.build()
    assert scen(svc.check(), "positive")["status"] == "passed"
    (src / "agent-a-manifest.md").unlink()
    rep = svc.check()
    for name in ("positive", "mention-only", "reversed"):
        s = scen(rep, name)
        assert s["status"] == "blocked_missing_data" and s["rows"] is None, s
    assert rep["ok"] is False  # a release is blocked, not silently answered with zero rows
    cov = svc.status()["cq_coverage"][0]["source_coverage"]
    assert cov.startswith("unknown") and "SRC-001" in cov
    with pytest.raises(ObaiError):
        svc.prepare_release()


def test_cq_is_a_stub_before_terms_are_approved(tmp_path):
    from obai.testing import accept_requirements
    svc = build_demo(tmp_path / "p", approve=False)
    owner = fixture_owner(svc)
    accept_requirements(svc, owner)
    d = svc.design_revisions()[-1]
    svc.approve_design(d["design"], d["revision"], d["digest"], owner, rationale="t", request_id="x")
    svc.build()
    assert {s["status"] for s in svc.check()["cqs"][0]["scenarios"]} == {"draft_stub"}


# ---------------------------------------------------------------- governance (GOV-01)
def test_unapproved_change_stays_out_of_the_release(demo):
    demo.revise_proposal("P-0003", {"labels": {"fr": "déclare comme dépendance"}}, request_id="rev")
    states = {s["proposal"]: s for s in demo.proposal_states()}
    assert states["P-0003"]["status"] == "changed-after-approval"
    rel = demo.prepare_release()
    ttl = Path(rel["path"], "ontology/core.ttl").read_text()
    assert "déclare une dépendance" in ttl and "déclare comme dépendance" not in ttl
    manifest = json.loads(Path(rel["path"], "manifest.json").read_text())
    assert manifest["excluded"]["pending_proposals"] == ["P-0003"]


def test_stale_group_view_is_rejected(demo):
    demo.revise_proposal("P-0003", {"labels": {"fr": "déclare comme dépendance"}}, request_id="rev")
    old = demo.group_view("terms/core")
    demo.revise_proposal("P-0003", {"labels": {"fr": "déclare une dépendance envers"}}, request_id="rev2")
    with pytest.raises(ObaiError) as e:
        demo.approve_group("terms/core", old["members"], old["design"]["digest"], fixture_owner(demo),
                           rationale="t", request_id="stale")
    assert e.value.code == "conflict"


def test_terms_need_an_approved_design_and_design_digest_must_match(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False)
    owner = fixture_owner(svc)
    v = svc.group_view("terms/core")
    with pytest.raises(ObaiError) as e:
        svc.approve_group("terms/core", v["members"], "x", owner, rationale="t", request_id="g")
    assert e.value.code == "missing_dependency"
    d = svc.design_revisions()[-1]
    with pytest.raises(ObaiError) as e:
        svc.approve_design(d["design"], d["revision"], "0" * 64, owner, rationale="t", request_id="d")
    assert e.value.code == "conflict"


def test_ids_are_opaque_and_minted_on_approval(demo):
    ids = [(r["id"], r["proposal"]) for r in demo.ids()]
    assert ids == [("OB_0000001", "P-0001"), ("OB_0000002", "P-0002"), ("OB_0000003", "P-0003"),
                   ("OB_0000004", "P-0004")]
    assert demo.term_iri("P-0003") == "https://example.org/ob/OB_0000003"


# ---------------------------------------------------------------- owner authority (INT-01)
def test_owner_authority_cannot_be_forged_in_process(demo):
    with pytest.raises(ObaiError):
        OwnerAuthority("Demo owner", "cli-tty-typed-digest", object())
    v = demo.group_view("terms/core")
    for fake in (None, "owner", {"name": "Demo owner"}):
        with pytest.raises(ObaiError) as e:
            demo.approve_design("ODS-001", 1, "x", fake, rationale="t", request_id="f")
        assert e.value.code == "policy_denied"


def _no_tty_run(cmd, args, env, project):
    """Run like an agent: no controlling terminal (new session), stdin closed."""
    return subprocess.run(cmd + ["--project", str(project)] + args, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, start_new_session=True, timeout=60)


def test_agent_cannot_approve_through_the_cli(tmp_path, obai_cmd, clean_env):
    """Name, flag, env var, non-interactive call: all refused with policy_denied, nothing changes.

    The group attempt runs on a project whose design IS approved, so it cannot fail for
    the unrelated reason of a missing design approval.
    """
    from softkey import SoftKey, sign_flow
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    sign_flow(svc, SoftKey(), group=False)
    before, events_before = svc.store.revision(), len(svc.events())
    env = dict(clean_env, OBAI_OWNER="1", OBAI_OWNER_MODE="1", OBAI_REVIEWER="Project owner", USER="Project owner")
    for args in (["design", "approve", "ODS-001"], ["design", "approve", "ODS-001", "--rationale", "owner"],
                 ["review", "approve", "terms/core"], ["review", "approve", "terms/core", "--rationale", "owner"],
                 ["safeguards", "sign"], ["safeguards", "sign", "--rationale", "owner"]):
        r = _no_tty_run(obai_cmd, args, env, svc.store.root)
        assert r.returncode == 2, (args, r.stdout, r.stderr)
        assert json.loads(r.stderr)["error"] == "policy_denied", (args, r.stderr)
    after = ApplicationService(svc.store.root)
    assert after.store.revision() == before and len(after.events()) == events_before
    assert all(s["status"] == "proposed" for s in after.proposal_states())
    help_text = subprocess.run(obai_cmd + ["--help"], capture_output=True, text=True).stdout
    assert "owner-mode" not in help_text and "--approver" not in help_text


def test_fixture_owner_only_on_fixture_projects(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    with pytest.raises(ObaiError) as e:
        fixture_owner(svc)
    assert e.value.code == "policy_denied"
    r = subprocess.run([sys.executable, "-m", "obai.testing", "--project", str(svc.store.root), "approve-design",
                        "ODS-001"], capture_output=True, text=True)
    assert r.returncode == 2 and "policy_denied" in r.stderr


def test_build_refuses_fixture_approvals_if_fixture_flag_is_removed(demo):
    cfg = yaml.safe_load(demo.store.path("project.yaml").read_text())
    cfg["fixture"] = False
    demo.store.path("project.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(ObaiError) as e:
        ApplicationService(demo.store.root).build()
    assert e.value.code == "policy_denied"


def test_release_visibly_says_approvals_were_scripted(demo):
    rel = demo.prepare_release()
    m = json.loads(Path(rel["path"], "manifest.json").read_text())
    assert m["approvals"]["authorities"] == ["fixture-scripted"]
    assert "not by a human decision" in m["approvals"]["notice"]
    assert "not by a human decision" in Path(rel["path"], "README.en.md").read_text()
    assert "pas une décision humaine" in Path(rel["path"], "README.fr.md").read_text()


TTY_SCRIPT = r"""
import os, pty, sys, json, time
cmd, answer = json.loads(sys.argv[1]), sys.argv[2]
pid, fd = pty.fork()
if pid == 0:
    os.execv(cmd[0], cmd)
buf = b""
while b"password follows" not in buf:
    try:
        chunk = os.read(fd, 4096)
    except OSError:
        break
    if not chunk:
        break
    buf += chunk
os.write(fd, (answer + "\n").encode())
while True:
    try:
        chunk = os.read(fd, 4096)
    except OSError:
        break
    if not chunk:
        break
    buf += chunk
_, status = os.waitpid(pid, 0)
print(json.dumps({"code": os.waitstatus_to_exitcode(status), "out": buf.decode("utf-8", "replace")}))
"""


def _pty_approve(cmd, answer, env=None):
    r = subprocess.run([sys.executable, "-c", TTY_SCRIPT, json.dumps(cmd), answer], capture_output=True, text=True,
                       timeout=60, env=env)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_interactive_terminal_owner_signs_with_the_owner_key(tmp_path, obai_cmd, clean_env):
    """Simulated owner: a pseudo-terminal types the digest and a software key stands in for the
    Secure Enclave helper (which would ask for Touch ID). Real parts: the CLI flow, the statement,
    the signature check, the recorded authority and the bundle's signature verification."""
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    helper = tmp_path / "fake-helper"
    helper.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{Path(__file__).parent / 'softkey.py'}' \"$@\"\n")
    helper.chmod(0o755)
    env = dict(clean_env, OBAI_OWNER_KEY_HELPER=str(helper), OBAI_OWNER_KEY_FILE=str(tmp_path / "key.pem"))
    base = obai_cmd + ["--project", str(svc.store.root)]
    assert subprocess.run(base + ["owner", "create-key"], env=env, capture_output=True).returncode == 0
    show = json.loads(subprocess.run(base + ["owner", "show"], env=env, capture_output=True, text=True).stdout)
    fp = show["local_fingerprint"].replace(":", "")
    assert _pty_approve(base + ["owner", "enroll"], fp[:8], env)["code"] == 0
    o = ApplicationService(svc.store.root).orsd_revisions()[-1]
    assert _pty_approve(base + ["orsd", "accept"], o["digest"][:8], env)["code"] == 0
    r = ApplicationService(svc.store.root).cq_revisions("CQ-001")[-1]
    assert _pty_approve(base + ["cq", "accept", "CQ-001"], r["digest"][:8], env)["code"] == 0
    d = svc.design_revisions()[-1]
    wrong = _pty_approve(base + ["design", "approve", "ODS-001"], "deadbeef", env)
    assert wrong["code"] == 2 and "policy_denied" in wrong["out"]
    ok = _pty_approve(base + ["design", "approve", "ODS-001"], d["digest"][:8], env)
    assert ok["code"] == 0, ok["out"]
    v = ApplicationService(svc.store.root).group_view("terms/core")
    ok2 = _pty_approve(base + ["review", "approve", "terms/core"], v["approval_digest"][:8], env)
    assert ok2["code"] == 0, ok2["out"]
    sg = ApplicationService(svc.store.root).safeguards_status()
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root).prepare_release()
    assert e.value.code == "policy_denied" and "obai safeguards sign" in e.value.message
    ok3 = _pty_approve(base + ["safeguards", "sign"], sg["digest"][:8], env)
    assert ok3["code"] == 0, ok3["out"]
    for shown in ("SRC-002@1", "Background note", "confidential=yes", "send-to=local", "publish=no"):
        assert shown in ok3["out"], shown  # the whole rights table is shown, not only a digest
    svc2 = ApplicationService(svc.store.root)
    approvals = [e for e in svc2.events() if e["type"] != "owner.enroll"]
    assert {e["reviewer"]["authority"] for e in approvals} == {"owner-key-signed"}
    assert svc2.event_problems() == []
    from obai.release import verify_bundle
    rep = verify_bundle(svc2.prepare_release()["path"])
    assert rep["ok"] and rep["signatures"] == {"checked": 4, "valid": 4,
                                                "owner_key_fingerprint": show["local_fingerprint"]}


def test_tampered_signed_event_stops_the_build(tmp_path):
    from softkey import SoftKey, sign_flow
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    sign_flow(svc, SoftKey())
    svc.build()
    ev = sorted(svc.store.path("reviews/events").glob("*.yaml"))[-1]
    rec = yaml.safe_load(ev.read_text())
    rec["members"] = rec["members"][:3]          # quietly drop a member from the signed record
    ev.write_text(yaml.safe_dump(rec))
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root).build()
    assert e.value.code == "policy_denied"
    assert "tampered" in json.dumps(e.value.details)


def test_signature_from_another_project_is_refused(tmp_path):
    from softkey import SoftKey, sign_flow
    a = build_demo(tmp_path / "a", approve=False, fixture=False)
    b = build_demo(tmp_path / "b", approve=False, fixture=False)
    key = SoftKey()
    sign_flow(a, key, design=False, group=False)
    sign_flow(b, key, design=False, group=False)
    d = a.design_revisions()[-1]
    sig_for_a = key.sign(a.design_statement(d["design"], d["revision"], d["digest"]))
    with pytest.raises(ObaiError) as e:
        b.approve_design(d["design"], d["revision"], d["digest"], rationale="t", request_id="x", signature=sig_for_a)
    assert e.value.code == "policy_denied"


def test_unsigned_approval_refused_on_real_projects(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    d = svc.design_revisions()[-1]
    with pytest.raises(ObaiError) as e:
        svc.approve_design(d["design"], d["revision"], d["digest"], rationale="t", request_id="x")
    assert e.value.code == "policy_denied"


@pytest.mark.skipif(not (REPO / ".venv/bin/obai-owner-key").exists(), reason="helper not built (needs swiftc)")
def test_secure_enclave_helper_creates_keys_and_refuses_misuse(tmp_path):
    """Real Secure Enclave key creation (no prompt). Signing needs Touch ID: owner check, not automated."""
    from obai import ownerkey
    h = str(REPO / ".venv/bin/obai-owner-key")
    k = tmp_path / "k" / "owner-key.json"
    r = subprocess.run([h, "create", "--key", str(k)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    pub = json.loads(r.stdout)
    assert pub["origin"] == "secure-enclave" and len(ownerkey.fingerprint(pub["public_key"])) == 29
    ownerkey.load_public_key(pub["public_key"])  # a valid P-256 point
    assert oct(k.stat().st_mode & 0o777) == "0o600"
    assert subprocess.run([h, "create", "--key", str(k)], capture_output=True).returncode == 2  # never overwritten
    assert json.loads(subprocess.run([h, "public", "--key", str(k)], capture_output=True, text=True).stdout) == pub
    assert subprocess.run([h, "sign", "--key", str(k)], input=b"x", capture_output=True).returncode == 2  # no reason


# ---------------------------------------------------------------- build determinism (BLD-01)
BUILD_SNIPPET = ("import sys; sys.path.insert(0, sys.argv[2]); from conftest import build_demo; from pathlib import Path;"
                 "s = build_demo(Path(sys.argv[1])); s.build(); r = s.prepare_release(); print(r['path'])")


def _tree(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


def test_same_input_rebuilds_identical_turtle_and_bundle(tmp_path):
    tests_dir = str(Path(__file__).parent)
    paths = []
    for i, seed in enumerate(("1", "4242")):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        out = subprocess.run([sys.executable, "-c", BUILD_SNIPPET, str(tmp_path / f"run{i}" / "demo-project"),
                              tests_dir], env=env, capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stderr
        paths.append(out.stdout.strip())
    assert _tree(paths[0]) == _tree(paths[1])  # byte-identical bundles from two separate processes
    # and a rebuild in place over the same inputs is byte-identical too
    svc = ApplicationService(Path(paths[0]).parents[1])
    before = svc.store.read_bytes("ontology/core.ttl")
    svc.build()
    assert svc.store.read_bytes("ontology/core.ttl") == before


def test_other_serializations_round_trip_isomorphic(demo):
    demo.build()
    g = rdflib.Graph().parse(demo.store.path("ontology/core.ttl"), format="turtle")
    for fmt in ("nt", "json-ld", "xml"):
        g2 = rdflib.Graph().parse(data=g.serialize(format=fmt), format=fmt)
        assert rdflib.compare.isomorphic(g, g2), fmt


def test_every_term_has_governance_annotations(demo):
    demo.build()
    g = rdflib.Graph().parse(demo.store.path("ontology/core.ttl"), format="turtle")
    gov = rdflib.Namespace("https://example.org/ob/gov/")
    for t in ("OB_0000001", "OB_0000002", "OB_0000003", "OB_0000004"):
        s = rdflib.URIRef("https://example.org/ob/" + t)
        for p in ("governanceStatus", "approvedBy", "approvalDate", "approvalEvent", "evidenceSource"):
            assert (s, gov[p], None) in g, (t, p)
        assert {o.language for o in g.objects(s, rdflib.RDFS.label)} == {"en", "fr"}


# ---------------------------------------------------------------- index (D5)
def test_deleting_the_index_preserves_results(demo):
    demo.build()
    rep1 = demo.check()
    st1 = demo.status()
    shutil.rmtree(demo.store.path(".obai"))
    svc = ApplicationService(demo.store.root)
    rep2 = svc.check()
    st2 = svc.status()
    assert st2["index"]["rebuilt"] is True
    st1.pop("index"), st2.pop("index")
    assert st1 == st2 and rep1 == rep2


# ---------------------------------------------------------------- sources (SRC-01/02)
def test_sources_are_untouched_and_anchors_verify(tmp_path):
    def snap():
        return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                for p in sorted(DEMO.rglob("*")) if p.is_file()}
    before = snap()
    svc = build_demo(tmp_path / "p")
    svc.prepare_release()
    assert snap() == before
    for p in svc._load_proposals():
        for ev in p["revisions"][-1]["evidence"]:
            assert svc.verify_anchor(ev["anchor"])


def test_reingest_is_idempotent_and_request_replay_returns_record(demo):
    from obai.provider import RecordedProvider
    rev = demo.store.revision()
    r = demo.register_source(str(DEMO / "sources/agent-a-manifest.md"), title="x", rights="reusable",
                             confidential=False, authority="primary", request_id="again")
    assert r["status"] == "unchanged"
    again = demo.run_extraction(RecordedProvider(DEMO / "recordings/term-extraction@1.json"), request_id="rerun")
    assert again["created"] == [] and again["revised"] == [] and len(again["reused"]) == 4
    replay = demo.run_extraction(RecordedProvider(DEMO / "recordings/term-extraction@1.json"), request_id="rerun")
    assert replay == again
    with pytest.raises(ObaiError) as e:
        demo.save_orsd(yaml.safe_load((DEMO / "inputs/orsd.yaml").read_text()), request_id="s", expected_revision=rev)
    assert e.value.code == "stale_revision"


def test_restricted_source_uses_private_pointer(demo):
    p4 = yaml.safe_load(demo.store.path("src/proposals/P-0004.yaml").read_text())
    ev = p4["revisions"][-1]["evidence"][0]
    assert ev["anchor"]["source"] == "SRC-002" and ev["quote_policy"] == "private-pointer"
    assert "CANARY" not in json.dumps(p4)
    run = yaml.safe_load(demo.store.path("runs/RUN-0001.yaml").read_text())
    assert run["provider"]["label"].startswith("RECORDED FIXTURE") and run["provider"]["network"] is False


# ---------------------------------------------------------------- release bundle (PUB-01 local part)
def test_bundle_verifies_and_has_no_leaks(demo):
    from obai.release import verify_bundle
    rel = demo.prepare_release()
    rep = verify_bundle(rel["path"])
    assert rep["ok"], rep["problems"]
    blob = b"".join(p.read_bytes() for p in Path(rel["path"]).rglob("*") if p.is_file())
    for needle in (b"CANARY-OBAI-7F3Q-RESTRICTED", b"/Users/", str(DEMO).encode(), b"background-note.md",
                   b"agent-a-manifest.md", str(demo.store.root).encode(), b"for background only"):
        assert needle not in blob, needle
    # tampering is detected
    Path(rel["path"], "ontology/core.ttl").write_text("tampered")
    assert verify_bundle(rel["path"])["ok"] is False


def test_leak_scan_blocks_restricted_text(demo):
    owner = fixture_owner(demo)
    demo.revise_proposal("P-0004", {"definitions": {"en": "Ref CANARY-OBAI-7F3Q-RESTRICTED."}}, request_id="leak")
    v = demo.group_view("terms/core")
    demo.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="leak-ok")
    with pytest.raises(ObaiError) as e:
        demo.prepare_release()
    assert e.value.code == "leak_detected"
    assert not demo.store.path("releases/0.1.0").exists()


def test_bundles_are_immutable(demo):
    demo.prepare_release()
    assert demo.prepare_release()["status"] == "unchanged"
    demo.revise_proposal("P-0001", {"labels": {"en": "agent revision record"}}, request_id="r")
    v = demo.group_view("terms/core")
    demo.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(demo), rationale="t",
                       request_id="r2")
    with pytest.raises(ObaiError) as e:
        demo.prepare_release()
    assert e.value.code == "conflict"


# ---------------------------------------------------------------- offline (simulated in-process)
def test_offline_in_process_no_socket_connects(tmp_path, monkeypatch):
    """Simulated isolation: any socket connect raises. The sandbox-exec run in scripts/check.sh is the stronger proof."""
    def boom(*a, **k):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    for k in [k for k in os.environ if k.startswith(("ANTHROPIC", "OPENAI"))]:
        monkeypatch.delenv(k)
    svc = build_demo(tmp_path / "p")
    assert svc.prepare_release()["status"] == "prepared"


# ---------------------------------------------------------------- requirements (REQ-01)
def test_orsd_missing_consumer_is_a_specific_finding(tmp_path):
    ApplicationService.init_project(tmp_path / "p", "x", "https://example.org/x/")
    svc = ApplicationService(tmp_path / "p")
    orsd = yaml.safe_load((DEMO / "inputs/orsd.yaml").read_text())
    orsd.pop("consumer")
    res = svc.save_orsd(orsd, request_id="o")
    assert [f["id"] for f in res["findings"]] == ["ORSD-F-CONSUMER"]
    reopened = ApplicationService(tmp_path / "p").orsd()
    assert reopened["use_cases"][0]["text"]["fr"].startswith("Le concepteur")


# ---------------------------------------------------------------- crash recovery (store journal only)
def test_interrupted_write_rolls_forward_after_commit_mark(tmp_path, obai_cmd, clean_env):
    svc = build_demo(tmp_path / "p", approve=False)
    rev = svc.store.revision()
    env = dict(clean_env, OBAI_TEST_CRASH_AFTER_COMMIT_MARK="proposal.revise")
    r = subprocess.run(obai_cmd + ["--project", str(svc.store.root), "proposal", "revise", "P-0001",
                                   "--label", "en=agent revision (crash test)"], env=env, capture_output=True,
                       text=True)
    assert r.returncode == 87
    assert any(svc.store.path("meta/txn").iterdir())
    svc2 = ApplicationService(svc.store.root)  # opening recovers
    assert svc2.store.revision() == rev + 1
    assert svc2.proposal_states()[0]["labels"]["en"] == "agent revision (crash test)"
    # an uncommitted journal is discarded
    junk = svc2.store.path("meta/txn/999999-junk/files")
    junk.mkdir(parents=True)
    (junk / "0").write_text("partial")
    svc3 = ApplicationService(svc.store.root)
    assert not svc3.store.path("meta/txn/999999-junk").exists() and svc3.store.revision() == rev + 1
    # files rolled forward by recovery are OntologyBuilder's own writes, not external edits
    assert svc3.store.external_changes() == []
    svc3.revise_proposal("P-0001", {"labels": {"en": "agent revision (after recovery)"}}, request_id="after-crash")
