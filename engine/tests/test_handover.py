"""0.1.57 (BACKLOG 12): the owner key moves to a new Mac with both keys' signatures. Software keys stand in for the
Secure Enclave. There is no path without the old key."""
import json
import shutil
from pathlib import Path

import pytest
import yaml
from conftest import REPO, build_demo
from softkey import SoftKey, approve_group, sign_flow, sign_safeguards
from test_acceptance import _pty_approve

from obai.ownerkey import fingerprint
from obai.release import verify_bundle
from obai.service import ApplicationService
from obai.util import ObaiError, sha256_bytes


def _project(tmp_path, name="p"):
    svc, old = build_demo(tmp_path / name, approve=False, fixture=False), SoftKey()
    sign_flow(svc, old)
    sign_safeguards(svc, old)
    return svc, old


def _hand_over(svc, old, new, request_id="h", **override):
    st = svc.statement_for("handover", public_key=new.public_key)
    msg = st["statement"].encode()
    kw = {"public_key": new.public_key, "new_key_signature": new.sign(msg), "signature": old.sign(msg),
          "prev": st["prev"], "origin": "software test key", **override}
    return svc.hand_over_owner_key(**kw, request_id=request_id)


def _change(svc, text, rid):
    svc.revise_proposal("P-0003", {"labels": {"fr": text}}, request_id=rid)


def test_the_new_key_decides_from_then_on_and_old_decisions_stay_valid(tmp_path):
    svc, old = _project(tmp_path)
    new = SoftKey()
    before = [e["id"] for e in svc.valid_events()]
    res = _hand_over(svc, old, new)
    assert res["old_fingerprint"] == fingerprint(old.public_key) and res["fingerprint"] == fingerprint(new.public_key)
    assert svc.owner_key()["fingerprint"] == fingerprint(new.public_key)
    assert [e["id"] for e in svc.valid_events()] == [*before, res["event"]] and svc.event_problems() == []
    assert svc.config()["schema_version"] == 5
    _change(svc, "déclare comme dépendance", "r1")
    with pytest.raises(ObaiError) as e:
        approve_group(svc, old, "old-key")
    assert e.value.code == "policy_denied"
    approve_group(svc, new, "new-key")
    svc.build()
    bundle = Path(svc.prepare_release()["path"])
    rep = verify_bundle(bundle)
    assert rep["ok"], rep["problems"]
    assert rep["signatures"] == {"checked": 5, "valid": 5, "handovers": 1,
                                 "owner_key_fingerprint": fingerprint(new.public_key)}
    third = SoftKey()
    _hand_over(svc, new, third, "h2")  # and again
    _change(svc, "déclare dépendre de", "r2")
    approve_group(svc, third, "third-key")
    svc.set_version("0.2.0", request_id="v")
    rep = verify_bundle(svc.prepare_release()["path"])
    assert rep["ok"] and rep["signatures"]["handovers"] == 2 and rep["signatures"]["valid"] == 6


def test_both_signatures_over_this_project_and_history_are_required(tmp_path):
    svc, old = _project(tmp_path)
    other, other_key = _project(tmp_path, "other")
    agent, new = SoftKey(), SoftKey()
    msg = svc.statement_for("handover", public_key=new.public_key)["statement"].encode()
    foreign = other.statement_for("handover", public_key=new.public_key)["statement"].encode()
    n = len(svc.events())
    for i, override in enumerate([
            {"signature": agent.sign(msg)}, {"signature": new.sign(msg)},          # not the key in force
            {"signature": None}, {"signature": ""}, {"new_key_signature": ""},     # one signature missing
            {"new_key_signature": agent.sign(msg)}, {"new_key_signature": old.sign(msg)},
            {"new_key_signature": new.sign(foreign), "signature": old.sign(foreign)},  # another project
            {"public_key": agent.public_key}]):                                     # signed for another key
        with pytest.raises(ObaiError) as e:
            _hand_over(svc, old, new, f"bad-{i}", **override)
        assert e.value.code == "policy_denied", override
    assert len(svc.events()) == n and svc.owner_key()["fingerprint"] == fingerprint(old.public_key)
    st = svc.statement_for("handover", public_key=new.public_key)
    _change(svc, "x", "r")
    approve_group(svc, old, "meanwhile")  # the history moved on since the request
    with pytest.raises(ObaiError) as e:
        svc.hand_over_owner_key(new.public_key, new.sign(st["statement"].encode()), prev=st["prev"],
                                signature=old.sign(st["statement"].encode()), request_id="late")
    assert e.value.code == "conflict"
    fx = build_demo(tmp_path / "fx")  # the scripted fixture owner has no key to hand over
    with pytest.raises(ObaiError) as e:
        fx.statement_for("handover", public_key=new.public_key)
    assert e.value.code == "missing_dependency"


def test_a_key_is_never_used_twice_and_enrolment_stays_closed(tmp_path):
    svc, old = _project(tmp_path)
    new = SoftKey()
    with pytest.raises(ObaiError):
        _hand_over(svc, old, old, "self")
    _hand_over(svc, old, new)
    with pytest.raises(ObaiError) as e:
        _hand_over(svc, new, old, "back")
    assert e.value.code == "conflict"
    agent = SoftKey()
    with pytest.raises(ObaiError) as e:  # losing the key opens no other door
        svc.enroll_owner_key(agent.public_key, agent.sign(svc.enroll_statement(agent.public_key)), request_id="again")
    assert e.value.code == "conflict"


@pytest.mark.parametrize("forge", ["no-old-signature", "old-signs-itself", "fixture", "wrong-fingerprint", "old-after"])
def test_forged_events_never_change_the_key(tmp_path, forge):
    svc, old = _project(tmp_path)
    agent = SoftKey()
    if forge == "old-after":  # a genuine handover, then a decision by the old key written straight to disk
        _hand_over(svc, old, agent)
    ev_dir = svc.store.path("reviews/events")
    files = sorted(ev_dir.glob("*.yaml"))
    prev, eid = sha256_bytes(files[-1].read_bytes()), f"EV-{len(files) + 1:04d}"
    if forge == "old-after":
        body, etype = svc.safeguards_body(svc.safeguards_status()["digest"]), "safeguards.accept"
    else:
        etype = "owner.handover"
        body = {"old_key": fingerprint(old.public_key), "public_key": agent.public_key,
                "fingerprint": fingerprint(agent.public_key), "origin": "x"}
    msg = svc._statement(etype, prev, **svc._statement_fields(etype, body))
    rec = {"id": eid, "type": etype, "prev": prev, **body, "project_revision": 1, "time": "2026-11-29T00:00:00Z",
           "rationale": "", "signature": agent.sign(msg), "new_key_signature": agent.sign(msg),
           "reviewer": {"name": "x", "authority": "owner-key-signed", "key": fingerprint(old.public_key)}}
    if forge == "old-after":
        rec["signature"] = old.sign(msg)
    elif forge == "old-signs-itself":
        rec["reviewer"]["key"] = rec["old_key"] = fingerprint(agent.public_key)
    elif forge == "fixture":
        rec["reviewer"] = {"name": "x", "authority": "fixture-scripted"}
    elif forge == "wrong-fingerprint":
        rec.update(fingerprint=fingerprint(old.public_key), signature=old.sign(msg))
    (ev_dir / f"{eid}.yaml").write_text(yaml.safe_dump(rec))
    again = ApplicationService(svc.store.root)
    assert [p["event"] for p in again.event_problems()] == [eid]
    want = agent if forge == "old-after" else old
    assert again.owner_key()["fingerprint"] == fingerprint(want.public_key)
    with pytest.raises(ObaiError) as e:
        again.build()
    assert e.value.code == "policy_denied"


def _tampered(bundle, tmp_path, name, edit):
    dst = tmp_path / name
    shutil.copytree(bundle, dst)
    f = dst / "approvals/approvals.json"
    d = json.loads(f.read_text())
    edit(d)
    f.write_text(json.dumps(d))
    return [p for p in verify_bundle(dst)["problems"] if "checksum" not in p]


def test_a_consumer_checks_the_whole_key_history(tmp_path):
    svc, old = _project(tmp_path)
    plain = json.loads((Path(svc.prepare_release()["path"]) / "approvals/approvals.json").read_text())
    assert set(plain) == {"owner_key", "signed_approvals", "unsigned_approvals"}  # unchanged without a handover
    new, agent = SoftKey(), SoftKey()
    _hand_over(svc, old, new)
    _change(svc, "x", "r")
    approve_group(svc, new, "g")
    svc.set_version("0.2.0", request_id="v")
    bundle = Path(svc.prepare_release()["path"])
    assert verify_bundle(bundle)["ok"]
    last = len(json.loads((bundle / "approvals/approvals.json").read_text())["signed_approvals"]) - 1

    def old_key_after(d):
        a = d["signed_approvals"][last]
        a["signature"] = old.sign(a["statement"].encode())

    def swap_new_key(d):
        d["owner_key"] = d["owner_keys"][1] = {**d["owner_keys"][1], "public_key": agent.public_key,
                                               "fingerprint": fingerprint(agent.public_key)}
    cases = {
        "old-key-after": (old_key_after, "approval signature invalid"),
        "bad-old-sig": (lambda d: d["handovers"][0].update(signature=agent.sign(b"x")), "handover invalid"),
        "bad-new-sig": (lambda d: d["handovers"][0].update(new_key_signature=agent.sign(b"x")), "handover invalid"),
        "swapped-key": (swap_new_key, "handover invalid"),
        "no-handover": (lambda d: d.update(handovers=[]), "incomplete"),
        "history-removed": (lambda d: (d.pop("handovers"), d.pop("owner_keys")), "approval signature invalid"),
        "other-current": (lambda d: d["owner_key"].update(public_key=agent.public_key), "does not end with"),
        "damaged": (lambda d: d["handovers"][0].update(statement="{"), "damaged"),
        "later-event": (lambda d: (d["handovers"][0].update(event="EV-9999"),
                                   d["owner_keys"][1].update(event="EV-9999")), "approval signature invalid"),
    }
    for name, (edit, problem) in cases.items():
        problems = _tampered(bundle, tmp_path, name, edit)
        assert any(problem in p for p in problems), (name, problems)


def test_two_macs_hand_over_from_the_command_line(tmp_path, clean_env):
    """Two software keys and two copies of the project stand in for the two Macs, at real terminal prompts."""
    helper = str(REPO / "tools/testing/soft-owner-key")
    svc = build_demo(tmp_path / "old-mac", approve=False, fixture=False)
    mac = {n: dict(clean_env, OBAI_OWNER_KEY_HELPER=helper, OBAI_OWNER_KEY_FILE=str(tmp_path / f"{n}.pem"))
           for n in ("old", "new")}
    obai = str(REPO / ".venv/bin/obai")
    import subprocess

    def run(env, *args):
        r = subprocess.run([obai, "--json", *args], env=env, capture_output=True, text=True)
        return json.loads(r.stdout) if r.returncode == 0 else json.loads(r.stderr)
    old_p, new_p = ["--project", str(svc.store.root)], ["--project", str(tmp_path / "new-mac")]
    for env in mac.values():
        run(env, "owner", "create-key")
    fp = {n: run(env, *old_p, "owner", "show")["local_fingerprint"] for n, env in mac.items()}
    plain = {n: f.replace(":", "") for n, f in fp.items()}
    assert _pty_approve([obai, *old_p, "owner", "enroll"], plain["old"][:8], mac["old"])["code"] == 0
    req = tmp_path / "request.json"
    refused = run(mac["old"], *old_p, "owner", "handover-approve", str(req))
    assert refused["error"] == "schema_validation"  # no request yet
    shutil.copytree(tmp_path / "old-mac", tmp_path / "new-mac")
    assert run(mac["old"], *new_p, "owner", "handover-request", str(req))["error"] == "conflict"  # the wrong Mac
    r = _pty_approve([obai, *new_p, "owner", "handover-request", str(req)], plain["new"][:8], mac["new"])
    assert r["code"] == 0 and fp["new"] in r["out"] and fp["old"] in r["out"], r["out"]
    assert ApplicationService(tmp_path / "new-mac").owner_key()["fingerprint"] == fp["old"]  # nothing changed yet
    assert run(mac["new"], *old_p, "owner", "handover-approve", str(req))["error"] == "policy_denied"  # the wrong Mac
    wrong = _pty_approve([obai, *old_p, "owner", "handover-approve", str(req)], "deadbeef", mac["old"])
    assert wrong["code"] == 2 and ApplicationService(svc.store.root).owner_key()["fingerprint"] == fp["old"]
    bad = tmp_path / "tampered.json"
    bad.write_text(json.dumps({**json.loads(req.read_text()), "public_key": SoftKey().public_key}))
    assert run(mac["old"], *old_p, "owner", "handover-approve", str(bad))["error"] == "policy_denied"
    ok = _pty_approve([obai, *old_p, "owner", "handover-approve", str(req)], plain["new"][:8], mac["old"])
    assert ok["code"] == 0 and fp["new"] in ok["out"], ok["out"]
    done = ApplicationService(svc.store.root)
    assert done.owner_key()["fingerprint"] == fp["new"] and done.event_problems() == []
    assert run(mac["new"], *old_p, "owner", "show")["matches_this_mac"] is True
    assert run(mac["old"], *old_p, "owner", "handover-approve", str(req))["error"] == "policy_denied"  # only once
