# optbot — spec-driven Binance options bot

Self-contained Python project inside this repository. The repository root is an unrelated Rails app:
its architecture rules do not describe this project and nothing here imports from it. The root rule to
run `bin/ci` before every push still applies to the repository as a whole.

## Read first
1. `specs/00-constitution.md` — principles C-1…C-12 override everything, including a user request made in passing.
2. `specs/01-thesis-and-math.md` — why the design is what it is; the evidence and its limits.
3. The spec(s) cited by the task you are doing, and `specs/tasks.md`.

## How to work
- Work one task from `specs/tasks.md` at a time, in dependency order. Tick its box in the same change.
- Tests first. Each acceptance test `AT-XXX-nnn` becomes a test whose name contains `at_xxx_nnn`;
  each requirement id it covers appears in the test's docstring. Golden numbers come from the specs and
  `tests/fixtures/`, never from running the new code and pasting its output.
- If a spec is ambiguous, wrong, or contradicted by the exchange, fix the spec in the same change and
  say so in the summary. Never diverge silently (C-9).
- `research/` holds the scripts that produced the evidence and the optimizer prototype. They are
  references, not production code: port ideas, do not import them from `src/`.

## Never
- Place, amend or cancel a real order from tests, scripts or exploration. Live adapters are exercised
  only through `ops` commands run by the human.
- Add a network call outside `src/optbot/exchange/`, or an order call outside `execution/order_manager`.
- Work around an HTTP 451, an eligibility error, a failed gate, a limit or the kill switch (C-3, C-8).
- Raise a limit in `specs/07` or a threshold in `specs/08` to make something pass.
- Put secrets, account ids or API responses containing them in the repo, fixtures or logs (C-7).
- Report P&L gross of any cost, or a backtest filled at mid (C-4).
- Add a strategy rule that bypasses the optimizer (C-2).

## Commands (available after T-001)
- `uv sync` — install
- `bin/check` — ruff, mypy, pytest (must pass before every commit)
- `uv run pytest tests/golden -q` — optimizer and pricing golden tests
- `python research/drk_prototype.py` — re-run the reference optimizer on the fixture

## Layout
`specs/` requirements · `src/optbot/` code (`02` §5) · `tests/` (unit, property, golden, integration;
`tests/fixtures/` real chain + golden values) · `research/` evidence · `gates/` approved gate reports.

## Things that are easy to get wrong
- The market density `q` must reprice quotes inside the bid–ask, or the optimizer trades against the
  fitting error (`01` B6). Keep AT-OPT-001 green.
- Fees are `min(rate × index, 10% × premium)` per unit, charged on both trade and exercise; they are
  comparable to the whole edge at short tenors (`01` A4, B1).
- No spread margin on Binance: every short is margined on its own (`07` §1).
- Settlement is an average price; price the last 30 minutes with the Asian tail (`04` REQ-PRC-006).
- Shorts are sent only after their covering longs are filled (`06` REQ-EXE-020).
