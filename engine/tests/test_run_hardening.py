"""Increment C hardening (0.1.20): single-use authorizations, model free text kept out of tracked files,
reasoning-only answers, and aborting on configuration errors. Model calls are SIMULATED (stub server)."""
import json

import pytest

import test_providers as T
from obai import providers as P
from obai.util import ObaiError
from test_providers import CANARY, SECRETS, Stub, authorize, demo, stub  # noqa: F401


def test_an_authorization_covers_one_run_only(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    ev, _ = authorize(svc, prov, 1.0)
    first = svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="one")
    sent = len(Stub.bodies)
    with pytest.raises(ObaiError) as e:
        svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="two")
    assert e.value.code == "policy_denied" and first["run"] in e.value.message
    assert len(Stub.bodies) == sent  # nothing sent on the replay


def test_resume_under_a_fresh_signature_rebinds_and_keeps_the_total_cap(tmp_path, stub):
    """The app signs again on every start, resume included."""
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    ev, _ = authorize(svc, prov, 1.0)

    def stop_after_two(done, total):
        if done == 2:
            svc.cancel_run("RUN-0002")
    res = svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="c1", progress=stop_after_two)
    assert res["status"] == "cancelled"
    state_p = svc.store.path(svc._run_dir("RUN-0002")) / "state.json"
    spent_before = json.loads(state_p.read_text())["spent_usd"]
    assert spent_before > 0
    plan = svc.plan_run(prov, budget_usd=1.0)
    from obai.testing import fixture_owner
    ev2 = svc.authorize_run(plan, fixture_owner(svc), request_id="auth-2")["event"]
    done = svc.start_run(prov, budget_usd=1.0, authorization=ev2, run_id="RUN-0002", request_id="c2")
    assert done["status"] == "merged"
    st = json.loads(state_p.read_text())
    assert st["authorization"] == ev2 and ev in st["authorizations"] and st["spent_usd"] > spent_before
    for e in (ev, ev2):  # neither can start another run
        with pytest.raises(ObaiError) as x:
            svc.start_run(prov, budget_usd=1.0, authorization=e, request_id="again-" + e)
        assert x.value.code == "policy_denied"


def _echo(monkeypatch):
    orig = T._candidates

    def echo(text):
        out = orig(text)
        out["unresolved"] = [{"text": text, "reason": "echo " + text}]
        canary_word = next((w for w in text.split() if "CANARY" in w), text)
        out["candidates"].append(
            {"name": "EchoTerm", "kind": "class", "labels": {"en": "echo term", "fr": "terme écho"},
             "definitions": {"en": text, "fr": canary_word}, "relation": "context", "confidence": "low",
             "rationale": text, "domain": text})
        for c in out["candidates"]:
            c["rationale"] = text
        return out
    monkeypatch.setattr(T, "_candidates", echo)


def test_model_echo_of_restricted_text_stays_private(tmp_path, stub, monkeypatch):
    _echo(monkeypatch)
    svc = demo(tmp_path)
    res = svc.run_extraction(P.Provider("omlx", secrets=SECRETS), request_id="echo")
    root = svc.store.root
    hits = sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if p.is_file() and CANARY in p.read_text(errors="ignore"))
    assert hits and all(h.startswith("private/") for h in hits), hits
    assert res
    assert "[withheld: from non-quotable" in "".join(p.read_text() for p in (root / "runs").glob("*.yaml"))


def test_reasoning_only_answer_aborts_with_a_clear_message(tmp_path, stub):
    Stub.mode = "reasoning_only"
    svc = demo(tmp_path)
    res = svc.start_run(P.Provider("omlx", secrets=SECRETS), request_id="think", merge=False)
    assert res["status"] == "aborted" and len(Stub.bodies) == 1
    state = json.loads((svc.store.path(svc._run_dir(res["run"])) / "state.json").read_text())
    assert "model without thinking" in state["failures"][0]["message"]
    run_yaml = list((svc.store.root / "runs").glob("*.yaml"))
    assert all("thinking off" not in p.read_text() for p in run_yaml)


@pytest.mark.parametrize("pid", ["omlx", "claude", "google"])
def test_a_configuration_error_aborts_after_the_first_call(tmp_path, stub, pid):
    Stub.mode = "status:400"
    svc = demo(tmp_path)
    prov = P.Provider(pid, secrets=SECRETS)
    kw = {}
    if pid == "claude":
        ev, _ = authorize(svc, prov, 1.0)
        kw = {"budget_usd": 1.0, "authorization": ev}
    elif pid == "google":
        kw = {"budget_usd": 1.0, "price_override": {"input": 0.1, "output": 0.5}}
        try:
            plan = svc.plan_run(prov, **kw)
        except ObaiError:
            pytest.skip("no price route for google in this build")
        from obai.testing import accept_safeguards, fixture_owner
        accept_safeguards(svc, fixture_owner(svc))
        kw["authorization"] = svc.authorize_run(plan, fixture_owner(svc), request_id="auth-g")["event"]
    try:
        res = svc.start_run(prov, request_id="cfg", merge=False, **kw)
    except ObaiError as e:
        assert e.code in ("unavailable_provider", "policy_denied")
        res = None
    assert len(Stub.bodies) == 1, f"{len(Stub.bodies)} requests sent"
    if res:
        assert res["status"] == "aborted"


def test_probe_works_without_a_model(tmp_path, stub, monkeypatch):
    s = json.loads(open(__import__("os").environ["OBAI_SETTINGS_FILE"]).read())
    s["providers"]["omlx"].pop("model")
    open(__import__("os").environ["OBAI_SETTINGS_FILE"], "w").write(json.dumps(s))
    out = P.Provider("omlx", secrets=SECRETS, require_model=False).probe()
    assert "stub-model" in json.dumps(out)


def test_cli_extract_on_a_local_provider_in_process(tmp_path, stub, monkeypatch, capsys):
    """`obai extract --provider ollama --yes` end to end through the CLI (stub server; no tty)."""
    import os
    from obai import cli
    s = json.loads(open(os.environ["OBAI_SETTINGS_FILE"]).read())
    s["providers"]["ollama"] = {"base_url": stub + "/v1"}
    open(os.environ["OBAI_SETTINGS_FILE"], "w").write(json.dumps(s))
    monkeypatch.setattr(P, "Keychain", lambda *a, **k: SECRETS)
    svc = demo(tmp_path)
    root = str(svc.store.root)
    assert cli.main(["providers", "probe", "ollama"]) == 0  # no model set yet
    assert cli.main(["providers", "configure", "ollama", "--model", "stub-model"]) == 0
    capsys.readouterr()
    assert cli.main(["--project", root, "--json", "extract", "--provider", "ollama"]) == 2  # no tty, no --yes
    assert "--yes" in capsys.readouterr().err and not Stub.bodies
    assert cli.main(["--project", root, "--json", "--request-id", "x1", "extract", "--provider", "ollama",
                     "--yes"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "merged" and Stub.bodies


def test_leak_scan_with_a_lead_and_with_an_unavailable_restricted_source(tmp_path):
    svc = demo(tmp_path, approve=True)
    svc.register_url("https://example.invalid/lead", title="A lead", rights="unknown", acquire=False,
                     request_id="lead")
    svc.prepare_release()  # a lead has no text: nothing to scan, nothing blocks
    src = tmp_path / "gone.md"
    src.write_text("# Note\n\nRestricted paragraph that is not retained by the project at all.\n")
    svc.register_source(str(src), title="Gone", rights="unknown", confidential=False, authority="secondary",
                        request_id="gone")
    src.unlink()
    svc.revise_proposal("P-0001", {"labels": {"en": "agent revision record"}}, request_id="r")
    from obai.testing import fixture_owner
    v = svc.group_view("terms/core")
    svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t",
                      request_id="ok")
    from obai.testing import accept_safeguards
    accept_safeguards(svc, fixture_owner(svc))
    with pytest.raises(ObaiError) as e:
        svc.prepare_release()
    assert e.value.code == "leak_detected" and "cannot scan" in e.value.message


# 0.1.43 (BACKLOG 32)
PASSAGE_32 = "L’agent déclare une dépendance : chaque révision publiée doit citer sa source, sans exception."


@pytest.mark.parametrize("text,copied", [
    (PASSAGE_32, True),
    ("L'AGENT DECLARE UNE DEPENDANCE; chaque revision publiee doit citer sa source", True),  # accents, punctuation
    ("chaque révision\npubliée -- doit citer, sa source sans exception !", True),
    ("doit citer sa source", True),                                             # short, but whole in the passage
    ("source", False),
    ("Une révision qui nomme le document dont elle provient.", False),          # own wording
])
def test_copying_is_found_whatever_the_accents_and_punctuation(text, copied):
    from obai.runs_merge import _copies
    assert _copies(text, PASSAGE_32) is copied


def test_a_label_may_be_the_passages_own_term_but_not_a_sentence():
    from obai.runs_merge import _copies
    assert _copies("une dépendance", PASSAGE_32) and not _copies("une dépendance", PASSAGE_32, short=False)
    assert _copies("agent déclare une dépendance chaque révision publiée doit", PASSAGE_32, short=False)


def test_withheld_text_is_reported_and_cannot_be_approved(tmp_path, stub, monkeypatch):
    from obai.runs_merge import WITHHELD, _words
    from obai.testing import fixture_owner
    orig = T._candidates

    def echo(text):
        out = orig(text)
        if CANARY in text and len(_words(text)) >= 8:
            out["candidates"] = [{"name": "CopiedTerm", "kind": "class", "labels": {"en": text.upper(), "fr": "terme"},
                                  "definitions": {"en": text.replace(" ", "\n"), "fr": "Définition originale."},
                                  "relation": "context", "confidence": "low", "rationale": "r"}]
        return out
    monkeypatch.setattr(T, "_candidates", echo)
    svc = demo(tmp_path, approve=True)
    res = svc.start_run(P.Provider("omlx", secrets=SECRETS), request_id="copy")
    fields = {f["field"] for f in res["merged"]["findings"] if f.get("candidate") == "CopiedTerm"}
    assert fields == {"labels.en", "definitions.en"}
    prop = next(p for p in svc._load_proposals() if p["revisions"][-1]["payload"]["name"] == "CopiedTerm")
    payload = prop["revisions"][-1]["payload"]
    assert payload["labels"]["en"].startswith(WITHHELD) and payload["definitions"]["fr"] == "Définition originale."

    def approve(rid):
        v = svc.group_view("terms/core")
        return svc.approve_group("terms/core", v["members"], v["design"]["digest"], fixture_owner(svc), rationale="t",
                                 request_id=rid)
    with pytest.raises(ObaiError) as e:
        approve("a1")
    assert e.value.code == "conflict" and prop["id"] in e.value.message and "labels.en" in e.value.message
    svc.revise_proposal(prop["id"], {"labels": {"en": "copied term", "fr": "terme"},
                                     "definitions": {"en": "Own wording.", "fr": "Définition originale."}},
                        request_id="fix")
    assert prop["id"] in approve("a2")["approved"]


# 0.1.46 (BACKLOG 44 and a fail-open found with it)
def test_a_publication_refuses_when_a_restricted_source_cannot_be_scanned(tmp_path):
    svc = demo(tmp_path, approve=True)
    svc.prepare_release()
    src = tmp_path / "gone.md"
    src.write_text("# Note\n\nRestricted paragraph that is not retained by the project at all.\n")
    svc.register_source(str(src), title="Gone", rights="unknown", confidential=False, authority="secondary",
                        request_id="gone")
    from obai.testing import accept_safeguards, fixture_owner
    with pytest.raises(ObaiError) as e:  # a new source: its rights are not signed yet
        svc.prepare_publication("0.1.0", request_id="p0")
    assert e.value.code == "policy_denied" and "source rights" in e.value.message
    accept_safeguards(svc, fixture_owner(svc))
    svc.prepare_publication("0.1.0", request_id="p1")  # readable: scanned, nothing found
    src.unlink()
    with pytest.raises(ObaiError) as e:
        svc.prepare_publication("0.1.0", request_id="p2")
    assert e.value.code == "leak_detected" and "cannot scan" in e.value.message


@pytest.mark.parametrize("stored", [
    "Réponse « secrète » & privée", "R&eacute;ponse &laquo; secr&egrave;te &raquo; &amp; priv&eacute;e",
    "R&#233;ponse &#xAB; secr&#xE8;te &#187; &amp; priv&#233;e",
    "R\\u00e9ponse \\u00AB secr\\u00E8te \\u00bb & priv\\U000000e9e"])
def test_escaped_text_is_scanned_as_a_reader_sees_it(tmp_path, stored):
    src = tmp_path / "restricted.md"
    src.write_text("# Note\n\nRéponse « secrète » & privée\n", encoding="utf-8")
    svc = demo(tmp_path)
    svc.register_source(str(src), title="R", rights="private", confidential=False, authority="internal",
                        request_id="r")
    svc._leak_scan({"docs/ok.html": b"<p>Une phrase publique &eacute;crite pour la documentation</p>"})
    with pytest.raises(ObaiError) as e:
        svc._leak_scan({"docs/page.html": f"<p>{stored}</p>".encode()})
    assert e.value.code == "leak_detected" and e.value.details[0]["file"] == "docs/page.html"


def test_quotes_and_line_breaks_escaped_in_turtle_or_json_are_decoded():
    from obai.util import scan_text
    assert 'he said "no"\nthen left' in scan_text(rb'"he said \"no\"\nthen left"@en')
    assert scan_text(b"plain text") == "plain text"
    assert "\\uD800" in scan_text(rb"\uD800")  # not a character: left as it is


# 0.1.52 (BACKLOG 60): synthetic text only
SECRET_60 = ("Our cybersecurity organisation works differently. Ask for PROJECTNIGHTJAR or file a1b2c3d4e5f6 "
             "or ticket AB-2026-000417.")


@pytest.mark.parametrize("public,blocked", [
    ("A cybersecurity control.", False),                      # ordinary long words
    ("An organisation that applies controls.", False),
    ("See PROJECTNIGHTJAR.", True),                           # all capitals
    ("Checksum a1b2c3d4e5f6.", True),                         # has a digit
    ("Ticket AB-2026-000417 was closed.", True),              # has a hyphen
    ("Our cybersecurity organisation works differently", True),  # a copied sentence
])
def test_the_leak_scan_blocks_codes_and_copied_sentences_not_ordinary_words(tmp_path, public, blocked):
    src = tmp_path / "restricted.md"
    src.write_text(f"# Note\n\n{SECRET_60}\n", encoding="utf-8")
    svc = demo(tmp_path)
    svc.register_source(str(src), title="R", rights="private", confidential=False, authority="internal",
                        request_id="r")
    if not blocked:
        svc._leak_scan({"ontology/core.ttl": public.encode()})
        return
    with pytest.raises(ObaiError) as e:
        svc._leak_scan({"ontology/core.ttl": public.encode()})
    assert e.value.code == "leak_detected"


# 0.1.55 (BACKLOG 34): the use of an authorization is recorded in the project, before anything is sent
def _authorized(svc, prov, request_id):
    """A new authorization each time (the shared helper's request ID would return the first one again)."""
    from obai.testing import accept_safeguards, fixture_owner
    accept_safeguards(svc, fixture_owner(svc))
    return svc.authorize_run(svc.plan_run(prov, budget_usd=1.0), fixture_owner(svc), request_id=request_id)["event"]


def _paid(svc, rid="one", **kw):
    prov = P.Provider("claude", secrets=SECRETS)
    ev = _authorized(svc, prov, f"auth-{rid}")
    return ev, svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id=rid, merge=False, **kw)


def test_deleting_the_private_state_does_not_free_the_authorization(tmp_path, stub):
    import shutil
    svc = demo(tmp_path)
    ev, first = _paid(svc)
    claim = svc.store.read_yaml(f"runs/claims/{ev}.yaml")
    assert claim["authorization"] == ev and claim["run"] == first["run"]
    shutil.rmtree(svc.store.path("private/run-cache"))
    sent, prov = len(Stub.bodies), P.Provider("claude", secrets=SECRETS)
    with pytest.raises(ObaiError) as e:  # as another run
        svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="two")
    assert e.value.code == "policy_denied" and first["run"] in e.value.message
    with pytest.raises(ObaiError) as e:  # as the same run, with its spending forgotten
        svc.start_run(prov, budget_usd=1.0, authorization=ev, run_id=first["run"], request_id="three")
    assert e.value.code == "policy_denied" and "spending is unknown" in e.value.message
    assert len(Stub.bodies) == sent
    ev2, second = _paid(svc, "four")
    assert ev2 != ev and second["run"] != first["run"]  # a claimed run ID is never used again


def test_a_copy_without_private_files_keeps_the_claim(tmp_path, stub):
    import shutil

    from obai.service import ApplicationService
    svc = demo(tmp_path)
    ev, first = _paid(svc)
    copy = tmp_path / "copy"
    shutil.copytree(svc.store.root, copy, ignore=shutil.ignore_patterns("run-cache", ".obai"))
    sent = len(Stub.bodies)
    with pytest.raises(ObaiError) as e:
        ApplicationService(copy).start_run(P.Provider("claude", secrets=SECRETS), budget_usd=1.0, authorization=ev,
                                           request_id="x")
    assert e.value.code == "policy_denied" and first["run"] in e.value.message and len(Stub.bodies) == sent


@pytest.mark.parametrize("damage", ["deleted", "edited", "unreadable"])
def test_a_tampered_claim_stops_the_next_paid_run_before_anything_is_sent(tmp_path, stub, damage):
    """Limit: a process that also accepts its own edit (obai reconcile) can still hide a claim."""
    svc = demo(tmp_path)
    ev, _first = _paid(svc)
    prov = P.Provider("claude", secrets=SECRETS)
    ev2 = _authorized(svc, prov, "auth-next")
    f = svc.store.path(f"runs/claims/{ev}.yaml")
    if damage == "deleted":
        f.unlink()
    else:
        f.write_text(f.read_text().replace("RUN-", "RUN-9") if damage == "edited" else "- not a claim\n")
    sent = len(Stub.bodies)
    with pytest.raises(ObaiError) as e:
        svc.start_run(prov, budget_usd=1.0, authorization=ev2, request_id="next")
    assert e.value.code in ("conflict", "policy_denied") and len(Stub.bodies) == sent
    assert not svc.store.exists(f"runs/claims/{ev2}.yaml")  # the new authorization was not used up


def test_a_paid_run_still_merges_with_an_expected_revision_and_a_stale_one_sends_nothing(tmp_path, stub):
    svc = demo(tmp_path)
    prov = P.Provider("claude", secrets=SECRETS)
    ev, _ = authorize(svc, prov, 1.0)
    sent = len(Stub.bodies)
    with pytest.raises(ObaiError) as e:
        svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="old",
                      expected_revision=svc.store.revision() - 1)
    assert e.value.code == "stale_revision" and len(Stub.bodies) == sent and svc._authorization_used_by(ev) is None
    res = svc.start_run(prov, budget_usd=1.0, authorization=ev, request_id="new",
                        expected_revision=svc.store.revision())
    assert res["status"] == "merged"


def test_an_authorization_used_before_0_1_55_stays_used(tmp_path, stub):
    svc = demo(tmp_path)
    ev, first = _paid(svc)
    svc.store.path(f"runs/claims/{ev}.yaml").unlink()
    svc.reconcile(request_id="as-before")  # only the private state names it, as in an older project
    assert svc._authorization_used_by(ev) == first["run"]
