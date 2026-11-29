"""0.1.56 (BACKLOG 18, 19, 31): the owner's one signature over source rights, quality rules and migration notes.
Model calls are SIMULATED (stub server). The 'agent' edits files and accepts its own edits (obai reconcile)."""
import json
from pathlib import Path

import pytest
import yaml
from conftest import build_demo
from softkey import SoftKey, enroll, sign_flow, sign_safeguards

from obai import providers as P
from obai.service import ApplicationService
from obai.testing import accept_safeguards, fixture_owner
from obai.util import ObaiError
from test_providers import SECRETS, Stub, stub  # noqa: F401

REG = "sources/registry.tsv"
SHAPE = ("@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <https://example.org/s/> .\n"
         "ex:Any a sh:NodeShape ; sh:targetNode ex:nothing .\n")


def _edit(svc, rel, old, new, rid):
    """An edit made outside OntologyBuilder, then accepted by the process that made it."""
    p = svc.store.path(rel)
    text = p.read_text()
    assert old in text
    p.write_text(text.replace(old, new, 1))
    svc.reconcile(request_id=rid)


def _cloud(svc):
    prov = P.Provider("claude", secrets=SECRETS)
    plan = svc.plan_run(prov, budget_usd=1.0)
    return prov, plan, {"plan_digest": plan["plan_digest"], "provider": "claude", "model": prov.model,
                        "budget_usd": 1.0}


def _refused(call, *words):
    with pytest.raises(ObaiError) as e:
        call()
    assert e.value.code == "policy_denied", e.value
    for w in (*words, "obai safeguards sign"):
        assert w in e.value.message, e.value.message
    return e.value


def test_widened_rights_never_reach_a_cloud_run(tmp_path, stub):
    svc = build_demo(tmp_path / "p")
    prov, plan, params = _cloud(svc)
    ev = svc.authorize_run(plan, fixture_owner(svc), request_id="before")["event"]  # rights as signed
    _edit(svc, REG, "identifiers-only\tyes", "reusable\tno", "agent-accepts")
    sent = len(Stub.bodies)
    _refused(lambda: svc.statement_for("run", **params), "a cloud run", "source rights have changed")  # before Touch ID
    _refused(lambda: svc.authorize_run(plan, fixture_owner(svc), request_id="a"), "a cloud run")
    err = _refused(lambda: svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="r"), "a cloud run")
    assert err.details["safeguards"]["rights"] == [{"item": "SRC-002@1", "change": "changed",
                                                    "fields": ["confidential", "rights"]}]
    assert len(Stub.bodies) == sent and not svc.store.exists(f"runs/claims/{ev}.yaml")
    _edit(svc, REG, "reusable\tno\tinternal", "identifiers-only\tyes\tinternal", "restored")  # as signed again
    assert svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="r2")["status"] == "merged"


def test_signed_rights_do_not_pass_to_new_content_or_new_sources(tmp_path, stub):
    svc = build_demo(tmp_path / "p")
    f = tmp_path / "open.md"
    f.write_text("# Note\n\nPublic paragraph one.\n")
    add = lambda rid: svc.register_source(str(f), title="Open", rights="reusable", confidential=False,  # noqa: E731
                                          authority="primary", request_id=rid)
    sid = add("s1")["source"]
    assert svc.safeguards_status()["parts"]["rights"]["changes"] == [
        {"item": f"{sid}@1", "change": "added", "fields": []}]
    accept_safeguards(svc, fixture_owner(svc))
    f.write_text("# Note\n\nConfidential paragraph at the same path.\n")
    assert add("s2")["revision"] == 2
    _refused(lambda: _cloud(svc) and svc.statement_for("run", **_cloud(svc)[2]), "source rights have changed")
    # the same, with the new hash written over the signed row
    accept_safeguards(svc, fixture_owner(svc))
    signed_sha = svc.safeguards_status()["state"]["rights"][f"{sid}@2"]["sha256"]
    _edit(svc, REG, signed_sha, "0" * 64, "sha-swap")
    assert svc.safeguards_status()["parts"]["rights"]["changes"] == [
        {"item": f"{sid}@2", "change": "changed", "fields": ["sha256"]}]


@pytest.mark.parametrize("what", ["title", "removed", "permission"])
def test_renaming_removing_or_changing_one_permission_needs_a_new_signature(tmp_path, what):
    svc = build_demo(tmp_path / "p")
    if what == "title":
        _edit(svc, REG, "Background note", "Public press release", "e")
    elif what == "permission":
        _edit(svc, REG, "\tlocal\tno", "\tlocal\tyes", "e")
    else:
        p = svc.store.path(REG)
        p.write_text("".join(ln for ln in p.read_text().splitlines(True) if not ln.startswith("SRC-002")))
        svc.reconcile(request_id="e")
    _refused(svc.prepare_release, "a release", "source rights have changed")


@pytest.mark.parametrize("change", ["weakened", "deleted", "added"])
def test_quality_rules_are_bound_to_the_signature(tmp_path, change):
    svc = build_demo(tmp_path / "p")
    shape = svc.store.path("shapes/rules.ttl")
    shape.parent.mkdir(exist_ok=True)
    shape.write_text(SHAPE)
    svc.reconcile(request_id="mine")
    _refused(svc.prepare_release, "quality rules (shapes/) have changed")  # never signed for this project
    accept_safeguards(svc, fixture_owner(svc))
    if change == "weakened":
        shape.write_text(SHAPE.replace("sh:targetNode ex:nothing", "sh:deactivated true"))
    elif change == "deleted":
        shape.unlink()
    else:
        shape.with_name("more.ttl").write_text(SHAPE)
    _refused(svc.prepare_release, "quality rules")  # even before the edit is accepted
    svc.reconcile(request_id="agent")
    _refused(svc.prepare_release, "quality rules")
    assert not svc.store.path("releases/0.1.0").exists()
    accept_safeguards(svc, fixture_owner(svc))
    assert svc.prepare_release()["status"] == "prepared"


def test_one_signature_covers_everything_and_stays_out_of_the_release(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    key = SoftKey()
    sign_flow(svc, key)
    _refused(svc.prepare_release, "source rights have never been signed")
    for rel, text in (("shapes/rules.ttl", SHAPE), ("docs/migrations/0.1.0.md", "# Note\n")):
        svc.store.path(rel).parent.mkdir(parents=True, exist_ok=True)
        svc.store.path(rel).write_text(text)
    svc.reconcile(request_id="mine")
    n = len(svc.events())
    res = sign_safeguards(svc, key)
    assert len(svc.events()) == n + 1 and svc.safeguards_status()["ok"] and svc.event_problems() == []
    bundle = Path(svc.prepare_release()["path"])
    from obai.release import verify_bundle
    rep = verify_bundle(bundle)
    assert rep["ok"] and rep["signatures"]["checked"] == 4  # the same four decisions as before
    blob = b"".join(p.read_bytes() for p in bundle.rglob("*") if p.is_file())
    assert b"safeguards" not in blob and b"Background note" not in blob and res["event"].encode() not in blob


def test_only_the_owners_signature_over_what_was_shown_counts(tmp_path):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    key = SoftKey()
    sign_flow(svc, key)
    dg = svc.safeguards_status()["digest"]
    st = svc.statement_for("safeguards", digest=dg)
    for kw in ({}, {"signature": SoftKey().sign(st["statement"].encode()), "prev": st["prev"]},
               {"authority": object()}):
        with pytest.raises(ObaiError) as e:
            svc.accept_safeguards(dg, request_id="agent", **kw)
        assert e.value.code == "policy_denied"
    good = key.sign(st["statement"].encode())
    _edit(svc, REG, "identifiers-only\tyes", "reusable\tno", "agent")  # between the prompt and the decision
    for shown in (dg, svc.safeguards_status()["digest"]):
        with pytest.raises(ObaiError) as e:
            svc.accept_safeguards(shown, signature=good, prev=st["prev"], request_id=f"late-{shown[:6]}")
        assert e.value.code in ("conflict", "policy_denied")
    with pytest.raises(ObaiError):
        svc.statement_for("safeguards", digest=dg)  # nothing to sign for a state that is gone
    assert svc.signed_safeguards() is None


@pytest.mark.parametrize("tamper", ["content", "digests", "both", "missing"])
def test_a_tampered_signature_event_signs_nothing(tmp_path, tamper):
    svc = build_demo(tmp_path / "p", approve=False, fixture=False)
    key = SoftKey()
    sign_flow(svc, key)
    ev = svc.store.path(f"reviews/events/{sign_safeguards(svc, key)['event']}.yaml")
    rec = yaml.safe_load(ev.read_text())
    if tamper in ("content", "both"):
        rec["content"]["rights"]["SRC-002@1"].update(rights="reusable", confidential="no")
    if tamper in ("digests", "both"):
        rec["safeguards"] = svc._safeguards_digests(rec["content"]) if tamper == "both" else {
            **rec["safeguards"], "rights": "0" * 64}
    if tamper == "missing":
        del rec["content"]
    ev.write_text(yaml.safe_dump(rec))
    again = ApplicationService(svc.store.root)
    assert again.event_problems() and again.signed_safeguards() is None
    with pytest.raises(ObaiError) as e:
        again.prepare_release()
    assert e.value.code == "policy_denied"


def test_a_change_during_the_release_stops_it(tmp_path, monkeypatch):
    svc = build_demo(tmp_path / "p")
    shape = svc.store.path("shapes/rules.ttl")
    shape.parent.mkdir(exist_ok=True)
    shape.write_text(SHAPE.replace("sh:targetNode", "sh:deactivated true ; sh:targetNode"))  # weaker, unsigned
    real = svc.check

    def check(*a, **k):
        rep = real(*a, **k)
        shape.unlink()  # back to the signed state before the final check
        return rep
    monkeypatch.setattr(svc, "check", check)
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "conflict" and "changed during the release" in e.value.message


def test_a_project_with_nothing_to_sign_needs_no_signature(tmp_path):
    ApplicationService.init_project(tmp_path / "e", "Empty", "https://example.org/e/", fixture=True)
    svc = ApplicationService(tmp_path / "e")
    svc.register_url("https://example.invalid/lead", title="A lead", rights="unknown", acquire=False, request_id="l")
    assert svc.safeguards_status()["ok"] is True  # a lead has no content
    assert svc.require_safeguards(("rights", "shapes", "notes"), "a release")["rights"] == {}


def test_signing_changes_no_plan_and_local_runs_need_none(tmp_path, stub):
    svc = build_demo(tmp_path / "p", approve=False)
    local = P.Provider("omlx", secrets=SECRETS)
    before = (svc.plan_run(local)["plan_digest"], _cloud(svc)[1]["plan_digest"], svc.corpus_digest())
    assert svc.start_run(local, merge=False, request_id="unsigned")["status"] == "completed"
    accept_safeguards(svc, fixture_owner(svc))
    assert before == (svc.plan_run(local)["plan_digest"], _cloud(svc)[1]["plan_digest"], svc.corpus_digest())


def test_a_frozen_benchmark_stays_frozen_and_independent_after_signing(tmp_path, stub):
    from test_benchmark import REF
    ref = tmp_path / "ref"
    ref.mkdir()
    (ref / "ex-core.ttl").write_text(REF, encoding="utf-8")
    src = tmp_path / "a.md"
    src.write_text("# Agents\n\nAgent A revision 1 declares skill S release 2 as a dependency.\n")
    ApplicationService.init_project(tmp_path / "ws", "bench", "https://example.org/b/", data_origin="synthetic")
    svc = ApplicationService(tmp_path / "ws")
    svc.benchmark_init(str(ref), ["core"], [str(src)], rights="reusable", name="synthetic", request_id="b")
    run = svc.start_run(P.Provider("omlx", secrets=SECRETS), merge=False, request_id="r")
    frozen = {p: svc.store.read_bytes(p) for p in svc.store.list("benchmark")}
    key = SoftKey()
    svc.enroll_owner_key(key.public_key, key.sign(svc.enroll_statement(key.public_key)), request_id="en")
    sign_safeguards(svc, key)
    assert svc.benchmark_frozen_problems() == []
    assert svc.benchmark_manifest()["independent"] is True and svc.benchmark_manifest()["tuning_log"] == []
    assert {p: svc.store.read_bytes(p) for p in frozen} == frozen
    assert svc.benchmark_align(run["run"], request_id="al", semantic=False)["independent"] is True


def test_an_engine_that_does_not_know_the_event_does_not_open_the_project(tmp_path, monkeypatch):
    from obai import store
    svc = build_demo(tmp_path / "p", approve=False)
    assert svc.config()["schema_version"] == 3  # unchanged until the first signature
    accept_safeguards(svc, fixture_owner(svc))
    assert svc.config()["schema_version"] == 4 and svc.store.external_changes() == []
    monkeypatch.setattr(store, "SCHEMA_VERSION", 3)  # what 0.1.55 and earlier know
    with pytest.raises(ObaiError) as e:
        ApplicationService(svc.store.root)
    assert e.value.code == "unsupported_construct" and "newer" in e.value.message


def test_the_command_shows_everything_and_asks_nothing_when_there_is_nothing_to_sign(tmp_path, capsys):
    from obai import cli
    svc = build_demo(tmp_path / "p")
    _edit(svc, REG, "Background note", "Evil\x1b[2Jnote", "e")
    text = cli._print_safeguards(svc.safeguards_status())
    assert "\x1b" not in text and "Evil?[2Jnote" in text and "<- changed (title)" in text
    accept_safeguards(svc, fixture_owner(svc))
    assert cli.main(["--project", str(svc.store.root), "--json", "safeguards", "sign"]) == 0
    assert "nothing to sign" in json.loads(capsys.readouterr().out)["safeguards"]


# 0.1.62 (BACKLOG 72): scripts/live-run.sh cloud, read as text; the script itself is never run here
REPO = Path(__file__).resolve().parents[2]


def _cloud_steps(script: str) -> list[str]:
    cloud = script.split('if [[ "$MODE" == local ]]; then', 1)[1].split("\nelse\n", 1)[1].split("\nfi\n", 1)[0]
    lines = [ln.strip() for ln in cloud.splitlines()]
    return [s for ln in lines for s in ("owner enroll", "safeguards sign", "extract --provider claude")
            if ln.startswith('"$OBAI" --project "$OUT" ' + s)]


def test_the_live_cloud_script_signs_the_rights_before_the_paid_run():
    script = (REPO / "scripts/live-run.sh").read_text()
    wanted = ["owner enroll", "safeguards sign", "extract --provider claude"]
    assert _cloud_steps(script) == wanted
    line = '  "$OBAI" --project "$OUT" safeguards sign\n'
    assert script.count(line) == 1 and _cloud_steps(script.replace(line, "")) != wanted  # control


def test_a_new_project_can_authorize_a_cloud_run_only_after_the_rights_are_signed(tmp_path, stub):
    """The same project steps as the script, with a software test key and the stub server (SIMULATED)."""
    ApplicationService.init_project(tmp_path / "live", "Live", "https://example.org/live/")
    svc = ApplicationService(tmp_path / "live")
    demo = REPO / "examples/dependency-demo/sources"
    svc.register_source(str(demo / "agent-a-manifest.md"), title="Agent A manifest", rights="reusable",
                        confidential=False, authority="primary", request_id="s1")
    svc.register_source(str(demo / "background-note.md"), title="Background note", rights="identifiers-only",
                        confidential=True, authority="primary", request_id="s2")
    svc.register_root(str(REPO / "examples/corpus-demo"), rights="reusable", confidential=False, authority="primary",
                      request_id="s3")
    key = SoftKey()
    enroll(svc, key)
    prov, plan, params = _cloud(svc)
    _refused(lambda: svc.statement_for("run", **params), "a cloud run", "source rights have never been signed")
    sign_safeguards(svc, key)
    st = svc.statement_for("run", **params)
    auth = svc.authorize_run(plan, signature=key.sign(st["statement"].encode()), prev=st["prev"], request_id="auth")
    assert Stub.bodies == []  # nothing is sent before the run starts
    res = svc.start_run(prov, budget_usd=1.0, authorization=auth["event"], merge=False, request_id="run")
    assert res["status"] == "completed" and len(Stub.bodies) == plan["passages"]["planned"]
    assert svc.event_problems() == []
