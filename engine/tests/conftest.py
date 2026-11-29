import os
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
DEMO = REPO / "examples" / "dependency-demo"
VENV_BIN = REPO / ".venv" / "bin"
sys.path.insert(0, str(Path(__file__).parent))


def read(p):
    return yaml.safe_load((DEMO / p).read_text(encoding="utf-8"))


def build_demo(root: Path, *, approve: bool = True, fixture: bool = True, src_dir: Path | None = None):
    """The part 7 journey through the ApplicationService with the scripted fixture owner."""
    from obai.provider import RecordedProvider
    from obai.service import ApplicationService
    from obai.testing import fixture_owner

    ApplicationService.init_project(root, "Agent skill dependency demo", "https://example.org/ob/",
                                    owner="Demo owner", fixture=fixture, data_origin="synthetic test fixture")
    svc = ApplicationService(root)
    svc.save_orsd(read("inputs/orsd.yaml"), request_id="t-orsd")
    svc.add_cq(read("inputs/CQ-001.yaml"), (DEMO / "inputs/CQ-001.rq").read_text(encoding="utf-8"),
               {p.name: p.read_text(encoding="utf-8") for p in sorted((DEMO / "fixtures").glob("*.ttl"))},
               request_id="t-cq")
    src = src_dir or DEMO / "sources"
    svc.register_source(str(src / "agent-a-manifest.md"), title="Agent A manifest", rights="reusable",
                        confidential=False, authority="primary", request_id="t-src1")
    svc.register_source(str(src / "background-note.md"), title="Background note", rights="identifiers-only",
                        confidential=True, authority="internal", request_id="t-src2")
    svc.add_import(str(DEMO / "imports/obuv-0.1.0.ttl"), import_id="obuv", version="0.1.0", license="CC0-1.0",
                   request_id="t-import")
    svc.submit_design(read("inputs/design.yaml"), request_id="t-design")
    svc.set_publication_metadata(read("inputs/publication.yaml"), request_id="t-publication")
    svc.run_extraction(RecordedProvider(DEMO / "recordings/term-extraction@1.json"), request_id="t-extract")
    if approve:
        from obai.testing import accept_requirements, accept_safeguards
        owner = fixture_owner(svc)
        accept_requirements(svc, owner)
        d = svc.design_revisions()[-1]
        svc.approve_design(d["design"], d["revision"], d["digest"], owner, rationale="t", request_id="t-ad")
        v = svc.group_view("terms/core")
        svc.approve_group("terms/core", v["members"], v["design"]["digest"], owner, rationale="t", request_id="t-ag")
        accept_safeguards(svc, owner)
    return svc


@pytest.fixture
def demo(tmp_path):
    return build_demo(tmp_path / "demo-project")


@pytest.fixture
def obai_cmd():
    return [str(VENV_BIN / "obai")]


@pytest.fixture
def clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "OPENAI", "OBAI"))}
    return env
