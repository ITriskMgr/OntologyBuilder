"""0.1.70 (BACKLOG 85): the names in a release's or a publication's own records never lead outside its folder. Both
can come from someone else. Every trap is built in a temporary folder, and its secret is a made-up text there."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from conftest import build_demo

from obai.compat import compare
from obai.publish import PublishMixin
from obai.release import verify_bundle
from obai.util import ObaiError

CANARY = "CANARY-85-made-up-secret"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    svc = build_demo(tmp_path_factory.mktemp("made") / "p")
    svc.build()
    return svc, Path(svc.prepare_release()["path"])


@pytest.fixture
def bundle(made, tmp_path, monkeypatch):
    """A copy of a real release with a secret beside it, and a list of the reads of that secret."""
    root = tmp_path / "releases/0.1.0"
    shutil.copytree(made[1], root)
    secret = tmp_path / "outside/secret.ttl"
    secret.parent.mkdir()
    secret.write_text(f'<http://x/s> <http://x/p> "{CANARY}" .\n')
    reads = []
    for name in ("read_text", "read_bytes"):
        real = getattr(Path, name)

        def spy(self, *a, real=real, **kw):
            if self.resolve() == secret.resolve():
                reads.append(str(self))
            return real(self, *a, **kw)
        monkeypatch.setattr(Path, name, spy)
    assert secret.read_text() and reads  # control: a read is seen
    reads.clear()
    return root, secret, reads


def _edit(path, fn):
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data))


def _expected(root):
    return next(p for p in sorted((root / "expected").glob("*.json"))
                if any(s.get("fixture") for s in json.loads(p.read_text())["scenarios"]))


def _set_fixture(root, name):
    def fn(d):
        for s in d["scenarios"]:
            if s.get("fixture"):
                s["fixture"] = name
    _edit(_expected(root), fn)


def _sign_off(root):
    """What whoever made the bundle can do: list every file again, so that only the names are wrong."""
    _edit(root / "manifest.json", lambda d: d.update(files=[
        {**f, "sha256": hashlib.sha256((root / f["path"]).read_bytes()).hexdigest()} for f in d["files"]]))
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}"
             for p in sorted(root.rglob("*")) if p.is_file() and p.name != "SHA256SUMS"]
    (root / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def _names(secret):
    return ["../../outside/secret.ttl", "fixtures/../../../outside/secret.ttl", str(secret)]


@pytest.mark.parametrize("which", [0, 1, 2])
def test_a_comparison_does_not_read_a_fixture_outside_the_release(bundle, which):
    root, secret, reads = bundle
    ttl = (root / "ontology/core.ttl").read_text()
    assert compare(root, ttl, "https://example.org/ob/")["classification"] == "none"  # control: a real release
    _set_fixture(root, _names(secret)[which])
    with pytest.raises(ObaiError) as e:
        compare(root, ttl, "https://example.org/ob/")
    assert e.value.code == "policy_denied" and reads == [] and CANARY not in str(e.value.to_dict())


@pytest.mark.parametrize("which", [0, 1, 2])
def test_a_comparison_does_not_read_an_import_outside_the_release(bundle, which):
    root, secret, reads = bundle
    ttl = (root / "ontology/core.ttl").read_text()
    _edit(root / "manifest.json", lambda d: d["dependency_lock"]["imports"][0].update(file=_names(secret)[which]))
    with pytest.raises(ObaiError) as e:
        compare(root, ttl, "https://example.org/ob/", imports=[])
    assert e.value.code == "policy_denied" and reads == []


def _steal(root, secret, name):
    """A query chosen by whoever made the bundle, which returns the text of the file it reads."""
    _set_fixture(root, name)
    exp = _expected(root)
    (root / "queries" / f"{exp.stem}.rq").write_text("SELECT ?v WHERE { <http://x/s> <http://x/p> ?v }")
    _edit(exp, lambda d: d.update(oracle={"kind": "rows", "columns": ["v"]}))
    _sign_off(root)


@pytest.mark.parametrize("which", [0, 1, 2])
def test_verifying_a_release_never_shows_a_file_outside_it(bundle, which):
    root, secret, reads = bundle
    _steal(root, secret, _names(secret)[which])
    rep = verify_bundle(root)
    assert CANARY not in json.dumps(rep), "the secret is in the report"
    assert reads == [] and rep["ok"] is False and "outside" in rep["problems"][0]


@pytest.mark.parametrize("which", [0, 1, 2])
def test_verifying_a_publication_never_shows_a_file_outside_it(bundle, which):
    root, secret, reads = bundle
    _steal(root, secret, _names(secret)[which])
    (root / "WITHHELD.json").write_text(json.dumps({"files": [_names(secret)[which], "0.1.0"]}))  # cannot hide it
    rep = PublishMixin.verify_publication(root)
    assert CANARY not in json.dumps(rep) and reads == [] and rep["ok"] is False and "outside" in rep["problems"][0]


@pytest.mark.parametrize("which", [0, 1, 2])
def test_a_checksum_line_cannot_test_a_file_outside(bundle, which):
    root, secret, reads = bundle
    with open(root / "SHA256SUMS", "a") as fh:
        fh.write(f"{'0' * 64}  {_names(secret)[which]}\n")
    rep = verify_bundle(root)
    assert reads == [] and rep["ok"] is False and not any("mismatch" in p for p in rep["problems"])


@pytest.mark.parametrize("rel", ["ontology/core.ttl", "extra.txt", "queries", "fixtures"])
@pytest.mark.parametrize("verify", [verify_bundle, PublishMixin.verify_publication])
def test_a_link_in_a_bundle_is_never_followed(bundle, rel, verify):
    root, secret, reads = bundle
    at = root / rel
    if at.is_dir():
        shutil.move(at, root.parent / "moved")
        at.symlink_to(secret.parent)
    else:
        at.unlink(missing_ok=True)
        at.symlink_to(secret)
    rep = verify(root)
    assert CANARY not in json.dumps(rep) and reads == [] and rep["ok"] is False
    assert any(rel in p and "is a link" in p for p in rep["problems"])


@pytest.mark.parametrize("name", ["", ".", "/", "a\0b", 5, None, ["x"], {"a": 1}])
def test_a_name_that_is_not_a_file_name_is_refused(tmp_path, name):
    from obai.util import inside
    with pytest.raises(ObaiError) as e:
        inside(tmp_path, name)
    assert e.value.code == "policy_denied"


def test_real_releases_and_a_folder_reached_through_a_link_still_verify(made, tmp_path):
    svc, path = made
    assert verify_bundle(path)["ok"] and svc.release_diff()["classification"] == "none"
    (tmp_path / "latest").symlink_to(path)  # the folder that the user names can itself be a link
    assert verify_bundle(tmp_path / "latest")["ok"]


@pytest.mark.parametrize("which", ["absolute", "up"])
def test_links_in_publication_pages_do_not_tell_whether_an_outside_file_exists(bundle, which):
    root, secret, _ = bundle
    base = str(secret.parent) if which == "absolute" else "../../../outside"
    (root / "docs").mkdir(exist_ok=True)
    page = root / "docs/index-en.html"
    page.write_text(f'<a href="{base}/secret.ttl">a</a><a href="{base}/not-there.ttl">b</a>'
                    '<a href="../ontology/core.ttl">c</a><a href="..">d</a><a href="missing.html">e</a>')
    about = [p for p in PublishMixin.verify_publication(root)["problems"] if "index-en.html links" in p]
    outside = [p for p in about if "outside the publication" in p]
    assert [p.rsplit("/", 1)[-1] for p in outside] == ["secret.ttl", "not-there.ttl"]  # the same answer for both
    assert [p for p in about if p not in outside] == ["docs/index-en.html links to missing missing.html"]  # controls


def test_a_tampered_previous_release_stops_the_next_one_and_the_comparison(tmp_path):
    svc = build_demo(tmp_path / "p")
    svc.build()
    first = Path(svc.prepare_release()["path"])
    (tmp_path / "outside.ttl").write_text(f'<http://x/s> <http://x/p> "{CANARY}" .')
    svc.set_version("0.2.0", request_id="v2")
    assert svc.release_diff()["classification"] == "none"  # control
    _set_fixture(first, "../../../outside.ttl")
    for use in (svc.release_diff, svc.prepare_release):
        with pytest.raises(ObaiError) as e:
            use()
        assert e.value.code == "policy_denied" and "outside" in e.value.message and CANARY not in str(e.value.to_dict())
    assert not svc.store.path("releases/0.2.0").exists()
