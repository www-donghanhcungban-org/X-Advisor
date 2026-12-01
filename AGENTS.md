# Development conventions

- Read `README.md` for implemented scope and `docs/ROADMAP.md` for planned work.
- Runtime code targets Python 3.11+ and currently uses only the standard library.
- Keep channel connectors, provider adapters and business policy separate.
- An AI result is a proposal. Only the workflow and channel policy may authorize sending.
- Bind approvals to immutable recipient identity, exact content, draft revision and conversation version.
- Preserve tenant isolation, local-only routing, human takeover and unknown-delivery behavior when changing the core.
- The current in-memory reference is single-process and non-durable. Do not describe it as a production queue or transactional outbox.
- Never commit access tokens, session cookies, customer conversations or real customer data.
- Use synthetic fixtures. Exercise changed failure paths with meaningful tests.
- Run `PYTHONPATH=src python3 -m unittest discover -s tests -v` and `PYTHONPATH=src python3 -m x_advisor demo` before submitting changes.
- Keep documentation in Vietnamese; use consistent English identifiers in code.
- Distinguish verified platform facts from implementation proposals; retain source links and review dates.

