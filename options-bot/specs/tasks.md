# Tasks

Dependency-ordered, each sized for one focused Claude Code session. A task is done when every listed
acceptance test passes, `bin/check` is green, and its box is ticked in the same change.

**How to run a task with Claude:** "Implement T-0xx from `options-bot/specs/tasks.md`." Claude reads the
cited specs, turns each `AT-*` into a test named after its id, writes the tests first, implements until
they pass, and ticks the box. If a spec is ambiguous or wrong, the same change edits the spec and says
so (C-9) — never silently diverge. Where a requirement in scope has no acceptance test listed in its
spec, the task writes one, gives it the next free `AT-` id and adds it to that spec's list, so that
every `REQ-` id ends up referenced by a test.

Legend: 🧑 needs the human (account, API access from a permitted location, waiting time, or approval).
Phase 1 needs no exchange access and can start immediately, in parallel with Phase 0.

## Phase 0 — Foundations and data

- [ ] **T-001 Skeleton.** `pyproject.toml` (uv), package layout of `02` §5, ruff, mypy (strict on `domain`,
  `pricing`, `optimizer`, `risk`), pytest + hypothesis, `bin/check` running all of them.
  *Done when:* `bin/check` passes on an empty package with one trivial test.
- [ ] **T-002 Domain types.** `02` §5–6. Instrument (with symbol parser for `BTC-231027-30000-C`), Quote,
  ChainSnapshot, Position, Order, Fill, Decision, FeeSchedule; Decimal at the boundary.
  *Done when:* round-trip serialisation and parser property tests pass; fixture loader returns a
  `ChainSnapshot` from `tests/fixtures/chain_BTCUSDT_20231020T09_exp20231027.json`.
- [ ] **T-003 🧑 Options REST adapter (read-only) and exchange-fact verification.** `03` REQ-MD-001…005, 020.
  *Done when:* AT-MD-001, 002, 005 pass on recorded responses; `ops verify-exchange` run by the human
  from a permitted location; every **verify** row of `03` §1 closed or listed as open; `03` updated.
- [ ] **T-004 Market-data streams and snapshots.** `03` REQ-MD-010…012. *Done when:* AT-MD-003, 004.
- [ ] **T-005 Deribit reference feed (read-only).** `03` REQ-MD-013. *Done when:* surfaces load from
  recorded responses; staleness handled; pricing works with the feed absent.
- [ ] **T-006 🧑 Recorder.** `03` REQ-REC-001…004. *Done when:* AT-REC-001; the human starts it on the VM.
  **Start this as early as possible: every hypothesis waits on this data.**
- [ ] **T-007 Replay source and simulated exchange.** `08` REQ-VAL-001…006. *Done when:* AT-VAL-001, 002, 006.

## Phase 1 — Pricing, beliefs, optimizer (pure code, no exchange needed)

- [ ] **T-010 Black-76, implied vol, greeks.** `04` REQ-PRC-001, 003, 004. *Done when:* AT-PRC-001, 003.
- [ ] **T-011 Parity forward and scenario grid.** `04` REQ-PRC-002, REQ-GRD-001…003. *Done when:* AT-PRC-002, AT-GRD-001.
- [ ] **T-012 Variance clock and Asian tail.** `04` REQ-PRC-005, 006, REQ-BEL-020. *Done when:* AT-PRC-004, AT-BEL-003.
- [ ] **T-013 Market-implied density.** `04` REQ-BEL-010…013. Port `calibrate_q` from
  `research/drk_prototype.py`. *Done when:* AT-BEL-001, 002.
- [ ] **T-014 Robust Kelly program, rounding, post-check.** `05` REQ-OPT-001…012, 050, 051.
  *Done when:* AT-OPT-001…004, 007, 008, 010…013 against the golden file.
- [ ] **T-015 Arbitrage LP.** `05` REQ-OPT-030…033. *Done when:* AT-OPT-005.
- [ ] **T-016 Unanimity quotes.** `05` REQ-OPT-040…044. *Done when:* AT-OPT-006, 009.
- [ ] **T-017 Margin model, stress grid, limits, risk gate.** `07` REQ-RSK-001…021.
  *Done when:* AT-RSK-001…004, 007.
- [ ] **T-018 Level and shape models, belief set, regime guard.** `04` REQ-BEL-021…026. Needs price
  history (Deribit public history is enough to start). *Done when:* AT-BEL-004, 005; walk-forward harness
  reproduces the look-ahead trap rejection of AT-VAL-003.
- [ ] **T-019 Scoring and the edge meter.** `04` REQ-SCR-001…004. *Done when:* AT-SCR-001.

## Phase 2 — Shadow trading

- [ ] **T-020 Order manager, ledger, reconciliation.** `06` REQ-EXE-001…007. *Done when:* AT-EXE-001, 002.
- [ ] **T-021 Taker executor.** `06` REQ-EXE-020…024. *Done when:* AT-EXE-003, 006.
- [ ] **T-022 Quoter.** `06` REQ-EXE-010…015. *Done when:* AT-EXE-004, 005.
- [ ] **T-023 Hedger and simulated futures.** `06` REQ-HDG-001…008. *Done when:* AT-HDG-001…003.
- [ ] **T-024 Orchestrator, sleeves, decision log.** `02` §1, §4. *Done when:* a replayed day runs end to
  end; AT-OPT-013 holds across the whole loop (identical ledgers on re-run).
- [ ] **T-025 Watchdog, kill switch, circuit breakers.** `06` REQ-KS-001…003; `07` §4, REQ-WD-001…004.
  *Done when:* AT-KS-001, AT-WD-001, AT-RSK-005.
- [ ] **T-026 Validation statistics, trial registry, gate reports.** `08` REQ-VAL-010…021, §5.
  *Done when:* AT-VAL-003, 004, 005, 007.
- [ ] **T-027 Operations.** `09` REQ-OPS-001…023. *Done when:* AT-OPS-001…004.
- [ ] **T-028 🧑 Shadow run.** Pre-register hypotheses (`08` REQ-VAL-010); run `shadow` ≥ 60 days with
  weekly calibration (`08` §4). *Done when:* G0 and G1 reports are green and approved.

## Phase 3 — Demo and minimum-size live

- [ ] **T-030 🧑 Trading endpoints on the demo environment.** Options and futures adapters: place, batch,
  cancel, user-data stream, countdown cancel. *Done when:* G2 plumbing row is green.
- [ ] **T-031 Settlement reconciliation.** `07` REQ-RSK-030, 031. *Done when:* AT-RSK-006; verified on
  ≥ 5 demo or live expiries.
- [ ] **T-032 🧑 Gate G2.** Report per sleeve; only sleeves that pass are enabled. Operator checklist of
  `09` §1. *Done when:* `gates/G2-approved-<date>.md` is committed and `live-min` starts.
- [ ] **T-033 🧑 Gate G3.** After ≥ 60 days and ≥ 200 live fills. *Done when:* approved, or the sleeve is disabled.

## Phase 4 — Extensions (only after G3)

- [ ] **T-040 Depth ladders.** `05` §6.
- [ ] **T-041 Joint BTC–ETH scenarios** for hypothesis H5 (two-asset payoff matrix, joint filtered-historical scenarios).
- [ ] **T-042 Multi-expiry books and event calendar** (`04` REQ-PRC-005 events).
- [ ] **T-043 Fee-tier study.** Model the Options Enhanced Program thresholds against measured volume;
  a maker rebate changes the conclusions of `01` A5.

## Traceability

| Spec | Requirements | Tasks |
|---|---|---|
| `03` | REQ-MD-*, REQ-REC-* | T-003…T-006 |
| `04` | REQ-PRC-*, REQ-GRD-*, REQ-BEL-*, REQ-SCR-* | T-010…T-013, T-018, T-019 |
| `05` | REQ-OPT-* | T-014…T-016, T-040 |
| `06` | REQ-EXE-*, REQ-HDG-*, REQ-KS-* | T-020…T-023, T-025 |
| `07` | REQ-RSK-*, REQ-WD-* | T-017, T-025, T-031 |
| `08` | REQ-VAL-*, gates | T-007, T-026, T-028, T-032, T-033 |
| `09` | REQ-OPS-* | T-027 |
