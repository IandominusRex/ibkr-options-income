# Live paper validation (D7)

Answers the five questions in the design spec section 7.4
(`docs/superpowers/specs/2026-08-10-remediation-and-ios-app-design.md`).

> **Status: ANSWERED on 2026-12-30, from the paper account's own records.** The scaffold of August 2026 asked for
> hand-made sessions at autonomy `manual`. The system has instead traded on paper against IB Gateway since
> 2026-09-30, mostly at `full`, so the answers below are read from the `orders` table (paper rows created
> 2026-09-30 to 2026-12-29) and the service logs, not from a staged test. Where that differs from the method first
> written here, it says so. Nothing here was seen on a live account.

| # | Question | Answer | Evidence |
|---|---|---|---|
| 1 | Fill rate of a mid-price limit, by liquidity tier (n >= 20) | **58% filled, 5% partly filled** (77 and 6 of 132 sent entries) | table below |
| 2 | Does the reprice amend work (same order id)? | **Yes.** One order steps to a new limit and fills under one broker order id | An entry stepping down: AAPL 2.45 to 2.43 (order 378, broker id 3997). A buy-back stepping up: HOOD 0.61 to 0.63 (order 361, broker id 3669); also orders 363 SOFI, 365 PLTR, 373 META. One counter-case: HIMS on 2026-10-23 ended in IBKR's "Duplicate order id" with 3 of 10 filled |
| 3 | Is the BAG sign convention correct (negative limit = net credit)? | **Yes** | 12 rolls filled at negative limits; in every one the sold leg less the bought leg is the credit, at the limit or better (order 340: limit -0.08, bought 0.64, sold 0.72; order 132: limit -2.70, bought 6.90, sold 9.65). One more (order 159, HIMS) was booked in part from the broker's executions, and only its sold leg (0.70) is on file, so it says nothing about the sign |
| 4 | Does `greeks_source == "ibkr"` populate on this subscription? | **Yes, for most orders** | 220 of 284 entry and roll orders carry `ibkr`, 64 `black_scholes` (entries alone: 99 and 47) |
| 5 | Do Tier 3 names produce candidates end to end? | **Yes** for SOXL and MARA | SOXL 4 fills, MARA 2. RGTI had none and left the universe on 2026-12-22 |

## Q1: entries by tier

Entry orders (new puts and calls, rolls and closes left out) that reached the broker. "Filled" is the order's final
state, not its state after five minutes: the entry chase has run since October, so a plain mid limit left to rest was
not measured on its own.

| Tier | Sent | Filled | Partly filled | Cancelled |
|---|---|---|---|---|
| Megacap (AAPL, MSFT, GOOGL, AMZN, META, NVDA, AVGO, TSLA) | 50 | 33 (66%) | 3 | 14 |
| Other single names | 51 | 28 (55%) | 2 | 21 |
| Leveraged ETFs | 30 | 15 (50%) | 1 | 14 |
| Index and sector ETFs | 1 | 1 | 0 | 0 |
| **All** | **132** | **77 (58%)** | **6** | **49** |

Fourteen more entries were stopped by the send-time gate or a failed quote and never sent.

**Rolls fill far less often:** 12 filled and 1 filled in part, against 100 cancelled and 25 rejected. Many of those are
repeated tries of the same roll on later cycles, so this is a rate per try, not per roll.

## Q4: what it means for live

The hard stop (0% `ibkr`) is cleared: `live_execution.require_ibkr_greeks_when_live: true` would not block every live
trade. It would have refused the 64 of 284 orders (23%) that carried Black-Scholes greeks. Paper market data is not the
live subscription, so check the first live scan's share before relying on it.

## Conclusions and config changes

- `execution.reprice_enabled` (Q2) and `monitor.roll_execution_enabled` (Q3) are both on in paper and behave as designed.
- `require_ibkr_greeks_when_live` stays `true` (Q4).
- Still true at cutover: the first live run is one small position, with the mode banner and the `[CONFIRM LIVE]` tap
  checked (`SETUP.md` section 11).
