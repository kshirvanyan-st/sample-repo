# 03 — Market data and exchange interface

## 1. Exchange facts

Read from Binance's official documentation and support pages on 2026-12-23. Per C-11 the code reads
whatever the API reports at start-up and treats this table as expected defaults; a difference is an alert.
Rows marked **verify** could not be confirmed and are implementation tasks (`tasks.md` T-003).

### 1.1 Binance European Options (USDT-margined)

| Fact | Value | Status |
|---|---|---|
| REST base | `https://eapi.binance.com`, prefix `/eapi/v1/` | confirmed |
| Market-data WS | `wss://fstream.binance.com/market/ws/<stream>`, combined `…/market/stream?streams=` | **verify** — the docs show the futures host after the Nov-2025 options rebuild |
| User-data WS | `wss://fstream.binance.com/private/ws/<listenKey>`; listenKey valid 60 min, keepalive by `PUT`; connection valid 24 h | **verify** host; listenKey REST paths not captured |
| Testnet | REST `https://testnet.binancefuture.com`; WS `wss://fstream.binancefuture.com/{public,market,private}/`. A separate "Options Demo" environment launched 2025-11-12 (keys from demo.binance.com). | **verify** which one serves options |
| Market data REST | `exchangeInfo`, `index`, `mark` (mark price, bid/ask/mark IV, greeks, price limits), `depth` (≤ 1000 levels), `trades`, `klines`, `ticker`, `openInterest`, `exerciseHistory`, `blockTrades` | confirmed |
| WS streams | `!index@arr` (1 s), `<underlying>@optionMarkPrice` (1 s, all symbols), `!optionSymbol`, `<underlying>@optionOpenInterest@<expiry>` (60 s), klines | confirmed |
| WS depth / book-ticker / trade stream names | listed in the docs sidebar, names not captured | **verify** |
| Trading REST | `POST/GET/DELETE order`, `POST/DELETE batchOrders` (≤ 10), `DELETE allOpenOrders` (symbol), `DELETE allOpenOrdersByUnderlying`, `GET openOrders`, `historyOrders`, `position`, `userTrades` (last 3 months only), `exerciseRecord`, `commission`, `bill` | confirmed |
| Order model | `LIMIT` only. `timeInForce`: GTC, IOC, FOK, GTX. `postOnly`, `reduceOnly`, `clientOrderId`, `isMmp`, `selfTradePreventionMode` (default EXPIRE_MAKER). Batch orders are processed concurrently with no ordering guarantee. | confirmed |
| Kill switch | `POST countdownCancelAll` (per underlying, ≥ 5000 ms, 0 disables), `POST countdownCancelAllHeartBeat`; MMP: `mmpSet`, `mmpReset`, `GET mmp` | confirmed endpoints; **verify** availability to non-market-maker accounts |
| Rate limits | per IP request weight and per account order count, published in `exchangeInfo.rateLimits` (example shows 2400 weight/min); headers `X-MBX-USED-WEIGHT-*`, `X-MBX-ORDER-COUNT-*`; 429 then 418 bans | read at runtime |
| Trade fee | `min(rate × index × unit, 10% × trade price) × size`; rate 0.024% maker and taker (20%-discount promotion, "until further notice"; standard 0.03%). Enhanced-program market makers: maker rebate −0.012% to −0.015%. | confirmed; read own rate from `GET commission` |
| Exercise fee | `min(0.015% × settlement × unit, 10% × intrinsic value) × size` | confirmed (page dated 2022, re-verify from `bill`) |
| Short initial margin | `[max(10%·Index, 15%·Index − OTM)·unit + Mark] × size` | confirmed |
| Short maintenance margin | `[max(5%·Index, 7.5%·Index − OTM)·unit + Mark] × size`; `OTM = max(K − Index, 0)` calls, `max(Index − K, 0)` puts | confirmed |
| Long margin | zero; long BTC/ETH options count toward adjusted equity at mark value | confirmed |
| Spread offsets | none in the standard account | confirmed |
| Margin ratio | `MM / adjusted equity`; margin call ≥ 0.80; forced liquidation ≥ 0.95; liquidation fee `min(0.19% × index × unit × size, 25% × premium)` | confirmed |
| Writing options | BTC and ETH only; requires switching the account to long/short mode and passing a quiz; region-dependent. `exchangeInfo` carries a per-symbol `nakedSell` flag. | confirmed |
| Open-order limits | 10 open orders per contract (5 for XRP/DOGE); 200 unfilled orders per underlying | confirmed |
| Position limits (sell side) | BTC 1,000 contracts, ETH 20,000 per underlying | confirmed |
| Contract unit, tick size, min quantity, expiries listed | from `exchangeInfo` filters | read at runtime |
| Settlement price | arithmetic mean of the index over the 30 minutes before 08:00 UTC expiry (documented for mark price near expiry) | **verify** against `exerciseHistory` and recorded index |
| Index | same index as the USDⓈ-M perpetual | confirmed |
| Mark price | Black–Scholes on an IV from best bid/ask, liquidation-maker inputs and an adjustable IV cap/floor | confirmed |

### 1.2 Binance USDⓈ-M futures (hedging leg)

Separate wallet from options: profits on the hedge do not support option margin unless transferred.
Read fees from `GET /fapi/v1/commissionRate`, filters from `exchangeInfo`, funding from `premiumIndex`
and `fundingRate`. Expected VIP-0 fees 0.02% maker / 0.05% taker — **verify** at start-up.

### 1.3 Deribit (read-only reference)

Public JSON-RPC over `https://www.deribit.com/api/v2/public/…` and WS: `get_instruments`,
`get_book_summary_by_currency`, `ticker`, `get_volatility_index_data`, `get_tradingview_chart_data`.
No account is needed and none is used. BTC/ETH option prices are quoted in coin; convert with the
instrument's own underlying price. Expiries are 08:00 UTC, the same as Binance.

## 2. Requirements

**Adapters**

- REQ-MD-001: The system shall expose each venue through a port (`OptionsExchange`, `FuturesExchange`,
  `ReferenceFeed`) so that live, demo and simulated adapters are interchangeable (`02` §3).
- REQ-MD-002: At start-up the options adapter shall load `exchangeInfo`, own commission rates and rate
  limits, build the instrument table (symbol, underlying, expiry, strike, type, unit, tick, lot, min
  quantity, `nakedSell`), and compare fees and margin parameters with §1.1; WHEN a value differs THEN it
  shall raise alert `EXCHANGE_FACT_DRIFT` and, for fee or margin differences, refuse to trade until the
  operator acknowledges the new value in config (C-11).
- REQ-MD-003: WHEN any venue answers HTTP 451 or an eligibility error THEN the adapter shall stop, alert,
  and not retry through any alternative route (C-8).
- REQ-MD-004: The adapter shall keep used request weight below 60% of the published limit, back off on
  429, and treat 418 as a hard halt.
- REQ-MD-005: All signed requests shall use a clock offset measured against `GET /eapi/v1/time`;
  WHEN |offset| > 500 ms THEN trading is suspended (C-6).

**Snapshots**

- REQ-MD-010: `MarketData.snapshot()` shall return an immutable `ChainSnapshot` per underlying: index
  price, perpetual best bid/ask and funding, and for each option symbol best bid/ask with sizes, depth to
  `md.depth_levels` (default 5), mark price and IV, exchange timestamp and local receive time.
- REQ-MD-011: A quote older than `md.max_quote_age_ms` (default 3000) or an index older than 2000 ms is
  marked stale; a book that contains stale inputs for any instrument it would trade is not optimised (C-6).
- REQ-MD-012: Order books shall be maintained from a REST depth snapshot plus the diff stream with
  update-id continuity checks; WHEN continuity breaks THEN the book is resynchronised and marked stale
  meanwhile. Until the diff stream names are verified, the adapter polls `depth` for the active symbols
  within the weight budget.
- REQ-MD-013: The reference feed shall provide, per Deribit expiry, bid/ask/mark IV by strike and the
  forward; staleness is tracked the same way. The reference is optional: every pricing function shall
  work without it (it widens the bot's own belief set when absent, see `04` REQ-BEL-023).

**Recorder**

- REQ-REC-001: The recorder shall run independently of the trader and persist, for BTC and ETH: option
  best bid/ask and top-5 depth on change (throttled to 1 Hz per symbol), option trades, mark price/IV/
  greeks stream, index (1 Hz), perpetual best bid/ask and trades (1 Hz), funding, `exchangeInfo` daily,
  `exerciseHistory`, and Deribit book summaries every 60 s.
- REQ-REC-002: Storage is Parquet partitioned by `venue/stream/underlying/date`, written in ≤ 5-minute
  row groups, with exchange and receive timestamps in UTC nanoseconds.
- REQ-REC-003: The recorder shall write a gap log (stream, from, to, reason) for every disconnect or
  sequence break, and research code shall refuse to compute fill statistics across a gap.
- REQ-REC-004: The recorder shall survive restarts without duplicating or losing committed row groups.

**Verification tasks (close the "verify" rows)**

- REQ-MD-020: The implementation shall include a script `ops verify-exchange` that checks each
  **verify** row of §1 against the live or demo API and prints a table of confirmed/changed facts; its
  output is committed to `docs/exchange-facts-<date>.md` and this spec is updated.
- REQ-MD-021: The settlement rule shall be verified by comparing `exerciseHistory` prices for ≥ 20
  expiries with the mean of the recorded index over candidate windows; the window that reproduces the
  settlement to within 1 bp becomes the `pricing.settlement_window` parameter (`04` REQ-PRC-006).

## 3. Interfaces (shape, not final signatures)

```python
class OptionsExchange(Protocol):
    async def instruments(self) -> list[Instrument]: ...
    async def commission(self) -> FeeSchedule: ...
    async def account(self) -> OptionsAccount            # wallet, adjusted equity, IM, MM as reported
    async def positions(self) -> list[Position]: ...
    async def open_orders(self) -> list[Order]: ...
    async def place(self, req: OrderRequest) -> OrderAck          # LIMIT only; client id is mandatory
    async def place_batch(self, reqs: list[OrderRequest]) -> list[OrderAck]   # ≤ 10
    async def cancel(self, client_id: str) -> None
    async def cancel_all(self, underlying: str) -> None
    async def arm_kill_switch(self, underlying: str, countdown_ms: int) -> None
    async def heartbeat(self, underlyings: list[str]) -> None
    def stream(self) -> AsyncIterator[MarketEvent | UserEvent]
```

`FuturesExchange` mirrors the subset needed for hedging (book, funding, place/cancel, position, account).

## 4. Acceptance tests

- AT-MD-001 (REQ-MD-002): Given a recorded `exchangeInfo` and commission response, the instrument table
  contains every listed symbol with unit, tick, lot and `nakedSell`; changing the fee in the fixture
  raises `EXCHANGE_FACT_DRIFT` and blocks trading.
- AT-MD-002 (REQ-MD-003): A simulated 451 stops the adapter with no further requests sent.
- AT-MD-003 (REQ-MD-011): A snapshot with one quote aged 3001 ms marks that instrument stale and the
  book is skipped by the orchestrator.
- AT-MD-004 (REQ-MD-012): Dropping one diff message triggers a resync and no book with a gap is ever
  returned as fresh.
- AT-REC-001 (REQ-REC-003/004): Killing the recorder mid-write and restarting yields no duplicate rows,
  and the outage appears in the gap log.
- AT-MD-005 (REQ-MD-004): Under a replayed burst the adapter never exceeds 60% of the weight limit.
