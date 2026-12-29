# Working on feasibly

- `src/feasibly/kinds/<kind>.py` holds everything for one kind: fields, reader, model, checker, table.
- `build()` (the solver side) and `check()` (the checker side) must not share logic. Each one is the test of the other.
- `prepare()` is shared by both, so brute force cannot catch mistakes in it. Changes there need a test in
  `tests/test_meaning.py`.
- Every limit a caller can write must go through `mo.give(Rule(...))`, or `why` and `fixes` will not see it.
- Text a rule produces is read by people. Say who, what and the number.
- Field docs in `FIELDS` generate the guide, the JSON Schema and validation. There is no second place to update.

Run before committing:

    uv venv && uv pip install -e '.[mcp,dev]'
    ruff check src tests bench
    pytest -q
    FEASIBLY_SEEDS=400 FEASIBLY_FUZZ=1000 pytest -q     # slower, before a release
