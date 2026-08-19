import os

import pytest


def pytest_configure(config):
    """Abort test run if not executing inside the project .venv."""
    venv_path = os.environ.get("VIRTUAL_ENV", "")
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    expected_venv = os.path.join(project_root, ".venv")
    if not venv_path or not os.path.abspath(venv_path).startswith(expected_venv):
        pytest.exit(
            "\n\n❌ Tests must be run inside the project .venv.\n"
            "   Activate it first: .venv\\Scripts\\Activate.ps1\n"
            f"   Current VIRTUAL_ENV: '{venv_path}'\n",
            returncode=1,
        )


def pytest_collection_modifyitems(config, items):
    """Skip integration tests when Neo4j credentials are unavailable."""
    if os.environ.get("NEO4J_URI"):
        return

    skip_marker = pytest.mark.skip(reason="NEO4J_URI not set; skipping Neo4j integration tests")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip_marker)
