# backend/tests/

- `unit/`: fast, isolated tests with no network or external services. Mirror the `app/` layout (e.g. `unit/workflows/test_routing.py`).
- `integration/`: tests that span components, e.g. sample PR → API → workflow → findings.

Run `pytest` from inside `backend/` once dependencies are set up. When you add a test subfolder, include an empty `__init__.py` so test files with the same name in different folders don't clash.

The #9 demo is covered by `integration/test_end_to_end.py` using the sample
`integration/fixtures/sample_pr.json`. It exercises the actual HTTP route,
LangGraph, the real dependency agent, the CI/CD and release placeholders, and
synthesis without external services.
