"""Load the existing evaluation harness in full checkouts, including backend CI."""

import importlib
import importlib.util
import sys
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def evaluation():
    path = Path(__file__).resolve().parents[3] / "evaluation/scripts/run_evaluation.py"
    if not path.exists():
        pytest.skip("evaluation/ is absent from the backend-only image")
    if "run_evaluation" not in sys.modules:
        spec = importlib.util.spec_from_file_location("run_evaluation", path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return sys.modules["run_evaluation"]


@pytest.fixture(scope="session")
def cases(evaluation):
    return {case.name: case for case in evaluation.load_cases()}


@pytest.fixture(scope="session")
def runners(evaluation):
    return importlib.import_module("runners")
