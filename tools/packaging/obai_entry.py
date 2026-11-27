"""PyInstaller entry point for the frozen engine (obai-engine).

`obai-engine fixture-owner ...` runs obai.testing (the scripted fixture owner) so the fresh-Mac journey can run
without a Secure Enclave. It works only on projects created with --fixture; their events are marked as fixture
decisions, and build/release refuse them on any other project.
"""
import sys

if len(sys.argv) > 1 and sys.argv[1] == "fixture-owner":
    from obai.testing import main as fixture_main
    raise SystemExit(fixture_main(sys.argv[2:]))

from obai.cli import main  # noqa: E402

raise SystemExit(main())
