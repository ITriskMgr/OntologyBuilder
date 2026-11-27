"""Open the bundled synthetic dependency example as a normal (non-fixture) project.

The steps run through the ApplicationService exactly as the CLI does, and stop where
the owner must decide: approving design ODS-001 and the terms/core group.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

from .provider import RecordedProvider
from .service import ApplicationService

REPO = Path(__file__).resolve().parents[2]
DEMO = Path(os.environ.get("OBAI_EXAMPLES_DIR") or REPO / "examples" / "dependency-demo")
ORIGIN = ("Synthetic fixture: original EN/FR text written for OntologyBuilder AI tests; vocabulary candidates from "
          "the recorded provider (hand-authored, not model output).")


def open_example(workspace: Path | str, owner: str = "Project owner") -> Path:
    root = Path(workspace).resolve() / "dependency-example"
    if (root / "project.yaml").exists():
        cfg = yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8"))
        if not cfg.get("project_id"):
            from .util import ObaiError
            raise ObaiError("unsupported_construct",
                            f"the example at {root} was created by OntologyBuilder 0.1.0–0.1.2, before owner keys; "
                            "rename or remove that folder to open a fresh example")
        return root
    ApplicationService.init_project(root, "Agent skill dependency example", "https://example.org/ob/",
                                    owner=owner, fixture=False, data_origin=ORIGIN)
    svc = ApplicationService(root)
    rd = lambda p: yaml.safe_load((DEMO / p).read_text(encoding="utf-8"))  # noqa: E731
    svc.save_orsd(rd("inputs/orsd.yaml"), request_id="example-orsd")
    svc.add_cq(rd("inputs/CQ-001.yaml"), (DEMO / "inputs/CQ-001.rq").read_text(encoding="utf-8"),
               {p.name: p.read_text(encoding="utf-8") for p in sorted((DEMO / "fixtures").glob("*.ttl"))},
               request_id="example-cq")
    svc.register_source(str(DEMO / "sources/agent-a-manifest.md"), title="Agent A manifest", rights="reusable",
                        confidential=False, authority="primary", request_id="example-src1")
    svc.register_source(str(DEMO / "sources/background-note.md"), title="Background note", rights="identifiers-only",
                        confidential=True, authority="internal", request_id="example-src2")
    svc.add_import(str(DEMO / "imports/obuv-0.1.0.ttl"), import_id="obuv", version="0.1.0", license="CC0-1.0",
                   request_id="example-import")
    svc.submit_design(rd("inputs/design.yaml"), request_id="example-design")
    svc.set_publication_metadata(rd("inputs/publication.yaml"), request_id="example-publication")
    svc.run_extraction(RecordedProvider(DEMO / "recordings/term-extraction@1.json"), request_id="example-extract")
    return root
