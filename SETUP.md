# Setup Guide

Everything you need to get the system running, from a fresh machine to your first approved trade.

---

## 1. Prerequisites

Before you start, make sure you have:

- **Interactive Brokers account** with **IB Gateway** installed (recommended over TWS — lighter
  weight, no desktop UI overhead, same API surface). Download from
  [ibkr.com](https://www.interactivebrokers.com/en/trading/ibgateway-latest.php).
  TWS also works but uses different default ports (see Step 4).
- **Python 3.12 or newer.** Check with `python3 --version`.
- **The Claude Code CLI** installed and signed in. Check with `claude --version`.
  If not installed, follow the Claude Code setup instructions at [claude.ai/code](https://claude.ai/code).
  **Or**, if you don't have `claude -p` access, install [Ollama](https://ollama.com) and set
  `claude.backend: "ollama"` instead — see §14.
- **A Telegram account.** You will create a bot to receive trade alerts and approve trades.

---

## 2. Install the project

```bash
# Clone or download the project folder, then:
cd "IBKR Investments"

# Create a virtual environment
python3 -m venv .venv
source .venv/bin/activate          # macOS/Linux
# .venv\Scripts\activate  | .venv\Scripts\activate.bat       # Windows

# Install all dependencies
pip install -e ".[dev]"
```

To also enable the Streamlit dashboard (currently archived to `Archive/dashboard/`; restore it to `dashboard/` first):

```bash
pip install -e ".[dev,dashboard]"
```

### Social + news sentiment (optional, but recommended — all free)

The scan blends a **composite sentiment** read (StockTwits + news headlines + optional Reddit)
into each candidate, surfaced on the `/scan TICKER` deep-dive card and to Claude. Install the
extra to enable it:

```bash
pip install -e ".[dev,sentiment]"
```

This pulls `vaderSentiment` (offline NLP scorer), `curl_cffi` (needed to reach StockTwits, which
sits behind Cloudflare), and `praw` (Reddit). **No API keys or payment are required** — StockTwits
and news (via yfinance) work out of the box. If the extra is not installed, the scan still runs;
sentiment simply reports "no data" and contributes nothing.

**Reddit is optional and off until you add credentials.** If you already have a Reddit app that
Reddit approved, set `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` in `.env`. Without them, the
Reddit source is skipped and the composite uses StockTwits + news only. **A new app can no longer
be created self-service** (§24 "Reddit access"). (The old unauthenticated `.json` URL trick no
longer works — Reddit blocks it at the edge.)

---

## 2b. Create your own config files

The repo ships **templates** in their own folder, `config/examples/`: `settings.yaml`,
`risk_limits.yaml`, `scoring_weights.yaml`, `universe.yaml`, `spreads.yaml` (the daily
credit-spread system, off by default), `news.yaml` (the News thread, §17 — on by default) and `value.yaml` (the value book's
scorecard, Part 1 — §19).
Your own copies sit directly in `config/` under the same names and are **git-ignored**, so your
account IDs, limits, weights and universe never reach GitHub:

```bash
for f in settings risk_limits scoring_weights universe spreads news value; do
  cp config/examples/$f.yaml config/$f.yaml
done
```

Edit `config/settings.yaml` and friends from then on. If one of your files is missing, the system
falls back to the example and logs a warning, so a fresh clone still runs. **When you pull an
update that adds new config keys**, the code defaults cover them; diff your file against the
example (`diff config/settings.yaml config/examples/settings.yaml`) to adopt any new setting
explicitly. The test suite always reads the examples (`IBKR_CONFIG_USE_EXAMPLES=1`, set in
`tests/conftest.py`), never your copies. The other files directly in `config/` (`research*.yaml`,
`symbol_directory_overrides.yaml`, `universe_archive.yaml`, `news_playbook.yaml`) are shared
reference data and stay committed.

---

## 3. Configure your secrets (.env)

Your broker account ID and Telegram credentials are kept in a file called `.env` that is never
committed to git.

```bash
cp .env.example .env
```

Now open `.env` in any text editor and fill in three values:

```
IBKR_ACCOUNT=U1234567          # Your IBKR account ID (optional — uses first account if blank)
TELEGRAM_BOT_TOKEN=123456:ABC…  # From @BotFather on Telegram
TELEGRAM_CHAT_ID=-1003902780355 # Group chat ID (negative for groups/supergroups)

# Forum-topic (thread) IDs — one per purpose. Defaults match a common setup; override
# per-group. Leave a value empty to send that category without a thread (General topic).
TELEGRAM_THREAD_SCAN=2     # System/ops: scan-started pings, startup, overrun warnings
TELEGRAM_THREAD_CSP=52     # Cash-secured put candidates
TELEGRAM_THREAD_CC=54      # Covered-call candidates
TELEGRAM_THREAD_BUY=56     # Buy-to-own recommendations
TELEGRAM_THREAD_ACCOUNT=58 # Account snapshot
TELEGRAM_THREAD_SPREADS=4308 # Daily credit-spread system (src/spreads/)
TELEGRAM_THREAD_NEWS=4409  # News thread (src/news/, §17)
TELEGRAM_THREAD_VALUE=     # Value book thread (src/value/, §19 step 10); empty = the main chat
TELEGRAM_THREAD_COMMUNITY= # Weekly community scan summary (§24); empty = the main chat
BLUESKY_HANDLE=            # Optional, for the community scan (§24): your Bluesky handle
BLUESKY_APP_PASSWORD=      # Optional, §24: an app password, never your account password
FINNHUB_API_KEY=           # Optional free Finnhub key (§17); empty = Finnhub dormant

LIVE_TRADING=false              # Keep false until you are ready to go live
```

### How to create a Telegram bot

1. Open Telegram, search for **@BotFather**, and start a chat.
2. Send `/newbot`, choose a name (e.g. "MyIBKRBot"), and copy the token it gives you.
3. Add the bot to your group and send any message in the target topic/thread, then visit
   `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser.
4. Find `"chat":{"id":...}` in the response — that negative number is your `TELEGRAM_CHAT_ID`.
5. If using a forum-type supergroup with topics, find `"message_thread_id":...` in the same
   response — that number identifies the topic the message was sent in. Repeat this for each
   topic you want the bot to use, and set the corresponding `TELEGRAM_THREAD_*` variable
   (`TELEGRAM_THREAD_SCAN`, `TELEGRAM_THREAD_CSP`, `TELEGRAM_THREAD_CC`, `TELEGRAM_THREAD_BUY`,
   `TELEGRAM_THREAD_ACCOUNT`, `TELEGRAM_THREAD_SPREADS` for the optional daily credit-spread
   system, `TELEGRAM_THREAD_NEWS` for the News thread, §17, and the optional
   `TELEGRAM_THREAD_VALUE` for the value book's messages, §19). Leave a variable unset for DMs or
   plain (non-forum) groups.

---

## 4. Configure IBKR connection (IB Gateway)

This project uses **IB Gateway** (not TWS). Gateway is a minimal headless process — no charting
UI, lower memory, and it doesn't steal your screen. The API surface is identical.

**Port reference** (IB Gateway defaults differ from TWS):

| App | Paper | Live |
|---|---|---|
| **IB Gateway** | **4002** | **4001** |
| TWS | 7497 | 7496 |

`config/settings.yaml` is pre-configured for IB Gateway (`paper_port: 4002`, `live_port: 4001`).
If you ever switch to TWS, update those values to match.

### Enable the API in IB Gateway

1. Open IB Gateway and log in to your **paper** account.
2. Go to **Configure → Settings → API → Settings**.
3. Check **"Enable ActiveX and Socket Clients"**.
4. Confirm **Socket port** is `4002` — this matches `config/settings.yaml → ibkr.paper_port`.
5. Uncheck **"Read-Only API"** so the system can place orders.
6. Click **OK** and restart Gateway if prompted.

### Verify the connection

Start IB Gateway, then run:

```bash
python -m scripts.healthcheck
```

You should see your account number, net liquidation value, and open positions printed to the
terminal. If you see a connection error, double-check the port and that the API is enabled.

When any AI path uses Ollama (`claude.backend`, `news.llm.backend`, `research.summary.backend`, or `spreads.ai.ollama_fallback`), the healthcheck also prints an
`Ollama backend : OK/WARN …` line — it confirms the local server is reachable and the configured
`ollama_model` is pulled. A `WARN` (server down, or model not pulled) never fails the healthcheck:
LLM enrichment is optional and the pipeline runs deterministically without it. Fix a WARN by
starting Ollama (the Ollama.app, or `ollama serve`) and running `ollama pull <model>`.

### Automating Gateway login with IBC (recommended for unattended operation)

Gateway forces a full re-login roughly every 24 hours, and until that happens it just sits
disconnected — the intraday loop's own reconnect logic can't help, because there's no one to
click through the login screen. A 2026-08-27 log investigation found exactly this: real
`Error 1100` ("half-dead socket") incidents during actual RTH, plus a 5+ hour disconnected
stretch after one nightly restart because the operator wasn't awake to re-authenticate. This is
a Gateway-uptime problem, not a market-data-subscription problem — a bigger data plan doesn't
fix it.

[IBC](https://github.com/IbcAlpha/IBC) automates the login screen and the restart dialogs so a
human doesn't have to. **What it can't do:** if your account uses IBKR Mobile push-notification
2FA, IBC cannot tap "approve" on your phone for you — that's a deliberate security control, not a
gap in IBC. What it changes in practice:

- **Daily restart** — set an Auto Restart time (below) and Gateway restarts itself each day
  *without* a fresh login, because it reuses the current session's credentials. No 2FA tap needed
  for this one.
- **A missed/timed-out 2FA prompt** — IBC re-triggers the login sequence automatically
  (`ReloginAfterSecondFactorAuthenticationTimeout=yes` + `TWOFA_TIMEOUT_ACTION=restart`) so a
  fresh push is always waiting whenever you next pick up your phone, instead of requiring you to
  notice, open Gateway, and click through the login screen yourself.
- **Once a week**, IBKR requires a full cold restart (Sunday, credentials from auto-restart don't
  carry across it) — you'll still need to tap one push notification then.

**Install** (already done on this machine if you're reading this after the 2026-08-27 setup;
steps below are for a fresh machine):

1. Download the macOS build from the [IBC releases page](https://github.com/IbcAlpha/IBC/releases)
   and unzip it to `~/Applications/ibc`, then make its scripts executable — the zip drops the
   execute bit, and `start_gateway.sh` refuses to launch ("IBC not found") without it:
   `chmod u+x ~/Applications/ibc/*.sh ~/Applications/ibc/scripts/*.sh`.
2. The repo ships a pre-configured `config.ini` you copy over the extracted one — see below for
   what's set and why. Version note: `scripts/ibc/start_gateway.sh` launches the **newest**
   `~/Applications/IB Gateway <version>` folder it finds (since 2026-10-10; it was pinned to
   10.47), so upgrading is: run the new Gateway installer, then restart Gateway (`./ibkr stop`
   then `./ibkr start`, outside market hours). Keep the old folder until the new version has
   logged in once — it is the rollback (`export TWS_MAJOR_VRSN=10.47` pins it).

**`~/Applications/ibc/config.ini` — settings changed from the shipped defaults**, all
login/session-flow only; nothing order- or trade-related was touched (`AllowBlindTrading`,
`ConfirmCryptoCurrencyOrders`, etc. are left at their shipped defaults):

| Setting | Value | Why |
|---|---|---|
| `IbLoginId` / `IbPassword` | *(blank)* | Supplied at launch from `.env` via `scripts/ibc/start_gateway.sh`, never written to this file |
| `TradingMode` | `paper` | Fallback default if the wrapper script isn't used; the wrapper itself derives this from `.env`'s `LIVE_TRADING` so Gateway's mode can never drift from the app's own live-trading gate |
| `ExistingSessionDetectedAction` | `primary` | Unattended-safe: our session keeps running rather than hanging on a manual prompt |
| `AcceptNonBrokerageAccountWarning` | `yes` | Auto-confirms the paper-account disclaimer dialog (login-flow only) |
| `AcceptIncomingConnectionAction` | `reject` | IBC's own recommended setting — matches this system's existing behavior, since local (127.0.0.1) API connections already don't trigger this dialog on this setup |
| `ReloginAfterSecondFactorAuthenticationTimeout` | `yes` | Auto-retries the login sequence on a missed 2FA push instead of exiting |
| `SecondFactorAuthenticationExitInterval` | `60` | Seconds IBC waits for login to finish after you tap approve |
| `AutoRestartTime` | `10:00 AM` | **Machine-local time.** Left blank until 2026-10-10, which left Gateway on its default 11:45 PM — on a Singapore machine that is 11:45 ET, mid-session, and it knocked out a scan every trading day. 10:00 AM SGT is 22:00 ET: after the EOD report, before the evening pre-market digest. Applied (and persisted into Gateway's own config) when IBC next starts Gateway |

**One-time GUI step:** open Gateway → **Configure → Settings → Lock and Exit**, and set **Auto
restart** (not *Auto logoff*) to a time a little before your account's nightly forced-restart
window (commonly ~23:45–00:45 ET, but this varies; the box is in the **machine's local time**, not
ET — or set `AutoRestartTime` in IBC's `config.ini`, which overrides it — watch the first day's `logs/system-approval.log` for
`Error 1100` timing if you're not sure, and adjust). This is what lets the daily restart skip
2FA. If you ever see a "Trusted IPs" dialog block a local connection, add `127.0.0.1` under
**Configure → Settings → API → Settings** — not needed on this setup today, but the fallback if
`AcceptIncomingConnectionAction=reject` ever behaves differently after a Gateway update.

**Credentials:** add to `.env` (see `.env.example`):

```bash
IBKR_LOGIN_ID=your_ibkr_username
IBKR_LOGIN_PASSWORD=your_ibkr_password
```

**Manual dry run first** — don't skip this:

```bash
./scripts/ibc/start_gateway.sh
```

Watch for the push notification and approve it, then confirm Gateway comes up and
`python -m scripts.healthcheck` connects normally. Only once this works should you wire it into
launchd for unattended auto-start.

**Auto-start with launchd:** `./ibkr install --with-gateway` (see §6c "Run it as a background
service (launchd)") writes and loads the `com.ibkr.gateway` `LaunchAgent` for you —
`RunAtLoad`, `KeepAlive: false` (IBC owns Gateway's own restart cycle, including the daily
restart the "One-time GUI step" above configures, so launchd shouldn't fight it by relaunching
the wrapper script itself). There's exactly one way to install this agent; don't hand-write a
plist for it. `--with-gateway` installs it *alongside* `com.ibkr.supervisor` (the Python
daemons) in the same command — the daemons' own `connect_with_retry` backoff already tolerates
Gateway not being up yet at boot, so which one launchd starts first doesn't matter. To add
`com.ibkr.gateway` to an already-installed stack, re-run `./ibkr install --with-gateway`; to
remove it, `./ibkr uninstall` and re-`install` without the flag.

The agent runs `start_gateway.sh` as a child of the repo's `.venv/bin/python` rather than
exec'ing it directly. macOS privacy protection (TCC) refuses launchd's `/bin/bash` access to
anything under `~/Desktop` (`logs/launchd-gateway.log`: `Operation not permitted`, exit 126),
while the venv python already holds that grant — the supervisor agent depends on it too.

---

## 5. Configure your universe and risk limits

These files control which stocks the system watches and how aggressively it trades. Open them in a
text editor:

### `config/universe.yaml`

Add the tickers you want the system to scan for covered calls and cash-secured puts.
The `would_own` list is the set of stocks you are genuinely happy to be assigned (i.e. own at the
strike price if the put is exercised). The `indexes:` list is scanned for CC opportunities; CSPs
are only generated for symbols that also appear in `would_own`.

**`actively_wheeling:`** (2026-08-27) is a subset of `would_own` — the core names scanned every
15-min cycle the way all of `would_own` used to be (gated by `market_data.intraday_rescan_move_pct`,
see below). Everything in `would_own` but *not* in `actively_wheeling` is "dip-watch": not scanned
every cycle at all, only pulled into a scan once its live spot has **dropped** past
`market_data.dip_pull_in_pct` (default 3%) since its last fetch — a rally is never a reason to sell
a new put on a name outside the core rotation. Keep `would_own` broad (anything you'd genuinely
accept assignment on) and `actively_wheeling` narrow (what you actually want checked constantly) —
a large `would_own` with a small `actively_wheeling` costs almost nothing extra per cycle, since
dip-watch names are cheap price-only probes, not option-chain fetches.

Note that holding a name does not move it out of its bucket: a held `actively_wheeling` name keeps
its 0.5% either-way gate *and* gains the 2%-rally trigger, and a held dip-watch name keeps its 3%
dip trigger and gains the same. The rules add up rather than replacing each other (2026-08-28).

**2026-11-14 (risk envelope).** The shipped template drops UPRO and DPST (out of `indexes`,
`would_own`, `actively_wheeling` and `leveraged_etfs`; their `sectors`/`strike_bands` tags and their
`leveraged_sizing.leverage` entries stay so a lot you still hold keeps its sector and its leverage), takes
TQQQ and SOXL out of `actively_wheeling` (they stay `would_own`, dip-watch, and a CSP on either opens only
through the drawdown sleeve), moves QQQ into `actively_wheeling`, and adds SOXX (SOXL's unlevered twin) to
`indexes` and `would_own` as dip-watch with `sectors: SOXX: semis`. Your private `universe.yaml` is not
touched by an update: make the same edits by hand, add `SOXX` to `regime.tech_linked` in your private
`risk_limits.yaml`, add `market_data.reference_iv_symbols: [SPY]` and
`market_data.reference_price_symbols: [SPY, "^VIX", "^VXN"]` to your private `settings.yaml` (the code
defaults match, so this only makes them visible), then run `python -m scripts.backfill_prices` once so SOXX,
SPY, `^VIX` and `^VXN` have price history (the IV sanity check needs the last two: until they exist, index ETFs are never flagged) (SPY's IV restarts with the next EOD run; `python -m
scripts.backfill_iv --symbols SPY,SOXX` fills the past year if you want rank history immediately).

Tickers you've decided you'll never trade don't need to stay in `universe.yaml` at all — move them
to `config/universe_archive.yaml` instead (reference-only for trading; the weekly community scan reads its tickers and
leaves them out, §24) so the reasoning is easy to find later instead of just disappearing.

**Adding a new ticker:** After adding a symbol to `universe.yaml`, run the IV and price
backfills to seed one year of history for it — otherwise IV Rank will be unavailable (IV score
suppressed) and the first scans will pull full price histories from yfinance on demand:
```bash
python -m scripts.backfill_iv
python -m scripts.backfill_prices
```
(`backfill_iv --symbols NEWTICKER` backfills just the new symbol instead of the whole universe,
if you'd rather not re-run the full set.) Also add the symbol to the `sectors:` map so
concentration limits work correctly. For an
extreme-IV leveraged ETF, optionally add a `strike_bands:` override so its ~0.25-delta strike is in
scope immediately (otherwise the IV-scaled band fills in once the backfill/EOD has stored its IV).

### `config/risk_limits.yaml`

Conservative defaults are pre-configured. Key settings to review:

**`portfolio:` block (D1, Task 9) — three constraints, each in its own unit.** The order of
application is fixed in code (`engine/capital.resolve_caps`), not configurable: the cash reserve
comes off `excess_liquidity` first, and the CSP budget is a percentage of what's left
("deployable cash") — expressing both against gross cash would let the two knobs contradict each
other.

| Setting (YAML path) | Default | What it means |
|---|---|---|
| `portfolio.cash_reserve_pct` | 20.0 | Job 1 (feasibility). Reserve held free at all times, as a % of available cash (`excess_liquidity`). The reserve is the **greater** of this and `cash_reserve_absolute` — subtracted first, before anything else. |
| `portfolio.cash_reserve_absolute` | 10000 | Job 1. Absolute-dollar floor on the reserve. At $100k cash it's inert (20% = $20,000 already exceeds it); on a smaller account it dominates — e.g. at $16k cash the 20% reserve would be $3,200, but the $10,000 floor wins. |
| `portfolio.max_csp_allocation_pct_of_deployable` | 100.0 | Job 1. Total CSP collateral as a % of **deployable cash** (cash minus the reserve above) — not of net liq, not of gross cash. Lower it to hold room for share purchases (Phase 4). |
| `portfolio.max_risk_units_per_ticker_pct` | 5.0 | Job 2 (concentration), % of net liq, measured in **risk units** (`collateral × IV × √(DTE/365)`) rather than raw collateral — share price is not a risk measure. **Not comparable to the old collateral-based percentage** (risk units are typically 0.05–0.30× collateral). Examined via `scripts/capacity_report.py`: AMD's single lot alone costs ~3.06% of NLV in risk units at $300k/$100k, the floor below which AMD becomes unreachable — 5.0 is a deliberate, human-reviewed choice near the permissive end of the viable 3.1–5.0 range, not an inherited number. |
| `portfolio.max_risk_units_per_sector_pct` | 25.0 | Job 2, same unit, per sector (uses the `sectors:` map in `universe.yaml`). |
| `portfolio.max_collateral_per_ticker_pct` | 10.0 | Job 2 fallback: raw-collateral cap used only when IV is unavailable (strictly more conservative than the risk-unit cap). |
| `portfolio.max_large_positions` | 2 | Job 3 (deliberateness). How many concurrent positions may exceed `max_collateral_per_ticker_pct` via a large-position slot (raised 1 → 2 on 2026-09-23). Measured on **cumulative** per-ticker collateral — what the account already holds in the name plus the new lot — so a name already at the cap can't quietly take another. Each slot is still individually bounded by `max_pct_per_ticker_large`, so two slots means up to 50% of net liq combined across both names, not a change to either one's own ceiling. |
| `portfolio.max_pct_per_ticker_large` | 25.0 | Job 3. Hard ceiling for a large-slot position, **cumulative** raw collateral in one ticker as % of net liq. This is also the backstop on the paths that can't seed the risk-unit tallies from live IV (the order-approval re-gate, the single-ticker deep-dive, the CSP sizer): whatever those paths know about a candidate's IV, one name can never exceed this in raw collateral. |
| `portfolio.broad_index_etfs` / `broad_index_etf_collateral_pct` | `[QQQ]` / 15.0 | The index class (risk envelope, 2026-11-15, ruling E9): **one** lot of a listed broad-index ETF that the account does not hold yet may reach this share of net liq without a large-position slot (and without the raw-collateral fallback cap); a second lot needs a slot as any name does. It still counts in the sector, CSP, cash, U_ew and S10 tests. SMH and SOXX stay out; SPY joins at the E3 cutover. Absent from a private copy: no class (`[]`). Copy both keys into `config/risk_limits.yaml` to use it. |
| `portfolio.max_new_positions_per_run` | 10 | Max new positions a single scan may propose. New live users should start at 1–3. |
| `covered_call.delta_min` / `delta_max` | 0.20 / 0.35 | Delta range for covered-call strikes |
| `covered_call.min_strike_vs_basis` | 1.00 | Reject CC if strike is below cost basis (prevents locking in a loss on the shares) |
| `cash_secured_put.delta_min` / `delta_max` | 0.20 / 0.35 | Delta range for cash-secured-put strikes (widened 2026-09-23 from 0.15/0.30 — now the same band as covered calls, for more premium at the cost of a higher assignment rate) |
| `cash_secured_put.max_contracts` | 10 | Hard cap on contracts per single CSP candidate |
| `cash_secured_put.max_spread_pct` | 8.0 | An opening put's bid-ask spread cap, % of mid (tighter than `liquidity.max_bid_ask_spread_pct`, which still governs covered calls and rolls). A put over it is refused with `illiquid_spread_wide` on the card and again by the Rules Engine. Absent from your private copy = no put-only cap: copy the key in. Applies to the names on `liquidity.tight_symbols`; every other name uses the next row. |
| `liquidity.tight_symbols` / `liquidity.other_max_bid_ask_spread_pct` / `cash_secured_put.other_max_spread_pct` | `[QQQ]` / 12.0 / 12.0 | **Liquidity tiers (2026-12-23).** QQQ, the most traded name, keeps the caps above (10% for any option, 8% for an opening put); every other name may be up to 12% wide, for puts and covered calls alike (a 14-day study found single names' put spreads cluster at 8-12% of mid, and that 12% takes the name-days with a tradable strike from 78 to 118 where 15% adds almost nothing). Open interest and volume are unchanged, and so are the premium trial, the robust-RV lane and rolls. Names are matched on the option's underlying, any case. A key missing from your private copy means every name keeps the ordinary cap (copy them in); an empty `tight_symbols` list with an `other_` key set means **every** name uses the looser cap. |
| `cash_secured_put.delta_edge_margin` / `delta_edge_margin_non_ibkr` | 0.015 / 0.025 | How far inside the delta band an opening put's card must sit: the card's delta must be at least `delta_min` plus the margin and at most `delta_max` minus it (0.015 when its delta is IBKR's own, 0.025 for a Black-Scholes or Yahoo one). A put outside it is refused with `delta_out_of_range`. The send-time check keeps the plain band, so a delta that drifts a little between the card and the send still goes. Absent from your private copy = 0.0 (the plain band): copy the keys in. |
| `<strategy>.dte_min` / `dte_max` | 7 / 28 | Days-to-expiry range for new positions |
| `events.earnings_blackout_days` | 14 | Reject candidates that live through / open within N days of earnings |
| `income.require_vrp_edge` | true | **Primary income gate for covered calls and cash-secured puts.** Reject a candidate whose credit doesn't clear Black-Scholes fair value priced at *realised* vol (HV30) plus `ideal_zone.min_credit_edge_pct` — the variance-risk-premium thesis made explicit. Reason code `premium_below_fair_value`. Missing ideal-zone data is never a rejection, only a missed optimization. **Rolls are exempt** (along with the ROC/yield floors below) — a breach roll deliberately pays under the new strike's fair value; a roll's economic control is the `roll:` block of `config/settings.yaml` (`RollCfg`) — the net-credit floor (`new_leg.min_net_credit`, or the capped `cc.max_debit` for a keep-shares call), same-or-better strike, unchanged contract count and the chain limits — enforced by the Rules Engine itself (`roll_net_below_floor`, `roll_strike_worse`, `roll_contracts_mismatch`, `roll_debit_not_allowed`, `roll_limit_reached`, `roll_extension_cap`) and again by the roll executor. |
| `income.min_roc_pct` | 0.15 | Noise floor only (the primary gate above replaced it). The old default of 1.0 was a hidden ~25–30% IV floor that made every low-vol name (SPY, GLD, TLT, sector ETFs) unreachable regardless of the actual variance-risk-premium edge. |
| `income.min_annualized_yield_pct` | 0.0 | Noise floor only, same history as above (old default 12.0). |
| `liquidity.min_option_volume` | 10 | Minimum daily option volume. Consider increasing to 50 for multi-contract positions. |
| `iv.min_iv_rank` | 30 | Only sell premium when IV rank is at least this (when known) |
| `iv.live_band_ratio` | 1.5 | A live IV is trusted only below this many times the name's stored IV; above it the stored IV is used instead, so one bad reading cannot make a put look rich. A live IV below the stored one is always used. An absent key means no band, so keep the line |
| `iv.open_iv_flag_ratio` / `open_iv_flag_vs_close` / `open_iv_flag_until_et` | 1.10 / 1.15 / "10:00" | **Record only** (week review R8). An opening put card made before 10:00 ET whose ATM IV is at least 1.10x its own IBKR contract IV, or at least 1.15x the prior close's stored IV, writes one `open_iv_flag` row per name per day to `sizing_actions` (read it in `scripts/sizing_report.py`). It changes no verdict, size or price; there is no switch to make it refuse. An absent key reads these values. |
| `live_execution.min_live_premium_ratio` | 0.80 | Send-time floor: reject a fill if the live mid drops below this fraction of the approved premium (IV-crush guard). 0 disables. |
| `live_execution.require_ibkr_greeks_when_live` | true | In LIVE mode, the delta re-gate requires IBKR-sourced greeks (never the paper yfinance fallback). |
| `live_execution.max_live_spread_pct` | 10.0 | Send-time cap on the fresh quote's bid-ask spread, % of mid, for an opening put or covered call (a roll is exempt): a wider market refuses the order with `live_spread_wide`. Absent = 10.0; 0 turns it off. |
| `live_execution.other_max_live_spread_pct` | 15.0 | The same cap for every name not on `liquidity.tight_symbols` (2026-12-23), looser than the 12% a card may pass at so it keeps drift room at send. Absent = every name uses `max_live_spread_pct`. |
| `live_execution.require_ibkr_delta_at_send` | true | An opening put is refused at send time, in paper too, when the fresh quote has no delta or its greeks did not come from IBKR (`live_greeks_required`). Covered calls keep the paper fallback. Absent = true. |

The `ideal_zone:` block tunes the **ideal strike / ideal credit / action levels** shown beside every
contract, and changes what the cards and the reasoning prompt say. The strike band, action levels,
and (only if you raise `zone_fit` in `scoring_weights.yaml`) ranking are display/ranking-only. The
one exception is `min_credit_edge_pct`: it sizes `min_credit`, which — when `income.require_vrp_edge`
is on (the default) — **is** the primary income gate (see the `income:` table above).

| Setting (YAML path) | Default | What it means |
|---|---|---|
| `ideal_zone.em_lo_mult_call` / `em_lo_mult_put` / `em_hi_mult` | 0.30 / 0.18 / 1.20 | Where the ideal strike band sits, in expected moves (1σ = spot × IV × √(DTE/365)). Both CC and CSP screen 0.20–0.35Δ, but puts and calls do NOT map to the same sigma distance at equal delta, so the **inner-edge floor** is split per right: a 0.20–0.35Δ call sits at ~0.48–1.17σ (`em_lo_mult_call: 0.30` covers it with margin), while a 0.20–0.35Δ put can run as close as ~0.21σ on a high-vol/long-DTE name at the 0.35-delta end (`em_lo_mult_put: 0.18` covers it with ~0.03σ margin). A single shared floor can't satisfy both — low enough for the widened put range also drags the CALL inner edge close enough to spot to let a ~0.46-delta covered call read "in zone" (`tests/test_output_fidelity.py::test_ideal_call_band_never_endorses_an_at_the_money_write`). `em_hi_mult` (the outer edge) stays shared — 1.20 brackets both rights' outer bound with margin. After the band snaps to a level, its inner edge is clamped back to the right's own floor, so it can never slide to at-the-money. |
| `ideal_zone.support_pull_pct` | 3.0 | How close a support/resistance level must be (% of the band edge) for the band to snap to it. The snap moves the **outer** edge onto the level; the inner edge stays clamped at the right's own `em_lo_mult_call`/`em_lo_mult_put`, so the band stretches rather than sliding toward spot. |
| `ideal_zone.earnings_widen_mult` | 0.25 | Extra cushion, in expected moves, when earnings fall inside the option's life |
| `ideal_zone.min_credit_edge_pct` | 10.0 | **Feeds the primary income gate.** Premium demanded over Black-Scholes fair value priced at *realised* vol (HV30). The floor is priced at **that contract's own strike** (not the band's anchor) and is never below the `income.min_roc_pct` / `min_annualized_yield_pct` noise floors, so "clears fair value" means the credit beats all three. When `income.require_vrp_edge` is true (default), a candidate whose premium falls below this floor is rejected with `premium_below_fair_value` — raise to insist on a richer entry, at the cost of fewer candidates. |
| `ideal_zone.buy_margin_of_safety_pct` | 8.0 | Discount applied to the analyst mean target when placing the "buy shares below" level |

The auto-close circuit breakers live in `config/settings.yaml → automation`:

| Setting (YAML path) | Default | What it means |
|---|---|---|
| `automation.max_auto_trades_per_day` | 10 | Max new-exposure entry orders opened per ET trading day (auto or manual). 0 disables. |
| `automation.daily_loss_halt_pct` | 3.0 | Auto-engage the `/halt` kill switch when today's **mark-to-market** loss exceeds this % of net liquidation — measured from the prior EOD position snapshot's summed `unrealized_pnl`, not fill cashflow (D3: a day the system sells premium into a real drawdown always shows a positive *cashflow*, so the old cashflow-based measure never caught it). 0 disables. |
| `automation.drawdown_halt_pct` | 6.0 | Auto-engage the `/halt` kill switch when net liquidation falls this % below its highest level of the last `drawdown_window_days` sessions (`portfolio_snapshots.window_high_net_liq`, read from the monitor's 15-minute snapshots). A rolling window, not an all-time peak, so a standing drawdown does not re-halt every morning (2026-11-05). Catches a slow bleed that no single day's loss trips. 0 disables. |
| `automation.drawdown_window_days` | 3 | Sessions the drawdown high is taken over, and how long a `/resume` on a drawdown halt holds (a daily-loss resume still lapses at the end of its ET day). |
| `automation.max_loss_multiple` | 2.0 | The loss line: cost-to-close reaching this multiple of the entry credit. Shorts on `leveraged_etfs` are bought back (checked every 15 minutes during the intraday loop); every other short gets an information-only loss-line alert — since 2026-10-11 a roll is proposed only on a strike breach near expiry (see `roll:` below). 0 disables both. |
| `automation.auto_close_enabled` | true | Enable auto-close: both risk-reducing loss-side exits (buy-to-close at max\_loss\_multiple × entry credit) and profit-takes (`scheduler.profit_take_pct`, 50% by default, or a per-strategy/entry-DTE `scheduler.profit_take_schedule` row) buy to close automatically when true; alert-only when false. Independent of the autonomy rung (`/autonomy`) — that ladder governs opening new exposure only, not closing an existing position. |

The intraday loop's own ceiling lives in `config/settings.yaml → scheduler`:

| Setting (YAML path) | Default | What it means |
|---|---|---|
| `scheduler.intraday_step_timeout_minutes` | 12 | Ceiling on **one step** of the intraday cycle (audit 2026-12-15). A read-only step (hedge quote capture, fill reconciliation, the position audit, the pre-scan data-farm probe) still running at this many minutes is **cancelled** and the cycle goes on, with one message in the scan thread. A step that may have an order in flight (profit-take, loss exit, the breaker check, capital release, the hedge, HP, LES, the Mastermind triggers) is **never cancelled**: it posts one "Intraday step overdue" message and is awaited to its end. Keep it above the slowest legitimate step; there is no automatic restart. |
| `market_data.scan_priority` | `[]` (the example lists 17 names) | The order equal-priority names go in a budgeted intraday cycle (week review R4): a list of tickers; a name off the list goes after the listed ones, alphabetically. It only breaks ties: a retry, a name that cleared the score floor and a bigger mover still go first, so the cycle's chain-fetch budget still only demotes. Empty or absent is alphabetical order. |
| `execution.entry_chase.interval_seconds` / `max_reprices` / `step_pct` / `timeout_minutes` / `max_concession_pct` / `regate_each_reprice` | 40 / 4 / 0.25 / 7 / 3.0 / true | How a **new short put or call** is chased toward a fill (week review R5), while `execution.reprice_enabled` is true: every 40 s the limit steps a quarter of the way to the fresh bid, four times, and the order is cancelled after 7 minutes. It never goes below the initial mid less `max_concession_pct`, nor the fresh bid plus a quarter of the fresh spread, nor `min_live_premium_ratio` times the approved premium, and with `regate_each_reprice` the send-time gate re-runs on a fresh quote before each step (a delta out of band, a spread over `live_execution.max_live_spread_pct`, a collapsed premium or a missing IBKR delta ends the chase and cancels the order). Each step is written to the order's detail (`step n: bid= ask= spread=% limit=`). Closes, rolls, the hedge and stock orders keep `execution.reprice_interval_seconds`, `max_reprices`, `reprice_step_pct` and `fill_timeout_minutes`, as does an entry whose `entry_chase` block does not validate. A seven-minute chase can delay the next order in the same send pass. |

### Checking what's actually tradeable

After tuning the caps above, check their real effect instead of guessing: the capacity report
prints one row per `would_own` symbol — how many contracts fit at a given account size right now,
and which constraint (`cash`, `ticker_risk`, `sector_risk`, `csp_budget`, `ticker_collateral`,
`large_slot`, `large_ceiling`, or blank if it simply hit the per-candidate contract cap) would stop
the next one.

```bash
python -m scripts.capacity_report --net-liq 300000 --cash 100000   # hypothetical account size
python -m scripts.capacity_report                                   # live account via IBKR
```

Each row is independent — it answers "what could this symbol do on its own," not "what's left
after other candidates already took their share" (that greedy, shared-budget accounting is what
the real scan and the risk gate do). It's read-only: it never places, sizes for execution, or gates
an order. Run it whenever you change a `portfolio.*` cap to make sure a clear majority of your
`would_own` list is still reachable — a cap tight enough to quietly exclude most of the universe is
exactly the kind of bug this report exists to catch.

**Reviewing the universe itself:** `python -m scripts.universe_report` (read-only; `--date YYYY-MM-DD`)
prints one row per name on the effective universe (IV/RV median over a year, beta to SPY and QQQ,
correlation with the account's daily returns, the share of candidate quotes within the name's own spread cap
(QQQ's tight one, the looser one for every other name) and the share of sessions with at least one such
quote, over the last 14 days kept, the wheel's closed trades and P&L) with flags (`iv_rv_below_1_05`,
`liquidity_fail` when under 70% of sessions had a quote within the cap, `unmeasured`), and
the whole-list check that at least a third of `actively_wheeling` sits outside `regime.tech_linked`.
It writes `data/reports/universe_review_<date>.md` and changes nothing: editing `universe.yaml` stays
your decision.

**Scoring the two free streams** (read-only, no new Claude call): `python -m scripts.score_spreads_plans` scores
the stored spreads day plans' bias against SPY's open-to-close and the base rate, and their `SPY below|above <level>`
skip conditions against the day's low or high; `python -m scripts.score_news_verdicts` scores the news verdicts
(`overreaction_likely`, `further_*_likely`) as fades at +1, +3 and +5 sessions against the buy-a-7%-drop rule, by
event day. Both write `data/reports/free_streams_<date>.md`. The hypotheses, windows and exclusions were fixed
beforehand in `docs/runs/run-2/preregistration-free-streams.md`; the expected result is no edge.

**Also re-run it whenever your account size changes materially**, not just when you edit a cap.
Every `portfolio:` percentage is relative to net liq or deployable cash (D1, Task 9), so the same
config can behave very differently at a different account size — `cash_reserve_absolute: 10000` in
particular is inert at $100k cash (the 20% percentage reserve already exceeds it) but becomes the
binding reserve well below that, shrinking deployable cash faster than the percentage alone would
suggest. Re-derive with `--net-liq`/`--cash` set to the new figures before trusting the caps; this
run's own baseline (46/46 `would_own` symbols tradeable at $300k NLV / $100k cash, 0 skipped for
missing data) is the number to compare against — though note that baseline predates the 2026-08-27
universe restructure (see STATUS.md's "Tradeable capacity" section): the count is unchanged but the
composition isn't, so re-run this against the current `universe.yaml` before trusting it verbatim.

The final line always states its own coverage — `Coverage: N/M requested symbols had usable
price/IV data (K skipped for missing data)` — so a data outage (no cached IV/price for a symbol)
can never look identical to "fewer symbols are tradeable." If `K` is large, fix the data gap (run
the backfills below) before trusting the tradeable count.

### `config/risk_limits.yaml` — the regime, leveraged-ETF, Claude-cut and covered-call-timing blocks (2026-10-22)

Four top-level blocks added by the market picture build (`docs/superpowers/specs/2026-10-20-market-picture-design.md`).
**Your private `config/risk_limits.yaml` does not have them yet**, and a private file without a block gets the
shipped defaults, which means **the regime is enabled the first time the trading service restarts** (for example
TQQQ is capped at 6 contracts per put even in a normal regime, by the leveraged-ETF ceiling). Copy the blocks from
`config/examples/risk_limits.yaml` (`diff config/risk_limits.yaml config/examples/risk_limits.yaml`), read them, and
change what you disagree with; the shipped numbers are starting values, all config-tunable. The blocks refuse an
unknown key at first use (a typo fails loudly rather than leaving a default in force). Nothing in any of them
limits a close, a profit-take, a loss exit or a roll.

| Setting (YAML path) | Default | What it means |
|---|---|---|
| `regime.enabled` | true | Master switch for the regime limits (budgets, per-trade ceiling, daily count, floor, ladder zone, bottoming guards). `/regime off` suspends them for one trading day instead. Not the leveraged-ETF ceiling, the same-day loss-exit block or the covered-call breakout rule: each has its own switch. |
| `regime.tech_linked` | QQQ, TQQQ, SMH, SOXL, NVDA, AMD, AVGO, AAPL, MSFT, GOOGL, AMZN, META, PLTR, MAGS, HACK, IGV, CRWD, NBIS, IONQ, RGTI, BABA, TSLL, MARA | Names governed by the stricter of the SPY and QQQ regimes; every other name follows SPY. An explicit list on purpose: the sector tags misclassify some names. Add a new tech-like name here. |
| `regime.csp.budget_multiplier` | normal 1.0, cautious 0.7, stressed 0.4, crisis 0.1 | Scales the CSP budgets: the total CSP allocation by the SPY regime's multiplier, a name's per-ticker and per-sector risk caps by its own regime's. The cash reserve and the collateral caps never scale. |
| `regime.csp.per_trade_fraction` | 1.0 / 0.6 / 0.3 / 0.1 | The per-trade ceiling as a fraction of `cash_secured_put.max_contracts`, rounded down. |
| `regime.csp.max_new_per_day` | null / 6 / 3 / 1 | New CSPs per ET day per governing index (QQQ for a tech-linked name, SPY for every other). `null` is no limit. |
| `regime.csp.floor_new_per_day` | 0 / 2 / 1 / 1 | **The guaranteed floor.** Lots per governing index per day that may exceed the *scaled* budget (never the unscaled caps, the per-trade ceiling or the daily limit), so a full book is not a complete stop. |
| `regime.thresholds.*` | VIX 22 / 28 / 36; percentile 90 with a VIX of at least 20; VIX/VIX3M 1.00 / 1.10; slow drawdown 10%, 1-month return -5%; `ease_contango_days` 3, `min_days_in_regime` 2, `ease_max_notches` 3 | What lifts the daily base: the VIX close for **both** indices, its 1-year percentile (only with a VIX of at least 20), the VIX/VIX3M term ratio (above 1 is backwardation); slow signals add at most one notch; an easing step (after `ease_contango_days` contango closes and `min_days_in_regime` days) may go up to `ease_max_notches` toward the day's reading, never past it (2026-11-12; 1 = the old one-notch rule). |
| `regime.thresholds.intraday` | SPY -2.0% / -3.5%, QQQ -2.5% / -4.0%, live VIX 30 / 40 | One-way escalation within a day (stressed / crisis); it expires at the close and a restart does not relax it. |
| `regime.ladder.*` | `regimes: [stressed, crisis]`, `min_gap_pct` 5 (7 in crisis), `min_gap_atr` 1.5, `band_atr` 0.5, `broken_atr` 1.0, `anchor_survival_days` 5, `name_drawdown_atr` 2.5 over 10 sessions, `recovery_closes` 2, `near_money_atr` 0.5, `loss_exit_same_day_block` true | The scale-in ladder: under it a further CSP lot on a name is accepted only once the price has fallen into a zone below its last lot (the larger of the percent and ATR gap, around the support). It applies to every held name in the listed regimes, and to a name in any regime when a trigger holds (it fell `name_drawdown_atr` ATRs from its recent high, a short put on it is at or near the money, or it had a loss exit within `anchor_survival_days`). `recovery_closes` closes *after* the last lot above the 20-day average and the last-broken support lift it. `loss_exit_same_day_block` stops new CSPs on a name for the rest of the ET day of its loss exit. A first lot (no anchor) is free. **Tune `recovery_closes` and `min_gap_*` after the 4-week review** (STATUS.md). |
| `regime.bottoming.*` | `vix_spike_pct` 25, `spike_sessions` 10, `off_peak_pct` 15, `rsi_oversold` 30, `rsi_lookback` 5, `signal_delta_max` 0.25, `signal_lot_every_sessions` 3 | The bottoming signal: a deterministic sign a bottom is forming eases a market regime **one notch** (a fresh breach of an escalation threshold cancels it for the day) and lets one lot into a name under the ladder, at a delta of at most `signal_delta_max` and at most one per name per N sessions (checked again at send time). That name-level signal lot is the only lot exempt from the variance-premium floor. `signal_delta_max` must stay above `cash_secured_put.delta_min` (checked at load: an empty band would let nothing through). |
| `leveraged_sizing.enabled` | true | The leveraged-ETF ceiling: a smaller per-trade size for 2x and 3x ETFs **in every regime**. Not a regime limit: `/regime off` and `regime.enabled: false` leave it on. Rolls are exempt. |
| `leveraged_sizing.csp_mode` | drawdown_only | `drawdown_only` (2026-11-14): no cash-secured put on a leveraged ETF outside the drawdown sleeve (Task 23 builds the sleeve; until then none opens). `normal` restores the old rule of at least one lot at the ceiling. |
| `leveraged_sizing.per_trade_fraction` | calm 3x 0.6, 2x 0.8; stressed 3x 0.3, 2x 0.5 | Multiplied into the regime's own ceiling, at least one lot. *Calm* while the name's regime is normal and no ladder trigger holds on it; *stressed* otherwise. |
| `leveraged_sizing.leverage` | TQQQ 3, UPRO 3, SOXL 3, DPST 3, LABU 3, TSLL 2 | Your map of leveraged ETFs to their daily factor. A name in `universe.yaml`'s `leveraged_etfs` missing here is treated as 3x (the strictest) with a warning. **TSLL's 2 is a guess: confirm it.** |
| `claude_cut.apply_in_paper` / `apply_live` | true / **false** | Claude's reduce-only size cut of an auto-opened opening put (it can lower the contract count, never raise it, and never touches a covered call, roll, close, strike or price). Applied in paper; **record-only in live until you have read `python -m scripts.sizing_report` and switched `apply_live` on** (also a live-cutover gate step, `STATUS.md`). Only a Claude CLI review can cut: a local Ollama review never does. |
| `claude_cut.breaker_min` / `breaker_pct` | 4 / 50 | The daily circuit breaker: once at least 4 names (distinct underlyings, not strikes) had an auto put cut to zero today and they are more than 50% of the day's reviewed names, further cuts that day are recorded but not applied, and a Telegram alert says so. |
| `premium_trial.enabled` / `start_date` / `contracts` / `max_new_per_day` / `max_open_collateral_pct` / `max_spread_pct` | **false** / null / 1 / 1 / 15 / 6.0 | **Paper only.** A put that fails only the premium tests (credit under fair value, or implied volatility under recent swings) may open as a lot of `contracts`, at most `max_new_per_day` new lots a day and open trial puts at most `max_open_collateral_pct` of net liquidation. Every other gate and Claude's cut still apply. `start_date` (an ET date) is the first session it may open one. The put's own bid-ask spread must be known and at most `max_spread_pct` percent of mid (a thin premium on a wide market is the pattern that did not fill). Ignored under `LIVE_TRADING=true`. After the close a "why no puts" message goes to the puts thread, trial or not. |
| `premium_trial.rank_spread_penalty` | 1.0 | Week review R6. Among trial lots only, the gate takes them in the order of score less this many points per point of bid-ask spread over 2% of mid, so a near-tie goes to the cleaner market (65.8 at 5% loses to 65.7 at 1%). Ordinary puts always go before any trial lot; 0 is plain score order. Absent reads 1.0. |
| `income.vrp_lane.mode` / `start_date` | **record** / 2026-12-23 | **Paper only; the robust-RV lane (week review W-16, §18).** `record` evaluates every put and writes what the lane would have opened (`sizing_actions`, kind `vrp_lane_record`), opens nothing. `on` is set by hand and works only while the P7 gate is open and the kill record is clear; `off` switches it off. `start_date` is the first ET session it may evaluate. A block that does not load switches only the lane off. Ignored under `LIVE_TRADING=true`. |
| `income.vrp_lane.names` / `names_low_delta` / `delta_max` / `delta_min_low` / `delta_max_low` | AAPL MSFT GOOGL AMZN META V BAC QQQ MAGS / NVDA AVGO CRWD VST PLTR / 0.25 / 0.15 / 0.20 | The names the lane may open on, each held to its delta cap. The second list has its own delta band, `delta_min_low` to `delta_max_low` (0.165-0.20 on an IBKR delta, 0.175-0.20 otherwise: the floor is narrowed by the same edge margin as the ordinary put band), because the ordinary band starts at 0.215, above the 0.20 cap (review I-3, your ruling 2026-12-23). For those names only, a put inside that band has its delta test set aside by the lane (in `on`; in `record` it is only shadowed), and the send-time check uses the plain band 0.15-0.20. `delta_min_low` must be under `delta_max_low`. |
| `income.vrp_lane.rv_windows` / `min_credit_ratio` / `min_iv_rv_ratio` / `min_iv_rank` / `regime_max` / `max_spread_pct` | [20, 60, 120] / 0.85 / 0.80 / 20 / cautious / 6.0 | The floors: credit at least `min_credit_ratio` of Black-Scholes at RV* (the median of the three realized vols; under 121 bars of history means no lot), IV over RV* at least `min_iv_rv_ratio`, IV rank at least `min_iv_rank`, regime no worse than `regime_max`, a known put spread at most `max_spread_pct` of mid. |
| `income.vrp_lane.contracts` / `max_new_per_day` / `max_per_name_open` / `max_open_collateral_pct` / `max_lot_collateral_pct` | 1 / 3 / 1 / 20 / 8 | The caps, in fixed terms: lot size, new lots a day, lots open per name, open lane collateral and one lot, as % of net liquidation. |
| `income.vrp_lane.kill_loss_pct_nlv` / `kill_min_lots` | 0.4 / 20 | The kill: realised plus marked lane P&L at or under minus this % of net liquidation, or a negative mean realised P&L after this many closed lots, turns the lane record-only until `python -m scripts.vrp_lane reset --yes`. |
| `cc_timing.breakout.*` | `enabled` true, `lookback_sessions` 5, `jump_atr` 1.5, `volume_mult` 1.5, `high_sessions` 60, `fade_atr` 1.0, `floor_atr` 1.0, `delta_max` 0.25 | The covered-call breakout rule: after an upside breakout on a held name (a close up at least `jump_atr` ATRs on `volume_mult` times its average volume, above resistance or at a `high_sessions` high) its calls must be at or above `max(next resistance, price + floor_atr x ATR)` and at a delta of at most `delta_max` for `lookback_sessions` sessions or until a close fades `fade_atr` ATRs. It only pushes strikes out; when nothing on the chain clears the floor and the cap, no call is sold on that name that scan. Own switch, not a regime limit. `delta_max` must stay above `covered_call.delta_min` (checked at load). |

Read what the limits cost and earned with `python -m scripts.sizing_report` (§18). After editing, restart the
trading service (daemons do not hot-reload).

### `config/scoring_weights.yaml`

Controls how much weight each factor gets when ranking candidates (IV rank, technicals,
fundamentals, liquidity, assignment risk). You can leave these at the defaults to start.

Two extra knobs control what gets surfaced:
- `min_candidate_score` (default 55) — the minimum blended score for an option (CC/CSP) candidate
  to reach Claude / Telegram.
- `buy_to_own.min_score` (default 60) and `buy_to_own.max_candidates` (default 8) — the score floor
  and count cap for the "Buy-to-Own Candidates" list. Without the floor the screen surfaced *every*
  non-held, non-bearish watchlist name (e.g. 46/46 over a weekend); raise `min_score` to be pickier
  or `max_candidates` to see more names.
- `missing_iv_rank_score` (default 50, Task 9) — the `iv_score` a candidate gets when it has no
  IV rank yet (a new/thin symbol with little `iv_history`), instead of scoring 0 under IV's 30%
  weight and silently missing `min_candidate_score`. Leave at 50 (neutral); set to 0 to go back to
  treating a data gap as the worst possible IV rank. Also read by `strategies/rolling.py` (fix
  round 1) for the roll card's `iv_score` line — display-only there, since rolls sort by
  `roc_pct` and never pass through `min_candidate_score`.

### `config/settings.yaml` — the `data:` block

Selects the active backend for the `src/data/` provider abstraction layer (Phase 2). Each key
names the backend for one of the three Protocols (`price_provider`, `fundamentals_provider`,
`news_provider`). Phase 2 ships only the `yfinance` backend; `fmp` is accepted (the stub exists
in `src/data/fmp_backend.py`) but raises `NotImplementedError` on use — the swap path is
documented but not wired. You can leave these at the `yfinance` defaults; swapping to FMP/Polygon
later is a config change here, not a code change.

---

### `config/settings.yaml` — the `roll:` block (2026-10-11)

How breached shorts are handled. Evidence and grades: `docs/research/2026-10-11-rolling-short-options.md`;
every value is yours to edit (nothing learned changes it).

| Key | Shipped | Meaning |
|---|---|---|
| `roll.trigger.breach_delta` | 0.50 | A short counts as breached when the stock is through the strike or \|delta\| reaches this… |
| `roll.trigger.evaluate_within_dte` / `min_extrinsic` | 10 / 0.10 | …and it is within this many days of expiry, or its time value ($/sh) is this thin. Tested shorts with weeks left often recover. |
| `roll.trigger.min_minutes_after_open` / `reevaluate_minutes` | 15 / 30 | No alert or roll check in the first 15 minutes; a breached short is re-checked every 30 minutes while it stays breached. |
| `roll.csp.when_assignable` | `roll_if_credit` | A breached put on a would-own name: roll for a net credit if one exists, else let it assign. `assign` skips the roll attempt. A put on a name **not** on `would_own` gets a Close recommendation. |
| `roll.cc.keep_shares` / `max_debit` | true / 0.25 | A breached covered call: roll up-and-out paying at most $0.25/sh to keep the shares; otherwise let it be called away (or hold, if the strike is below your cost basis). |
| `roll.new_leg.*` | 3 expiries, ≤35 DTE, 5 strikes out, 10 lines, $0.05 floor | What the targeted roll fetch prices and the minimum net credit per share. |
| `roll.limits.max_rolls_per_chain` / `max_extension_days` | 1 / 28 | A position may be rolled once; the chain may not run more than 28 days past its original expiry. |
| `roll.exec.reprice_steps` | 3 | An unfilled roll walks from the mid toward the natural price in this many steps, never past the floor. |
| `roll.csp.itm_min_basis_drop_pct` | 1.0 | An **in-the-money** put rolls only down and for a credit: the new strike minus the net credit must sit at least this % under the old strike (operator ruling 2026-11-12). A same-strike roll a few days out for cents is refused (`not_rolled_down` / Rules Engine `roll_not_rolled_down`); the no-roll answer (assign, or close for a name you would not own) follows. Omit for the old rule. |
| `roll.exec.max_attempts_per_day` | 3 | Roll orders for one short that may go unfilled (cancelled, or refused at send) in an ET day before the policy stops proposing a roll and gives its no-roll answer instead. |

Your private `config/settings.yaml` is not updated by `git pull`: copy the `roll:` block from
`config/examples/settings.yaml` (the services log a warning at startup while it is missing, and
without it no position is ever rolled).

`risk_limits.yaml → events.ex_dividend_assignment_guard` is the master switch for the ex-dividend
roll check (a short call whose time value no longer covers the next dividend). Leveraged ETFs follow
the same rules as every other name (2026-10-14). At a leveraged ETF's 2× loss line the system tries
a roll first and buys back only when no roll qualifies. On **full** autonomy a roll is approved and
sent without a tap (the card says *Auto-approved*); on any other rung it waits for Approve. The
21/7-day timers, delta drift, IV spike, assignment risk and the non-leveraged loss line are
information-only alerts.

### `config/settings.yaml` — the `claude:` block: token weight (2026-10-15)

Every `claude -p` call used to carry ~40K tokens of Claude Code's own context (skills, this repo's
`CLAUDE.md`, MCP tools, hooks) around a prompt of 0.5K-10K, which is what burned the 5-hour session
limit. These keys fix that; the shipped values are the measured ones (evidence: `STATUS.md`, "headless call weight").

| Key | Shipped | Meaning |
|---|---|---|
| `claude.slim_context` | true | Strip that context from every headless call. `false` restores the old command and cwd (use it only if a Claude CLI update breaks the flags). |
| `claude.workdir` | `~/.cache/ibkr-claude` | Where headless calls run. **Must be outside the repo** (validated): `claude` would otherwise reload `CLAUDE.md`. Created on demand. |
| `claude.review_model` / `roll_model` / `eod_model` | "" / "" / "" | A model per call kind; `""` follows `claude.model` (Sonnet). **Leave empty.** Haiku was audited on scan reviews and news and not adopted: it understated risk in 8 of 8 scan reviews and once quoted collateral 5× too low (STATUS.md). News has its own pin: `news.yaml → llm.model` (Sonnet). |
| `claude.review_info_alerts` | false | An LLM paragraph on the button-less roll / assignment-risk info alerts. Off: they carry the facts; the roll decision card still gets its review. |
| `claude.review_reuse_minutes` | 120 | The 15-minute scan reuses a prior review while the top candidates' signals are unchanged (coarse buckets); a reused review is never older than this. `0` always reviews. |

Your private `config/settings.yaml` needs no edit — each key has a code default equal to the
shipped value. Headless calls write no session transcript any more; see where the tokens go with

```bash
python -m scripts.claude_usage                       # by call kind, all logs
python -m scripts.claude_usage --since 2026-10-15 --by-day
```

### `config/settings.yaml` — the `web:` block

Home's monthly income target is set from the web console, under **More → Monthly income target**:
none, a fixed amount a month, a percent of the account's value when the month began, or a percent of
an amount you name (for example 2% of $100,000). Saving sends a `set_income_target` command, so the
trading service (`approval_service`) must be running to apply it; the card shows the receipt. The
pay card's meter fills toward it. With "none" the card says "No target set"; a percent of the
account with no recorded account value from before the month began (the first month after install)
says "Target n/a · needs the month's opening account value" until the next month. It is a display
setting only: nothing in the trading path reads it.

`web.monthly_income_target_pct` (shipped `null`; a percent of the account's month-start value,
`1.0` = 1% a month, above 0 and up to 20) is now only the fallback: with nothing saved on More it
still applies, and anything saved on More (including "none") wins over it.

## 6. Set up the daemons

Two processes must stay running during market hours:

| Daemon | Client IDs | What it does |
|---|---|---|
| Approval service | 14 (exec) + 15 (scan) | Telegram bot, order execution, interactive commands |
| Intraday monitor | 12 | Watches open positions for roll alerts |

> The approval service re-runs the scan every `scheduler.intraday_loop_minutes` (default 15) during
> market hours. To cut cost, that intraday loop uses three thresholds (2026-08-27) instead of
> unconditionally refreshing everything: an `actively_wheeling` name (`universe.yaml`) re-fetches
> its option chain once its spot has moved past `market_data.intraday_rescan_move_pct` (default
> 0.5%) since its last fetch; a held stock position re-fetches once it's **risen** past
> `market_data.held_position_move_pct` (default 2%, up only — this used to be unconditional every
> cycle regardless of direction, previously the single biggest fixed cost in the loop; up-only
> because a new CC candidate needs the room a rally creates, and existing-position risk is
> handled continuously by the separate intraday monitor daemon, not this gate — a drop is still
> caught by the staleness check below); a `would_own` name outside `actively_wheeling`
> ("dip-watch") is skipped every cycle and only pulled in once it **drops** past
> `market_data.dip_pull_in_pct` (default 3%) — a rally never triggers it. Names that just cleared
> the score floor always refresh.
>
> **These three thresholds are combined, not chosen between (2026-08-28).** A symbol that is in
> more than one bucket — a name you hold *and* actively wheel, say — is tested against every rule
> that applies to it, and any one firing is enough. Holding shares therefore never *reduces* how
> often a name is scanned; it only adds the rally trigger. (Before this, `held` won outright, so
> owning shares of an `actively_wheeling` name silently dropped it from the 0.5% either-way gate
> to 2%-up-only — shrinking the core rotation to just the names you *didn't* hold. The CSP screen
> runs for every `would_own` name whether you hold it or not, so a held wheel name genuinely has
> a CSP reason to refetch on a dip that the CC-oriented held rule cannot see.)
>
> An `actively_wheeling`/held name is also force-fetched once
> **its own** last fetch exceeds `market_data.force_full_scan_minutes` (default 120) — checked
> per symbol, not as one synchronized sweep of the whole core, so refreshes for quiet names
> spread out over time on their own instead of bursting together (never dip-watch — that timer
> doesn't apply to it at all) — as well as unconditionally on the first cycle after every service
> (re)start. Each fetched symbol records **its own** fetch timestamp (2026-08-28) rather than one
> shared run-level stamp, so the cohort from a long sweep goes stale spread across the span that
> sweep took instead of all in one later cycle.
>
> **The per-cycle fetch budget (2026-08-28).** `market_data.chain_fetch_budget_seconds` (default
> 600) caps how long one intraday cycle may spend on option-chain fetches. The materiality gate
> keeps a normal cycle tiny, but in a broad sell-off every `would_own` name crosses its bar at
> once — ~23 minutes of fetching inside a 15-minute cycle — and an overrun sets `scan_running`,
> which skips the *next* cycle's scan entirely (profit-take and loss-exit checks still run). When
> the budget runs out the remaining symbols are skipped for chains only (analytics still run) and
> retried first next cycle, so a cluster drains over consecutive on-time cycles. Do not raise this
> without also raising `scheduler.intraday_loop_minutes` — and note the coupling runs the opposite
> way to intuition: **shortening the cycle lowers hourly fetch throughput**, because the ~56s of
> fixed per-cycle work and the 150s overshoot margin are paid every cycle regardless of length
> (206s fixed = 23% of a 15-min cycle, 34% of a 10-min one, 69% of a 5-min one). Leave these at the defaults unless you want the loop more or less eager. Manual
> `/scan` always sweeps the full universe regardless (dip_watch names seed-only unless they
> gapped ≥3% overnight — see `How the scan works.md`). A full sweep (which can still happen all at
> once on a cold start) currently costs 15-25 minutes (IBKR option-chain qualification
> overhead), so it can itself overrun the interval — see `/status`. If a scan ever overruns the
> interval (or loses the scan lease), the loop counts the skipped cycle and sends a throttled
> warning; `/status` shows the per-session "🔁 N run · ⚠️ M skipped" tally so you can see intended
> (~26) vs actual scan count.
>
> `market_data.strike_band_max_pct` (default `0.40`) caps how wide the *auto* IV-scaled strike band
> can get, so an extreme-IV leveraged ETF doesn't generate a runaway option-chain fetch. An explicit
> `universe.yaml → strike_bands` per-symbol override is a deliberate choice and is **not** capped.
>
> `market_data.max_strikes_per_symbol` (default `80`, `0` disables) and `qualify_timeout_seconds`
> (default `20`) are the qualification-storm guards. Even within the band cap, a high-IV name with
> dense ($2.50) strike spacing can leave 120+ in-band strikes; the full `strikes × expirations × 2`
> cartesian used to become a several-hundred-contract qualification burst of mostly-nonexistent
> weekly strikes that flooded IBKR with `reqContractDetails` and tripped a session-wedging pacing
> lockout (this stalled the 2026-06-22 scan on SMH). `_build_chain_contracts` now builds that
> cartesian OTM-side-only per right (calls ≥ spot, puts ≤ spot) instead of both rights across the
> whole band, roughly halving it before the cap even applies. The cap keeps only the N strikes
> nearest spot, and qualification is chunked/paced/per-chunk-timeout-bounded so a stuck chunk
> yields the contracts that did answer instead of hanging the symbol. Leave these at the defaults unless a
> specific name still storms.

> **Normal operation on macOS: use `./ibkr`, not the commands below.** `./ibkr install` once, then
> `./ibkr start` / `./ibkr restart` / `./ibkr stop` / `./ibkr status` (§6c). The stack then runs as a
> background service with no terminal and no Ctrl-C — `./ibkr stop` is how you stop it.
> `python -m scripts.start` below is the foreground/debug way to run the same thing; don't run both.

### Option A — single launcher (foreground; `./ibkr` runs this for you in the background)

`scripts/start.py` is the one command that brings up every long-running Python service —
the approval service, the intraday monitor, the web API (§6a), and the research worker (§6a)
— together, auto-restarting any of them if it crashes:

```bash
python -m scripts.start
```

Logs are written to `logs/approval.log`, `logs/monitor.log`, `logs/api.log`,
`logs/research.log`, `logs/spreads.log`, `logs/news.log`, `logs/value.log` and (once the Mastermind is on, §23) `logs/mastermind.log` (what each process prints; the launcher starts each with a fresh file once the old one passes 10 MB, keeping five older copies as `<name>.log.1` to `.5`). Each process also writes its own rotating file of the same lines, `logs/system-<process>.log` (`system-approval.log`, `system-monitor.log`, `system-api.log`, `system-research.log`, `system-spreads.log`, `system-news.log`, `system-value.log`, `system-eod.log`, `system-mastermind.log`, `system-community.log`, and `system-launcher.log` for the launcher itself; 5 MB, five copies each; `./ibkr logs system-approval` tails one). The old shared `logs/system.log` is no longer written to (audit 2026-12-15, R-14); delete it when you no longer need it. Stop with Ctrl-C (only when run in a
terminal; under `./ibkr`, use `./ibkr stop`). Flags: `--no-monitor`, `--no-approval`, `--no-api`,
`--no-research`, `--no-spreads`, `--no-news`, `--no-value`, each skipping one service (`--no-eod` skips the
built-in EOD scheduler — see §7). The news service (§17) holds no IBKR connection and starts by
default; set `enabled: false` in `config/news.yaml` (it then idles) or pass `--no-news`. The value
service (§19) holds no IBKR connection either and scores once a night; `--no-value` skips it.
The Mastermind (§23) is not a daemon: while `mastermind.enabled` is true the launcher spawns its one-shot runs on a schedule; `--no-mastermind` skips them.

> The web API and research worker need the `web` extra (`pip install -e ".[web,dev]"`, §6a)
> and `WEB_API_TOKEN`/`SEC_CONTACT_EMAIL` in `.env`. If you haven't set those up yet, pass
> `--no-api --no-research` — otherwise those two subprocesses just crash-loop (visible in
> `logs/api.log`/`logs/research.log`) while the IBKR daemons run fine. Not started here: the
> Next.js frontend (§6a "The web frontend") — that's a separate `npm run dev`, since it's a
> Node process, not a Python script.

> **Clean stop, guaranteed:** Ctrl-C/SIGTERM sends every daemon SIGTERM, waits up to 10s, then
> SIGKILLs anything still alive — a hung shutdown can no longer leave an orphaned survivor behind
> (2026-08-27: one did, kept polling Telegram for 30+ minutes, and fought the next restart over
> both the bot token and its clientIds). On startup, before launching anything, the launcher also
> scans for and kills any *other* process still running one of this project's own daemon modules
> — whatever the cause (a crash, a laptop sleep, a second `scripts.start` started by accident),
> a restart always starts from a clean slate.
> The sweep never touches its own parent/ancestors or any `caffeinate` process, so the
> launchd supervisor's `caffeinate -i -s` wrapper (§6c) survives it and keeps the Mac awake
> (fixed 2026-09-30 — before that, every launchd start killed its own caffeinate wrapper).

> **Ollama check at startup:** when `claude.backend` uses Ollama, the launcher probes the local
> model on start and logs a loud `WARNING` if it's unreachable or not pulled. This is a warning,
> **not** a blocker — the daemons start either way and simply skip LLM enrichment (shipping the
> deterministic Rules-Engine list) until Ollama recovers. Nothing auto-starts Ollama; keep the
> Ollama.app running (set it to "Open at Login") or run `ollama serve` yourself.

> **EOD report is automatic:** the launcher schedules the end-of-day report itself — at
> `scheduler.eod_report` (default 16:15 ET) on NYSE trading days it spawns a one-shot
> `scripts.run_eod`. No cron job is needed (see §7). Keep `scripts.start` running across the
> close for it to fire; if it isn't, run `python -m scripts.run_eod` by hand.

### Option B — run each daemon separately

```bash
# Terminal 1
python -m scripts.run_approval_service

# Terminal 2
python -m scripts.run_monitor
```

Keep both terminals open during market hours. **A terminal that closes kills the daemon** —
no Telegram responses, no order fills.

### Keeping daemons alive across crashes (production setup)

**Quick restart wrapper (any platform):**
```bash
while true; do python -m scripts.run_approval_service; sleep 5; done
```

**macOS launchd:** don't hand-write a plist for one daemon — `./ibkr install` (see §6c "Run it
as a background service (launchd)" below) wraps the **whole** Option A stack (`scripts.start`,
so approval + monitor + API + research worker + the EOD scheduler together) plus the
out-of-process watchdog under launchd's `KeepAlive`, which is what this section is otherwise
hand-rolling piecemeal. Use that instead.

**Linux systemd** — create `/etc/systemd/system/ibkr-approval.service`:
```ini
[Unit]
Description=IBKR Approval Service
After=network.target

[Service]
WorkingDirectory=/path/to/IBKR Investments
ExecStart=/path/to/IBKR Investments/.venv/bin/python -m scripts.run_approval_service
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```
Enable with `systemctl enable --now ibkr-approval`.

### Using the Telegram bot

Once the approval service is running, you can interact with the system from your phone at any time:

| Command | What you get |
|---|---|
| `/scan` | Triggers a full pipeline scan — full universe sweep with fresh Claude review. Two live messages update as it runs: a **checklist** (Account → Market data → Scoring → Claude review → Sending results) and a **dashboard** with a progress bar + ETA, the current activity, and a 🔴 error log of any symbols that were skipped. Final trade candidates arrive per-candidate on the autonomy ladder: a candidate the current rung clears (WHITELIST/FULL) auto-queues, everything else arrives as a ✅ Approve / ❌ Reject message (buttons withheld at OBSERVE — proposal only); a "Buy-to-Own Candidates" card lists the strongest few stocks to acquire for future covered calls. |
| `/scan AAPL` | Single-ticker on-demand scan. Fetches the option chain for one symbol (must be IBKR-listed), runs analytics, applies the risk gate, and replies with a compact summary: price/IV rank, a 💡 premium-environment read (what IV rank + VRP mean for selling), technicals, best CC (if you hold shares), best CSP, and buy-to-own assessment. The best CC/CSP gets a 🤖 Claude/Ollama verdict (recommendation + confidence + why/risks). When a strategy has no qualifying option, the card shows the **closest contract that failed** (strike/premium/score, marked ✗) and a `_Rejected: …_` line naming which gate(s) filtered it out (e.g. "IV rank too low", "annualized yield below floor"). The sources footer reflects what actually produced the numbers (IBKR parity spot vs yfinance, yfinance Greeks fallback). If the ticker doesn't exist on IBKR, replies "ticker not found". |
| `/autonomy` | Shows the current autonomy rung (🔭 OBSERVE / 👤 MANUAL / 📋 WHITELIST / 🚀 FULL) and progress toward the next one (fills recorded, measured fill rate, whether a risk-reducing close has fired). |
| `/autonomy <level>` | Change rungs, e.g. `/autonomy whitelist`. Promotion (moving up) is refused and the unmet criteria listed until the evidence gate is met (>=20 fills, >=60% fill rate, one risk-reducing close fired) — autonomy is arrived at, not switched on. Demotion always succeeds immediately, no confirmation needed. |
| `/halt` | 🛑 **Kill switch.** Immediately stops all order queuing/transmission, **including orders already claimed for sending** (the pass re-reads the halt before each one and puts the rest back in the queue), and refuses a stock **buy** (`/buy`, a repair buy, an LES buy). Profit-take *closes*, loss exits and stock *sells* still run — closing risk is always allowed. The halt is saved, so it persists across restarts until you `/resume`. You can add a reason, e.g. `/halt market looks ugly`. The reply says `HALTED` only when the halt was **stored and read back**; if the database write failed it says `NOT stored`, and execution is not halted: send `/halt` again. `/resume` reports the same way. Also auto-engages on a daily loss or drawdown breach, which is now checked every intraday cycle, not only when an order is queued. |
| `/resume` | Releases the kill switch; QUEUED orders resume on the next poll cycle. After a circuit-breaker halt it also acknowledges the loss: the breaker re-trips only after a further full threshold of loss, or the next ET day. |
| `/status` | Compact overview: account totals, all active short options sorted by days-to-expiry, and pending approval / open order counts. Shows a 🛑 HALTED banner when the kill switch is engaged. Good morning check. |
| `/positions` | Live snapshot of all open positions (stocks and options), with market value and unrealized P&L per position. |
| `/account` | Account balances: net liquidation, total cash, buying power, maintenance margin, excess liquidity. |
| `/pending` | Lists all pending approvals by score and time-to-expiry. Useful if you want to review what's waiting before deciding. |
| `/fills` | Shows the last 7 days of executed fills: symbol, strike, quantity, fill price, and credit received. |
| `/calendar` | Per-day P&L calendar for the last 30 days — net premium cashflow per calendar day, with fill count and a running total. |
| `/campaigns` | Wheel campaigns for all symbols: the CSP→assignment→CC→close chain per ticker, with cumulative net premium collected and adjusted cost basis after assignment. |
| `/campaigns open` | Same as `/campaigns` but filtered to open (in-progress) campaigns only. |
| `/news NVDA` | Queues an on-demand **news brief** for any ticker (universe or not) and replies `📰 Building NVDA brief → News thread` (or `📰 Queued NVDA brief. ⚠️ …` saying why when the news service is disabled or has no recent heartbeat; the request then waits for it). The news process (§17) fetches fresh headlines, builds the fact sheet, a chart and a 🧠 read, and posts the brief in the News thread, usually within a minute or two. A repeat request within `news.briefs.dedupe_minutes` (10) reuses the first. Nothing here can reach an order. |
| `/news` | Replies with a link to the latest news digest (or "No digest posted yet"). |
| `/regime` | **Market regime** (2026-10-22). Shows the SPY and QQQ regimes (normal / cautious / stressed / crisis, the daily base and what raised it today), what each means for new puts (the CSP budget, the per-trade size and the new puts allowed today), the live inputs (VIX, VIX/VIX3M, the index's move) and whether the limits are active. The state is refreshed first, so the reply is current; with no market data yet it says so. A regime-change notice (orders thread) also says when opening orders already working at the broker are unchanged. |
| `/regime off` / `/regime on` | Suspend every regime limit for the rest of this trading day (the next trading day's base is back under the limits), or resume them now. Closes, profit-takes, loss exits and rolls are never limited by the regime. **Not switched off by it:** the leveraged-ETF size limit, the same-day loss-exit block on a name, and the covered-call breakout rule (each has its own switch in `risk_limits.yaml`). |
| `/hold ID REASON` | **P5 (b) escalation (Run 2 foundations Task 19).** While the account is at least `envelope.escalation_pct` (15%) under its slow-window high (flows-adjusted; paper only) no new put opens unless S10 is at or under L(t) (`escalation_csp_stop`), and the EOD posts every unanswered repair proposal again as a must-answer card. `/hold 7 waiting for earnings` answers proposal 7 "hold" and logs the reason; without a reason nothing is recorded. A hold sells and buys nothing. |
| `/buy SYMBOL QTY` · `/sell SYMBOL QTY` · `/buyreason ID REASON` | **The discretionary path (Run 2 foundations Tasks 21-22).** `/buy NVDA 10` opens an intent (it expires in 10 minutes) and posts a card: S10, S20, U_ew and T20 before and after beside L(t), and how many of the 5 discretionary points (`envelope.discretionary_budget_points`: the S10 your manual buys may use) are left. The envelope stays hard (`shock_budget`, `s20_budget` and the rest refuse whatever you type). Within the budget one tap on Send places a `LimitOrder` at the mid of a fresh quote (`orderRef manual:<id>`), gated again at send time; over it the card has no Send button and says `reply /buyreason <id> <reason>` (at least 10 characters; logged on the intent and in the order). `/sell` takes at most the wheel's own shares less 100 per open short call (never a value or LES share, never into a covered call), needs one tap and no reason. Both are tap-only; the web form (Task 23) uses the same intents. The ledger tags the fills `system` (they come from an order this system placed; the `manual:` ref is what marks the shares as manual-origin for the budget) and the shares stay in the wheel's count. |
| `/value` | **Value book (Part 6, SETUP §19).** The top five READY or WATCH names per list (effective verdict, margin of safety, fair value, age) and each proposal waiting for your tap as its own message with **Approve / Reject** buttons. |
| `/value NAME` | One name's stored ticker file with its age; a stale file is flagged and refreshed by the value process, and an unknown name is queued ("not scored yet"). |
| `/value NAME analyse` | Queues Claude's read of the name (needs `claude.enabled: true` in `config/value.yaml`). |
| Repair cards (Approve / Reject) | **Book repair (risk-envelope Task 30, SETUP §20).** After the EOD report, one card per repair proposal in the account thread, each with S10 and U_ew before and after it beside today's limits L(t). **Nothing on a repair card is ever sent without your tap, at any autonomy level.** Approve on a covered-call overlay queues that call like any approved card (re-checked on a fresh quote before it is sent); Approve on "stop adding" removes the name from `would_own` (undo it on the web Universe page). |
| Close now (Claude) button | **X1 (Mastermind B1, SETUP §22).** On a roll decision card, a tap-only proposal to close the short when Claude's roll review disagrees with the roll policy. Ignoring it is a valid answer. A tap runs the existing close handler; a short no longer open sends nothing. Not a command. |
| `/expire` | Expires all pending approvals without executing any of them. Use when you decide not to trade for the day. |
| `/health` | Connection status for both IBKR links, database reachability, time since last scan, and counts of pending approvals and open orders. |
| `/help` | Lists all available commands. |

Trade approval messages include Claude's full reasoning: why the trade is attractive, key risks, tradeoffs, assignment considerations, rolling considerations, and confidence level — all embedded in the message before the ✅ Approve / ❌ Reject buttons.

---

## 6a. The web API (optional — research tier)

The web API is a separate process from the trading daemons. It holds **no IBKR connection** and
**no clientId** — by construction it cannot reach the broker. It reads the trading database
**read-only** (enforced by SQLite's `mode=ro` URI, not by convention) and a separate research
database (`data/research.db`) for the research tier.

Install the web extra (FastAPI + uvicorn):

```bash
pip install -e ".[web,dev]"
```

Generate a bearer token and put it in `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
# .env
WEB_API_TOKEN=<that string>
SEC_CONTACT_EMAIL=you@example.com   # SEC EDGAR requires a contact in its User-Agent
```

Both processes are started automatically by `python -m scripts.start` (§6) — that's the
normal way to run them. Run one standalone only when you want it up in isolation (e.g.
iterating on the API without the IBKR daemons):

```bash
python -m scripts.run_api
```

| Command | What it does |
|---|---|
| `python -m scripts.run_api` | Starts the web API on `config/research.yaml → api.host:port` (default `127.0.0.1:8787`). Requires `WEB_API_TOKEN` in `.env`. No IBKR connection. Included by default in `scripts.start` — opt out with `--no-api`. |
| `python -m scripts.run_research_worker` | Runs the research ingestion worker (APScheduler). Populates `data/research.db` from SEC EDGAR — the symbol directory first, then weekly refreshes; a nightly warm-tier refresh (daily bars + news for watchlisted/recently-viewed symbols, at `research.tiers.warm_refresh_hour_et`, default 04:00 ET); delayed intraday quotes every 15 min during RTH. Holds no IBKR connection, no clientId. Requires `SEC_CONTACT_EMAIL` in `.env`. Included by default in `scripts.start` — opt out with `--no-research`. |

Endpoints available now: `GET /health` (no auth), `GET /me`, and
`GET /research/search?q=<ticker>` (bearer token). See `docs/web/api.md` for the full
reference. The research worker populates the `symbols` table from SEC EDGAR so search has
something to search — on first start, give it a few moments (or run it once standalone) to
pull the symbol directory before search will return results.

### AI summary backend (M7, optional)

The ticker page's AI summary panel is pluggable. Set `research.summary.backend` in
`config/research.yaml` to one of:

| Backend | `.env` key needed | Notes |
|---|---|---|
| `claude_cli` (default) | none | Reuses `src/claude/runner.py`'s `claude -p` subprocess. Only runs if `claude.enabled: true`. |
| `anthropic` | `ANTHROPIC_API_KEY` | Calls Anthropic's Messages API via `httpx` (no SDK dependency). |
| `openai` | `OPENAI_API_KEY` | Calls OpenAI's Chat Completions API via `httpx`. |
| `claude_cli_then_ollama` | none | `claude -p`, then the local Ollama model when claude fails for any reason except a timeout (a usage limit). The panel's attribution line names the model that wrote it. A summary Ollama wrote stays cached for `cache_ttl_hours` (24 h); **Generate** regenerates it. |
| `ollama` | none | Reuses the local `ollama serve` daemon on `localhost:11434` (the same one `src/claude/ollama_runner.py` uses). |

A missing key, a timeout, or a malformed response fails soft to a page with no summary —
the panel shows a **Generate summary** button instead. `GET /research/{symbol}/summary`
makes no model call; only `POST` (the Generate button) does.

### The web frontend (`web/`)

The Next.js console is a separate npm project under `web/`. It talks only to the web API
above — no broker, no direct database access.

```bash
cd web
cp .env.local.example .env.local     # set API_TOKEN to match WEB_API_TOKEN
npm install
npm run dev                          # http://localhost:3000
```

| Command | What it does |
|---|---|
| `npm run dev` | Dev server on `127.0.0.1:3000` (this computer only) |
| `npm run build` | Production build |
| `npm run start` | The production server, on `127.0.0.1:3000` (this computer only), after `npm run build` |
| `npm run lint` | ESLint (next/core-web-vitals) |
| `npm run test` | Vitest (jsdom) |
| `npm run gen:api` | Regenerate `lib/api-types.ts` from the live `/openapi.json` (API must be up) |

**The console answers only on this computer (audit 2026-12-15, A12-F01).** Its proxy adds your API token to every request it
forwards, so `dev` and `start` bind to `127.0.0.1` (`-H 127.0.0.1` in `web/package.json`), and the proxy refuses a request
whose `Host` is not `localhost`, `127.0.0.1` or `[::1]`, a write whose `Origin` or `Sec-Fetch-Site` says another site sent it,
and a POST that is not JSON. To open the console from your phone, serve it through Tailscale (`tailscale serve --bg 3000`
proxies to the loopback address) and put that machine name in `CONSOLE_ALLOWED_HOSTS` in `web/.env.local` (names only,
comma-separated). Do not start `next` with `-H 0.0.0.0`: nothing in the console asks who is calling.

Press `⌘K` (Mac) or `Ctrl+K` (Win/Linux) on any page to open the command palette and
search the symbol directory.

### Using the options console

`/trades` (once the API and `web/` are both running; the old `/options` URL redirects there) lets
you act on what the trading system proposed, from a browser instead of Telegram. Every action is an **intent**: the console submits
it to `POST /commands`, the running `approval_service` process drains and applies it on its own
schedule (typically within a few seconds), and the console polls the intent to a terminal state
and renders a `CommandReceipt` — nothing on the page ever claims an action succeeded before the
drain actually applied it. Live-mode order-reaching actions (approve, promote, roll_request) carry
the same second `[CONFIRM LIVE]` step execution has always required.

| Action | Where | What it does |
|---|---|---|
| Approve / Reject | `/trades` → Proposals, per pending approval → Review (or Home's proposal cards → Review, on desktop) | The exact `_process_button` mutation Telegram's ✅/❌ buttons perform — the web is a second front door onto the same order path, never a second path. |
| What the system did, and who approved it | `/trades` → History: one New York day at a time (what is in flight, what traded, what was proposed and did not trade). Reach any day with the arrows, or from Home's realised calendar ("Open this day in History") | Read-only. Each trade says who approved it ("Approved by the system", "by you, on the web", "by you, in Telegram"); an approval decided before this was recorded says only "Approved". Credit spreads have their own view under the Credit spreads switcher, with the menu Claude saw. |
| Promote | `/trades` → Assessed, per gate-passed-but-not-yet-approved contract | Re-prices and re-gates the contract fresh (a stored score never gets promoted on trust) and, only if it still clears the Rules Engine, raises a PENDING approval for you to approve above. |
| Propose a roll | The short option's own page (Home → Positions → the row) → the Roll card | Runs the roll policy for that position (the same decision the monitor makes on a breach). A `roll` decision raises a PENDING approval — it does **not** execute the roll; you still approve it separately. Any other decision (assign, let called away, close, hold) comes back as `no_qualifying_roll` with the decision and its reason. |
| Halt / Resume / Autonomy / Rolls | Bot controls only (the bot card at the foot of the rail; on a phone, under More) | The same kill switch and autonomy ladder as `/halt`, `/resume`, `/autonomy` in Telegram — one flag, one rung, read by every consumer. Halt is one click, no confirmation; Resume requires typing the word RESUME. **Rolls** (web only) chooses whether a breach roll the policy picked is auto-executed (default; needs the Full rung or a whitelisted name) or left pending for an Approve tap — switching to Auto-execute asks you to confirm. |
| Add/remove `would_own` or `watchlist` | `/research/universe` (the old `/universe` URL redirects) | Edits the scan universe without touching `config/universe.yaml` by hand. Adding a symbol to `would_own` means the system may start selling cash-secured puts on it and you may be assigned its shares — the console shows that consequence in a confirmation before submitting. `watchlist` is reporting-only and applies immediately. `sectors` and every other list stay file-only; they are not editable from the browser at all. |
| What you hold: positions, campaigns and the expiry calendar | `/portfolio` → Positions, Campaigns, Calendar | Read-only. Positions groups the book by name, with each name's open P&L (n/a when any leg's figure is unknown, never the rest added up) and the "Weak health" and "Event" words from the market picture; Campaigns are the wheel threads with their money before commissions; Calendar says what expires when and what happens then. The Account card above them says how old the reading is. |
| Refresh the portfolio reading now | `/portfolio` → Refresh | One click, no dialog: the `refresh` command asks the trading service to capture the portfolio now. A `broker_unavailable` answer is a plain answer, not an error. |
| What the system earned in a month | `/activity` → Pay (the month stepper; `?month=YYYY-MM`) | Read-only. The month as a stub, then the totals since the system began, the equity curve and the legs, under one set of filters, with a CSV export of the same rows. |
| The broker-truth ledger, a statement import, a trade's notes | `/activity` → Ledger (`/ledger` redirects there); the statement import also from More | The ledger's overview, then **All trades**, a ticker's page and **Import a statement**. A trade's notes, tags and outcome override are saved through the `ledger_annotate` command; a CSV import through `ledger_import`. |
| What was sent, filled and executed | `/activity` → Fills and orders (Orders, Fills, At IBKR; a window of 7, 30, 90 days or a year) | Read-only, three lists that are never merged: the system's orders (each with the sizing that shaped it), the system's fills (the credit-spread book's filled orders too) and IBKR's own executions from the ledger. Where they disagree is the finding. A working order is cancelled in IBKR for now. |
| The sizing record and the score against outcome | `/activity` → System | Read-only evidence for you: what the regime limits, the scale-in ladder and Claude's size cut held back, and what that would have earned (the review before `claude_cut.apply_live` goes on), above the score-vs-outcome report. Nothing on it can change a limit, a size or a weight. |

See `docs/web/commands.md` for every command kind's payload, dedupe key, and failure reasons, and
`Web plan/P2-design.md` for the full design.

---

## 6b. Out-of-process watchdog (optional but recommended)

`python -m scripts.watchdog` is a **one-shot health check**, deliberately meant to run outside
`scripts.start`'s supervised process tree — see `src/ops/watchdog.py`. The point: every other
alert path in this system (the monitor's triggers, the approval service's own heartbeat) lives
*inside* one of the processes `scripts.start` supervises, so if the whole stack (or the Mac it
runs on) stops, nothing is left running to say so. This script is designed to be scheduled
separately, by launchd or cron, so it keeps working when everything else has stopped.

It checks: the `scripts.start` supervisor process is alive, the configured IBKR port accepts a
connection, the command-drain and (during market hours) intraday-monitor heartbeats are fresh,
the intraday scan loop has completed recently during RTH, execution is not held halted by a circuit-breaker trip during RTH (an operator `/halt` is not alerted), the EOD report finished today after its
scheduled time, no universe/held symbol's IV history has gone stale, and (while `news.enabled`)
the news service's heartbeat in `data/news.db` is younger than `watchdog.news_max_age_minutes`
(default 30; a missing `news.db` fails the check), that (while `news.enabled`) no High-impact macro release is
`watchdog.econ_actuals_overdue_hours` (default 3) past its time with no actual while the actuals source has been silent as long
(alerted once a day), and (while `config/value.yaml` exists) the value process's
last finished nightly run is not older than the last session's close plus `watchdog.value_grace_hours`
(default 26; a missing `data/value.db` fails the check). Since 2026-12-16 it also checks that the **web API's port** accepts a
connection, that (in RTH, while `spreads.enabled` and not live) the **spreads service** has beaten its heartbeat within
`watchdog.heartbeat_max_age_minutes`, that (while `mastermind.enabled`) the **Mastermind brief** for the next session has an `ok` run
(alerted once a day), that (since 2026-12-30) the newest due **08:45 pre-open check** has one too (alerted once a day) and the value
service has **read its command queue** within `watchdog.value_drain_max_age_minutes` (180; a tap on a value card waits in that
queue), and that the launcher has not **restarted one service `watchdog.restart_alert_count` (5) times in an hour**
(a crash loop; read from `data/launcher_restarts.json`). The `eod` check now fails for a **past session** whose report never
completed, across midnight ET and weekends, until a later EOD completes (or you run `python -m scripts.run_eod`). And when a
watchdog run starts more than `watchdog.gap_alert_minutes` (30) after the previous one (the Mac slept), it posts "watchdog was
not running from X to Y" once. Since 2026-12-25 it also warns, once a day, while the **Mac is on battery** (a
sleeping Mac runs nothing). A failing check sends a
plain-text Telegram alert (re-sent every `watchdog.realert_minutes` while it stays failing, with a
"recovered" notice once it clears); it has no IBKR connection and no clientId, and writes only
`data/watchdog_state.json`.

Run it by hand once to confirm Telegram delivery works:

```bash
python -m scripts.watchdog
```

Then schedule it — every `watchdog.interval_seconds` (default 300 = 5 min) is a reasonable
cadence. On macOS, `./ibkr install` (§6c, right below) does this for you, alongside the
supervisor itself; there is exactly one supported way to schedule it on macOS — see §6c rather
than hand-writing a plist or a crontab line. On Linux/Windows (no launchd), a crontab line or
Task Scheduler entry running `python -m scripts.watchdog` every `watchdog.interval_seconds`
is still the way to go — see §7's Windows Task Scheduler recipe for the equivalent pattern.

**Known limitation:** none of this can detect the Mac itself being powered off or asleep — a
powered-off machine runs no launchd/cron job at all, so nothing alerts. If that matters to you,
sign up for a free dead-man-switch ping (e.g. [healthchecks.io](https://healthchecks.io)) and set
`watchdog.deadman_url` in `config/settings.yaml` to the ping URL — the watchdog GETs it on every
run where every check passes (the battery warning aside), and that external service is what notices the pings stopping and
emails/texts you.

---

## 6c. Run it as a background service (launchd)

`./ibkr` (repo root) is the single control script for everything in §6/§6a/§6b except
`npm run dev` (the Next.js frontend — a separate Node process). `install`/`uninstall`/`start`/
`stop`/`status` are a thin wrapper over `python -m scripts.launchd <cmd>` (run that directly if
you'd rather script against it than `./ibkr`); `logs`/`watchdog`/`autonomy` are handled by
`./ibkr` itself. Up to three launchd `LaunchAgent`s are involved (see `scripts/launchd.py`):

| Label | Runs | Restart policy |
|---|---|---|
| `com.ibkr.supervisor` | `caffeinate -i -s <venv-python> -m scripts.start` — the whole Option A stack (approval service, monitor, API, research worker, EOD scheduler) | `KeepAlive` — launchd restarts it if it ever exits, `ThrottleInterval` 30s |
| `com.ibkr.watchdog` | `<venv-python> -m scripts.watchdog` | `StartInterval` = `watchdog.interval_seconds` (default 300s) — a one-shot health check, entirely outside the supervisor's process tree (§6b) |
| `com.ibkr.gateway` (opt-in, `./ibkr install --with-gateway`) | `scripts/ibc/start_gateway.sh` (§4 "Automating Gateway login with IBC") | `RunAtLoad` only — IBC owns Gateway's own restart cycle, so launchd doesn't fight it |

**Seeing it running / stopping it:** `./ibkr status` (pid + health checks), `./ibkr logs approval`
(live tail), Telegram `/status`, or Activity Monitor → search `python` / `caffeinate`. Stop with
`./ibkr stop`. There is no terminal window and nothing to Ctrl-C.

**`caffeinate -i -s`** wraps the supervisor so the Mac won't idle- or system-sleep out from
under the trading stack while it's running on AC power (the same class of incident as the
2026-09-11 research-worker sleep freeze — see the troubleshooting table below). It does **not**
prevent a *closed-lid* sleep on battery — keep the Mac plugged in, or on a wired connection with
"Prevent automatic sleeping when the display is off" enabled, for unattended operation.

**Toggling `caffeinate`:** it is tied to the stack's lifetime, not a separate switch. While the
stack is up (`./ibkr start`) the Mac is kept awake; after `./ibkr stop` no caffeinate process
remains (check: `pmset -g assertions | grep -A2 caffeinate` — any entries left are other
programs'). To let the Mac sleep, stop the stack; a sleeping Mac freezes scans, the monitor and
the EOD report.

```bash
./ibkr install                 # writes + loads com.ibkr.supervisor and com.ibkr.watchdog
./ibkr install --with-gateway  # also installs com.ibkr.gateway
./ibkr status                  # state + pid per agent, then the watchdog's own health checks
./ibkr stop                    # unloads the supervisor (+ gateway if installed) — NOT the watchdog
./ibkr start                   # reloads/restarts the supervisor (+ gateway)
./ibkr restart                 # check the config, stop, then start (supervisor + gateway only); refuses, stopping nothing, if the config does not load
./ibkr uninstall                # unloads and deletes every installed agent's plist, watchdog included
./ibkr logs approval             # tail logs/approval.log (also: monitor|api|research|eod|spreads|watchdog|supervisor|community)
./ibkr watchdog                  # run one watchdog health check right now (not through launchd)
./ibkr autonomy [level]         # show/set the autonomy rung (scripts/autonomy.py)
./ibkr paste                     # save the tickers on a page you copied, for the weekly scan (§24)
```

**Running paper on `full` (Task 12):** `config/settings.yaml → automation.paper_skip_promotion_gate`
(default `false` in code, shipped `true` in this repo's checked-in config) lets a **paper-mode**
process skip the autonomy ladder's fill-count evidence gate (>=20 fills, >=60% fill rate, >=1
risk-reducing close) so `./ibkr autonomy full` can succeed immediately, before that evidence
exists. At `full`, a candidate that passes the deterministic risk gate auto-queues and executes
with no approval tap — **remember `/halt` in Telegram**: it stops all new order
queuing/transmission immediately (closing risk still runs), and is the fastest way to intervene
if a scan cycle at `full` does something you don't like. `./ibkr logs approval` tails what the
approval/execution daemon is doing in real time.

**Before you ever set `LIVE_TRADING=true`, demote by hand: `./ibkr autonomy manual`.** A
promotion *request* on a live process always runs the real evidence check regardless of this
flag — but the stored rung itself lives in the same DB for paper and live, so a `full` reached
here on paper does not reset itself just because the mode flag changed. There is a backstop
(`approval_service` re-validates and demotes the stored rung to `manual` on every live startup
if the evidence doesn't hold — see `STATUS.md`'s Task 12 fix-round-1 entry), but it's exactly
that: a backstop, not the plan. It counts **live** fills/orders only (`is_live` must match the
running mode — paper fills never count as live evidence; fixed 2026-09-30, before which a paper
`full` run's own fills let `full` carry into live), and it only runs when `approval_service`
starts. See the "Live-cutover safety checklist" in §12 below.

**The watchdog stays loaded across `stop`/`start`/`restart`** (fixed 2026-09-30). Only
`install` loads `com.ibkr.watchdog` and only `uninstall` unloads it — a stopped stack is exactly
what the watchdog exists to alert on, so expect its `supervisor`/heartbeat alerts while you've
stopped the stack on purpose (`./ibkr uninstall` removes the watchdog too, if you want it silent). Before this
fix `./ibkr stop` unloaded the watchdog too, so a stopped stack never alerted.

`install` refuses to run over a terminal-launched `scripts.start` that's still alive —
two supervisors would fight over clientIds (`config/settings.yaml → ibkr.client_ids`). The
check (`python -m scripts.launchd preflight`) runs **every time**, whether or not the supervisor
label is already loaded: it lists every `scripts.start` process (`pgrep -f scripts.start`),
excludes the launchd-managed supervisor's own process tree (its pid from `launchctl print` plus
every descendant, walked via `ps -eo pid,ppid`), and refuses if anything is left over. Stop the
terminal session (Ctrl-C) first.

Every plist is built with Python's `plistlib` (`scripts.launchd.render_plists`) — no
hand-editing, no string templating of a repo path that contains a space (`~/Desktop/IBKR
Investments`). The interpreter used is the repo's own `.venv/bin/python` (left as the unresolved
symlink chain deliberately — resolving it changes `sys.prefix` away from the venv and drops
every third-party dependency off `sys.path`; launchd execs through the symlink itself at the OS
level, same as any `exec()`).

**`watchdog.deadman_url`** (`config/settings.yaml`) is worth setting once `./ibkr install` is
your normal way to run this: it's the only thing that notices the Mac itself being off or
asleep, since no watchdog cycle runs at all in that case — sign up for a free ping URL (e.g.
[healthchecks.io](https://healthchecks.io)) and the watchdog GETs it on every all-clear run.

**Known environment caveat (2026-09-29):** on at least one verification machine, the framework
build of Python that `python.org`'s macOS installer ships (the one `.venv/bin/python` resolves
through) hangs inside its own interpreter bootstrap (`getpath_readlines`, before any of this
project's code runs) specifically when spawned by the *real* system launchd — reproduced with a
bare `python -c "print(...)"` plist, no caffeinate, no reference to this repo at all, so it is
not something `./ibkr`/`scripts.launchd` can fix. The launchd control plane itself (install,
`KeepAlive` respawn, stop/start, the watchdog's alert/recovery cycle) is unaffected, since all of
that depends only on process *existence* (`pgrep -f scripts.start`), not on the process finishing
startup — but the daemons themselves never come up. If `./ibkr status` shows a stable pid that
never spawns approval/monitor/api/research children (check with `pgrep -fl scripts.run_`) and
`logs/launchd-supervisor.log` stays empty, this is almost certainly it. `./ibkr status`'s own
health checks say the same thing a different way: `supervisor` only proves the *process*
exists, so it reads OK even while wedged — but `command_drain`/`monitor`/`scan_loop` only turn
fresh once `approval_service` is actually running its loop, so those staying persistently
`[FAIL]` alongside a permanently-`[OK]` `supervisor` is exactly this wedge, not an unrelated
problem. The most likely fix:
grant Full Disk Access (System Settings → Privacy & Security → Full Disk Access) to
`/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app` — the same class of
fix §7's cron tip below already documents for `~/Desktop`/`~/Documents` project locations.
Running the exact same command from an interactive Terminal session is unaffected either way.

---

## 7. The daily EOD report — scheduled by the launcher (no cron needed)

The end-of-day report fires **automatically from `scripts.start`** — there is no cron job to set
up. At `scheduler.eod_report` (default 16:15 ET, in `config/settings.yaml`) on NYSE trading days,
the launcher spawns a one-shot `scripts.run_eod` subprocess and logs it to `logs/eod.log`. The
last-run date is persisted to `data/eod_scheduler_state.json`, so:

- A launcher restart *after* the report already ran today will **not** re-fire it (which would
  duplicate the journal row + Telegram summary).
- A launcher start *after* the EOD time on a trading day that has **not** yet run fires the report
  immediately (catch-up).
- Weekends and NYSE holidays are skipped automatically.
- A run that hangs (e.g. an IBKR account-summary fetch stuck looping through a connectivity
  flap) is killed after `scheduler.eod_timeout_minutes` (default 60, wall clock) rather than blocking every
  later EOD run forever — see the troubleshooting table below.
- **A killed or failed run is retried once** the same ET day (not before 20 minutes after it failed; a second failure
  is not retried: the launcher then waits for the next trading day).
- **A run the Mac slept through spends no retry** (2026-12-25, the report and the Mastermind brief): it runs again
  once the Mac has stayed awake for 5 minutes. A sleeping Mac still runs nothing, so keep it plugged in with the
  lid open over the report and the brief.
- **A session the report missed is caught up by the next run** (a kill, a sleeping Mac, a Gateway flap). The next run
  back-fills each missed *trading* session's daily IV bars (it asks IBKR for the last 10 days, so a gap longer than ten
  sessions is not fully filled) and records its decision episodes, then names the missed sessions in its Telegram
  message. **Every run re-records the decision episodes of the five sessions before today as well** (idempotent: a day already
  recorded writes nothing new), so a session whose own run died, or whose views arrived late, is picked up by a later run; an
  older session is recorded by hand with `python -m scripts.record_episodes --day YYYY-MM-DD` (§22's scripts table). Weekends and market holidays are never counted as missed. **What it does not rebuild:** that day's journal
  row, mandate state, gate canaries and P7 gate row (they need that day's book), so a missed session leaves those
  gaps for good. The watchdog's `eod` check says when a session's report never completed.

> **What the report does:** `run_eod` connects to IBKR, fetches positions and P&L, generates a
> Claude journal entry, and sends an end-of-day summary to Telegram's **account snapshot** thread.
> It is short-lived (exits when done). It also covers tasks the always-on daemon does not: P&L
> accounting, journal writing, daily IV/price append, verdict ledger reconciliation, and the
> nightly DB backup. (No morning job is needed — the daemon runs a full scan every 15 minutes
> during RTH.) It also prunes two audit-history tables: `risk_verdicts` (14 days) and the
> intraday `portfolio_snapshots` (default 30 days — `storage.portfolio_snapshot_retention_days`
> in `config/settings.yaml`; a year of intraday history needs a rollup, not a longer retention).

**Requirement:** keep `scripts.start` running across the close so the scheduler can fire. The
launchd / systemd recipes below keep it alive across reboots and crashes.

To change the time, edit `scheduler.eod_report` in `config/settings.yaml` and restart the launcher.
To disable the built-in scheduler, start with `python -m scripts.start --no-eod`.

> **Manual / alternative trigger:** you can always run the report by hand with
> `python -m scripts.run_eod`. If you prefer the OS scheduler instead of the launcher (e.g. you
> don't keep `scripts.start` up 24/7), run `scripts.start --no-eod` and add this crontab line —
> the `data/eod_scheduler_state.json` guard makes the two harmless to run together, but pick one:
>
> ```
> TZ=America/New_York
> # EOD report — 4:15 PM ET Monday-Friday
> 15 16 * * 1-5 cd "/path/to/IBKR Investments" && .venv/bin/python -m scripts.run_eod >> logs/eod.log 2>&1
> ```
>
> **Tip (macOS):** cron needs Full Disk Access when the project lives under `~/Desktop` or
> `~/Documents` — add `/usr/sbin/cron` under **System Settings → Privacy & Security → Full Disk
> Access**.

---

### macOS — auto-start daemons on login with launchd

The launcher (`scripts.start`) runs the daemons *and* the EOD scheduler, so it needs to restart
automatically if the machine reboots. The macOS-native way is a launchd plist — see **§6c "Run
it as a background service (launchd)"** above: `./ibkr install` writes and loads
`com.ibkr.supervisor` (`RunAtLoad` + `KeepAlive`, so it survives both a reboot and a crash — the
two layers of restart protection this section used to hand-write a plist for) alongside the
out-of-process watchdog, in one step.

---

### Windows — Task Scheduler

> **You usually don't need this.** If `scripts.start` stays running across the close (see
> "Auto-start daemons on Windows boot" below), it fires the EOD report itself — skip the EOD task.
> Use the steps below **only** if you run the launcher with `--no-eod` and prefer Task Scheduler to
> trigger `scripts.run_eod` instead.

Windows does not have cron. Use **Task Scheduler** (`taskschd.msc`) instead.

#### Option A — command line (fastest)

Open PowerShell **as Administrator** and run these four commands. Replace `C:\path\to\IBKR Investments` with your real path.

```powershell
# EOD report — 4:15 PM ET Mon-Fri
$action = New-ScheduledTaskAction `
  -Execute "C:\path\to\IBKR Investments\.venv\Scripts\python.exe" `
  -Argument "-m scripts.run_eod" `
  -WorkingDirectory "C:\path\to\IBKR Investments"
$trigger = New-ScheduledTaskTrigger -Weekly `
  -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
  -At "04:15PM"
Register-ScheduledTask -TaskName "IBKR EOD Report" `
  -Action $action -Trigger $trigger `
  -RunLevel Highest -Force
```

> **Timezone:** Task Scheduler always uses the system clock. Set Windows timezone to Eastern Time
> (**Settings → Time & Language → Date & Time → Time zone → Eastern Time (US & Canada)**) and the
> time above is correct. If you are in a different timezone, convert ET to local time manually.

Verify the task was created:
```powershell
Get-ScheduledTask -TaskName "IBKR EOD Report"
```

#### Option B — Task Scheduler GUI

1. Open **Task Scheduler** (search the Start menu for `taskschd.msc`).
2. In the right panel click **Create Basic Task…**
3. Name: `IBKR EOD Report` → Next
4. Trigger: **Weekly** → Next → set time `4:15 PM`, tick Mon/Tue/Wed/Thu/Fri → Next
5. Action: **Start a program** → Next
   - Program: `C:\path\to\IBKR Investments\.venv\Scripts\python.exe`
   - Arguments: `-m scripts.run_eod`
   - Start in: `C:\path\to\IBKR Investments`
6. Finish → tick **Open the Properties dialog** → **Run with highest privileges** → OK.

#### Auto-start daemons on Windows boot

To have `scripts.start` run automatically when the machine starts:

```powershell
$action = New-ScheduledTaskAction `
  -Execute "C:\path\to\IBKR Investments\.venv\Scripts\python.exe" `
  -Argument "-m scripts.start" `
  -WorkingDirectory "C:\path\to\IBKR Investments"
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName "IBKR Daemons" `
  -Action $action -Trigger $trigger `
  -RunLevel Highest -Force
```

This starts the approval service, intraday monitor, web API, and research worker at boot
(pass `--no-api`/`--no-research` in the `-Argument` string above to skip either). Task
Scheduler will not restart them if they crash mid-day — `scripts.start`'s built-in
supervisor handles that.

---

### Linux — systemd service (recommended for servers)

For a Linux server, run the launcher (`scripts.start`) under systemd — it supervises the daemons
*and* fires the EOD report on schedule, so no cron job is required.

**Daemon service** — create `/etc/systemd/system/ibkr-start.service`:

```ini
[Unit]
Description=IBKR Options Income Daemons
After=network.target

[Service]
Type=simple
User=YOUR_USERNAME
WorkingDirectory=/path/to/IBKR Investments
ExecStart=/path/to/IBKR Investments/.venv/bin/python -m scripts.start
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable ibkr-start
sudo systemctl start ibkr-start
sudo systemctl status ibkr-start   # confirm it is running
```

The EOD report is fired by the launcher itself — **no cron job is required.** (Only if you run
`scripts.start --no-eod` would you add the `15 16 * * 1-5 … scripts.run_eod` crontab line from §7.)

---

## 8. Backfill IV + price history (one-time)

IV Rank requires at least 30 days of historical implied-volatility data, and the technical
indicators/HV30 read from a daily OHLCV store. Seed both once on setup:

```bash
python -m scripts.backfill_iv
python -m scripts.backfill_prices
```

`backfill_iv` fetches one year of historical IV (via IBKR) for the trading universe unioned with
whatever is currently held (read from the latest `position_snapshots` row — the same holdings
union the EOD IV append uses). Pass `--symbols AMD,BAC` to backfill an explicit list instead
(e.g. right after adding a new ticker, or a symbol acquired outside the watchlist/would-own
lists); `--help` shows the full usage. `backfill_prices` fetches ~1y of daily OHLCV (via
yfinance) into `price_history`. Both take a few
minutes and are safe to re-run (existing rows are skipped). After the bootstrap, the **EOD run
appends one fresh IV observation and one settled daily price bar per symbol each day** (N4), so
both windows stay current without re-running the backfill — and `/scan` then reads history from
SQLite, fetching only the missing tail instead of full per-symbol histories. `/health` shows an
"IV history" line and warns if any symbol's latest observation is older than 5 days (i.e. an
appender or backfill has stopped) — re-run the backfills to recover.

**After a stock split:** the stored closes are on the old basis, which skews the name's beta, moving
averages and support levels. The daily append now notices (a tail fetch whose closes differ from the stored ones by
more than 2%) and replaces that symbol's whole history on its own. To repair one by hand, or to fix a split that
happened before this check existed, run `python -m scripts.backfill_prices --refetch CRWD` (one symbol, upper-cased
for you; it replaces that symbol's stored bars with a fresh year in one transaction, and leaves them as they were if
the fetch returns too little). It touches no other symbol. Restart the trading service afterwards so its
in-memory day cache drops the old series.

**Breadth data (risk envelope, 2026-11-14).** The EOD run also records a Nasdaq-100 breadth oscillator and the Leveraged Entry Signal for each governing index (QQQ, SOXX and, since 2026-12-23, XBI for LABU, which has the trend and pullback legs only) (recorded; the share buys below are paper only and behind the `leveraged_entry` switch). After the first restart on this code run `python -m scripts.breadth backfill` once: it loads the thetrading.tools advance/decline history (free, personal-use licence, from 2016-11) and computes the oscillator and today's signals. The system also wants its own nightly count from the Nasdaq-100 constituent list, `config/breadth_constituents.yaml` (committed reference data: 101 tickers as of 2026-11-17; refresh it each quarter, see the §20 checklist). `python -m scripts.breadth refresh-constituents` rewrites it from the Wikipedia Nasdaq-100 article, **but it refuses to write unless it finds 100-102 tickers, and that article had no components table when this was built (2026-11-14)**: if it refuses, write the file by hand from the index provider's list (`as_of`, `source`, `ndx: [...]`) and commit it. Without the file the oscillator runs on the history alone. Repeat the refresh each quarter (the index rebalances in March, June, September and December). `python -m scripts.breadth status` shows what is stored.

---

## 9. Run the test suite

All tests can run without a live TWS connection (IBKR is mocked):

```bash
python -m pytest
```

The tests read the committed example configs and never read or write your live `data/` folder: each
test gets its own temporary databases (`tests/conftest.py::_isolate_checkout_data`, guarded by
`tests/test_store_isolation.py`). Before this (up to 2026-12-03) a test run from the main checkout
emptied the live fundamentals and sentiment caches. A test run still loads your `.env` and writes
`logs/test.log`.

**Disk space.** A full run writes a few gigabytes of temporary databases, and pytest keeps the last
three runs' folders (`$TMPDIR/pytest-of-<you>/`). Check free space before running the suite on the
machine that trades; a full disk stops the daemons' database writes. Old `pytest-N` folders can be
deleted at any time.

Also run the quality checks before any code changes:

```bash
ruff check . && ruff format .    # lint + format
mypy src                          # type check
```

---

## 10. Start the Streamlit dashboard (optional, archived)

The Streamlit dashboard has been moved to `Archive/dashboard/`. To reinstate it, copy
`Archive/dashboard/` back to `dashboard/` at the project root, then:

```bash
pip install -e ".[dev,dashboard]"
streamlit run dashboard/app.py
```

Open `http://localhost:8501` in your browser. The dashboard reads from the SQLite database
(`data/income_system.db`) and does not connect to IBKR.

---

## 11. Market data subscriptions

The scan pipeline requires option **bid/ask prices** and **delta** to score and filter candidates.
Bid/ask comes from IBKR's market data feed; delta is sourced from IBKR model greeks when available,
and falls back to a Black-Scholes calculation via Yahoo Finance when not.

### Paper trading (no subscriptions — recommended default)

Use `market_data_type: 3` (delayed) in `config/settings.yaml` — this is the default. IBKR
serves 15-minute delayed bid/ask for all symbols without requiring a paid subscription. Delta is
computed via the Yahoo Finance Black-Scholes fallback, which works for all scanned symbols.

**Do not use `market_data_type: 1` (live) unless you have verified real-time subscriptions for
every symbol in your universe.** Without a subscription, type 1 returns error 10091 and sends
**no bid/ask** for that symbol — causing `strict_mid = None` on every quote and zero candidates,
even though the scan completes without errors.

Your IBKR paper account inherits subscriptions from a linked live account. If you have full US
Options streaming subscriptions on your live account, you may use `market_data_type: 1` for paper
as well, and IBKR model greeks will populate. To verify subscription inheritance on IB Gateway:
log into the **IBKR Client Portal** (interactivebrokers.com) → Settings → Account Settings →
Paper Trading section. IB Gateway has no in-app subscription panel — the Client Portal is the
only place to check.

### Going live — required subscription

Before going live, subscribe to the **US Equity and Options Add-On Streaming Bundle** via
IBKR Account Management (search for "US Equity and Options"). This provides:

- Real-time US stock + option streaming quotes via the API
- `modelGreeks` (delta, gamma, theta, vega, IV) needed for the live-greeks gate

The bundle costs ~$4.50/month and is **fully rebated** if you pay ≥$5 in commissions that month
(which any single trade will exceed). Activate via **IBKR Client Portal** → Settings →
Market Data Subscriptions (IB Gateway has no in-app subscription panel).

For live trading, set `market_data_type: 1` in `config/settings.yaml`. The live-greeks gate
(`require_ibkr_greeks_when_live: true` in `risk_limits.yaml`) blocks any live order where greeks
came from the Yahoo fallback rather than IBKR — this forces real subscriptions before live orders
can be placed.

## 12. Going live

**Do not rush this step.** The system must have run successfully in paper mode for several weeks
before switching to live, and you must have active market data subscriptions (see Step 11).

When you are ready:

1. Confirm you have the US Equity and Options Add-On Streaming Bundle active on your live account
   and that paper scans are producing real CC/CSP candidates with valid delta values.
2. Verify at least 10–20 successful paper trades have filled and confirmed back to Telegram.
3. **Run `./ibkr autonomy manual`.** If the paper account has been running at `whitelist`/`full`
   (Task 12's `paper_skip_promotion_gate`), demote it by hand before touching `.env` — the
   stored rung lives in the same DB for paper and live, so it does not reset itself just because
   `LIVE_TRADING` changes. (`approval_service` re-validates the stored rung and demotes it to
   `manual` automatically on every live startup if the fill evidence doesn't hold — see
   `STATUS.md`'s Task 12 fix-round-1 entry — but that is a backstop for a missed step, not a
   substitute for doing this deliberately.)
4. Open `.env` and change `LIVE_TRADING=false` to `LIVE_TRADING=true`.
5. In `config/settings.yaml`, confirm `ibkr.live_port` is `4001` (IB Gateway live default). If you are using TWS instead, set it to `7496`.
6. Restart all processes (approval service, monitor, cron).
7. The system will print a **prominent banner** on startup confirming it is in LIVE mode and
   which account it is connected to. Verify this before approving any trade.
8. Start with a single small position to validate the full end-to-end flow.

### Live-cutover safety checklist (SYSTEM_REVIEW Phase 2)

These are wired into the code but **review the defaults before you flip the flag**:

- [ ] **Premium-collapse floor (F2):** `risk_limits.yaml → live_execution.min_live_premium_ratio`
      (default 0.80) — a fill is rejected if the live mid drops below this fraction of the approved
      premium. Lower it only if you understand the IV-crush exposure.
- [ ] **Live greeks required (F6):** `risk_limits.yaml → live_execution.require_ibkr_greeks_when_live`
      (default `true`) — in LIVE mode the delta gate requires IBKR-sourced greeks, never the paper
      yfinance fallback. Keep this `true` for live trading.
- [ ] **Circuit breakers:** `settings.yaml → automation.max_auto_trades_per_day` (default 10),
      `automation.daily_loss_halt_pct` (default 3.0, mark-to-market vs. the prior position snapshot —
      not fill cashflow), and `automation.drawdown_halt_pct` (default 6.0, vs. the highest net
      liquidation of the last `drawdown_window_days` = 3 sessions). Either loss breaker auto-engages `/halt`.
- [ ] **Kill switch:** know that `/halt` stops everything instantly and `/resume` re-enables it; the
      halt persists across restarts.
- [ ] **Paper-only promotion bypass off, and the rung demoted by hand (Task 12):**
      `settings.yaml → automation.paper_skip_promotion_gate` must be `false`. It ships `true` in
      this repo's checked-in config so the paper account can run `full` without first
      accumulating fill evidence — `promotion_blockers` ignores it (with a warning) whenever
      `LIVE_TRADING=true`, but that only ever gates a fresh promotion *request*. The stored rung
      itself lives in the same DB for paper and live, so also do step 3 above (`./ibkr autonomy
      manual`) — don't rely on `approval_service`'s live-startup re-check (Task 12 fix round 1)
      to catch a rung you forgot to demote; it's the backstop, not the plan.
- [ ] **DB backups:** the EOD run writes a rotated snapshot of each of the five stores (`income_system`, `spreads`, `value`, `mastermind`, `news`) to `data/backups/<store>_<stamp>.db` at its start and again at its end, keeping the newest seven of each (about three and a half days) — confirm they are being created after your first EOD cycle. Each is a consistent copy made with SQLite's backup API and opens with `sqlite3`. They sit on the same disk as the data: **an off-disk copy is yours to arrange** (an external drive or cloud folder) and the system does not make one. Disk use is about `5 stores x 7 x each store's size`; check `du -sh data/backups` now and then, since the data volume has been tight before.

---

## 13. The verdict learning loop (optional)

Once scans have run and trades have closed, the system can measure how good Claude's reviews
actually were, and whether the scoring weights are earning their keep. Nothing here can place,
size, or gate a trade — it observes and measures only.

**How it accumulates on its own:**

- Every scan writes one **outcome-ledger** row per surfaced candidate (the signals Claude saw, its
  verdict, and what the deterministic baseline would have done).
- The EOD run **reconciles** closed trades — attaching `expired_worthless` / `closed_early` /
  `not_filled` outcomes and realized P&L. You can also run it on demand:

  ```bash
  python -m scripts.reconcile_outcomes
  # An option that was actually assigned (not expired worthless):
  python -m scripts.reconcile_outcomes --assigned <candidate_id>
  ```

**Score-vs-outcome** (read-only; does `blended_score` actually predict realized P&L? — use it to
decide, by hand, whether `config/scoring_weights.yaml` should change):

```bash
python -m scripts.evaluate_scores
python -m scripts.evaluate_scores --since 2026-05-01 --json
```

**Ollama review quality** (Task 10, production-shaped since fix round 1 — replays stored
`candidates` rows through the local reviewer, with the real analytics/history/market-conditions a
live scan would send, to validate a `claude.ollama_model` swap or a prompt change before
committing to it in `config/settings.yaml`. **Not a pure read (fix round 2):** it never writes
`candidates`, approvals, orders, `claude_memory`, or the verdict ledger, but because it reuses
`scan.py`'s own `_fetch_analytics` to build the production-shaped prompt, it may populate the
shared `price_history` and `fundamentals_cache` caches — the same idempotent rows a live scan
writes when it runs analytics for these symbols; stubbing that out was considered and rejected,
since it would make the eval diverge from the real prompt again):

```bash
python -m scripts.review_eval --model qwen3.5:4b --runs 2
python -m scripts.review_eval --model qwen3.5:9b --ids <candidate_id> --runs 1
python -m scripts.review_eval --model qwen3:8b --since 2026-06-01 --limit 10

# Cold-load measurement (unload the model first; --timeout gives a generous client-side wait so
# a slow cold load isn't cut off before you can see how long it really took):
ollama stop qwen3.5:4b
python -m scripts.review_eval --model qwen3.5:4b --runs 1 --limit 10 --timeout 400
```

Prints, per run, the real `/api/generate` metadata (`prompt_eval_count`, `eval_count`,
`total_duration`/`load_duration` — needed to size `ollama_num_ctx`/`ollama_timeout_seconds`
against the actual prompt), how many *distinct* requested candidates came back reviewed (a model
returning a duplicate `candidate_id` while silently missing a different one is reported honestly,
not counted as full coverage), each review's verdict/evidence/confidence, then the aggregate
verdict distribution and the empty-`evidence` rate. Bypasses `ollama_runner`'s circuit breaker and
`claude.enabled` (builds the prompt and POSTs to `/api/generate` directly), so it works even while
the production circuit is open. See "Model choice" in §14 below for the Task 10 evaluation results
this produced.

**Headless-subprocess hardening.** The `claude` block in `config/settings.yaml` constrains the
unattended CLI (it runs ~26+×/day): `max_turns` (default `1` — a single agentic turn),
`disallowed_tools` (the `--disallowedTools` denylist; defaults to all tools), `model` (pins the
enrichment model; the example ships `claude-sonnet-5-5`), and `effort` (the CLI's `--effort`; the
example ships `medium` — measured 2026-10-09 on a real 3-candidate review: 16 s, ~1.5K output
tokens, 3/3 reviews parsed, versus 60-130 s and ~5K output, mostly thinking, for `claude-sonnet-4-6`
at the CLI default). Set `max_turns: 0` / `disallowed_tools: ""` / `model: ""` / `effort: ""` to
omit the corresponding flag.

**Running under launchd:** the supervisor's `PATH` (`~/Library/LaunchAgents/com.ibkr.supervisor.plist`)
does not include `~/.local/bin`, where the Claude Code installer puts `claude`, so a bare
`cli_command: "claude"` fails in every daemon with `claude: CLI not found`. Set `cli_command` to the
absolute path (`which claude`), or add that directory to the plist's `PATH`. These bound the subprocess itself; the fence already
keeps Claude's output out of the execution path.

---

## Backtesting a strategy (optional)

Deterministic, offline-ish sizing tool — no IBKR connection, no DB writes. It pulls historical
daily closes from yfinance and simulates CC/CSP income (the system has no historical option chains,
so this is an approximation — see `STATUS.md`).

```bash
# v1 (fair-value, HV-priced — validates plumbing, not the edge):
python -m scripts.backtest --symbol AAPL --strategy cash_secured_put --delta 0.30 --dte 30

# v2 — price entries from stored IV (measures the variance-risk premium), with the 50% take
# and an IV-rank gate (needs scripts.backfill_iv / the EOD appender to have populated iv_history):
python -m scripts.backtest --symbol AAPL --strategy cash_secured_put \
    --use-stored-iv --profit-take 0.50 --min-iv-rank 30
```

v1 prices premiums with Black-Scholes from trailing realised vol — fair value by construction, so
the expected edge is ≈ 0. v2 (`--use-stored-iv`) prices entries from the symbol's stored daily IV,
so the report's **Mean VRP** (IV − HV) and net P&L reflect the actual variance-risk-premium edge;
`--profit-take` and `--min-iv-rank` test the management rules with/without IV-rank gating. The
covered-call P&L is the *option overlay* only (premium minus call-away intrinsic); the underlying's
own appreciation is the buy-&-hold line.

For a compact 4-line summary suitable for pasting into a decision prompt, or to backtest across
historical earnings cycles (C10/C11):

```bash
# Compact 4-line summary:
python -m scripts.backtest_candidate --symbol AAPL --strategy cash_secured_put \
    --delta 0.30 --dte 30 --compact

# Earnings-cycle mode — segmented by prior earnings dates + optional vol-crush entry:
python -m scripts.backtest_candidate --symbol AAPL --strategy cash_secured_put \
    --delta 0.30 --dte 30 --earnings --blackout-before 14 --vol-crush-dte 14
```

To see what a strike breach has historically cost under each response — let it assign (and sell
calls), roll the same strike out for a credit, or buy it back — on a symbol's own history
(Black-Scholes at HV30, indicative only; defaults read your `roll:` block):

```bash
python -m scripts.roll_backtest --symbol AAPL --start 2019-01-01 --end 2026-09-30
python -m scripts.roll_backtest --symbol GOOGL --right C --delta 0.25 --dte 14 --roll-dte 7
```

To have the same per-candidate backtest injected automatically into the Claude strategist prompt at
scan time (so the reasoning layer sees historical behaviour for each surfaced strike/DTE/delta), set
`claude.backtest_in_prompt: true` in `config/settings.yaml`. It is **off by default** because it adds
a yfinance fetch per candidate while the prompt is built; it is enrichment only and never affects the
deterministic gates.

---

## 14. Local-LLM (Ollama) backend for Claude review

`claude -p` (the headless CLI this system shells out to for every review) draws from your Claude
**subscription limits** on every plan, Pro included. The Agent SDK credit split announced for
June 15, 2026 was paused that day, and since October 7, 2026 Max and Team plans also get monthly
API credits that cover `claude -p`
([Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/17154008)).
The reviews therefore share a budget with your own interactive Claude use. If you'd rather keep
that budget for yourself, or don't have `claude -p` at all, you can run the strategist/roll/EOD
reviews against a local model via [Ollama](https://ollama.com) instead.

**This was the active configuration until 2026-10-09** (`backend: "ollama"`; the deployment now
runs `backend: "cli"`, see "Headless-subprocess hardening" in §13): every review
(`review_candidates`, `review_roll`, `write_journal_narrative`) runs
against a local `qwen3.5:4b` model (Task 10, 2026-09-29 — see "Model choice" below). The verdict
learning loop (§13 — ledger, reconciliation, score-vs-outcome analysis) is unaffected since it
doesn't call Claude at all.

**1. Install Ollama and pull a model:**

```bash
brew install ollama
ollama serve &                       # or: brew services start ollama
ollama pull qwen3.5:4b               # ~3.4GB; the active model — see "Model choice" below.
```

**2. Choose a backend in `config/settings.yaml → claude`:**

```yaml
claude:
  backend: "ollama"           # "cli" | "ollama" (active here) | "cli_then_ollama"
  ollama_host: "http://localhost:11434"
  ollama_model: "qwen3.5:4b"
  ollama_timeout_seconds: 180
  ollama_num_ctx: 24576       # context window (tokens) — must cover prompt + JSON output
  ollama_keep_alive: "2m"     # unload quickly between calls — see "Model choice" below
  ollama_temperature: 0.2     # low = disciplined JSON
```

- **`"cli"`** (**active here since 2026-10-09**) — `claude -p` only. On CLI failure the
  deterministic Rules-Engine list ships unreviewed.
- **`"ollama"`** — every review (`review_candidates`, `review_roll`,
  `write_journal_narrative`) runs against the local model only. No `claude -p` calls, nothing
  drawn from your subscription limits.
- **`"cli_then_ollama"`** — tries `claude -p` first; if it fails for any reason **except a
  timeout** (a hit 5-hour/weekly usage limit, a missing CLI, an error envelope, unparseable
  output), falls back to the local model automatically. A usage limit fails in 1-4 s, so the
  fallback costs the scan cycle nothing; a timeout never falls back (CLI 120 s x 2 attempts +
  Ollama up to 300 s would blow the 15-minute cycle). The same rule covers the news explanations
  (`news.llm.backend`), the ticker-page summary (`research.summary.backend:
  claude_cli_then_ollama`) and the spreads picker (`spreads.ai.ollama_fallback`). Restart
  `./ibkr` after changing any of them; `ollama serve` must be running with `ollama_model` pulled.
  Output from the fallback is labelled with the Ollama model (a smaller model than Claude). Switch to this (or `"cli"`) if `claude -p` access becomes available and you want
  Claude to be the primary reviewer again.

**Model choice (Task 10, re-decided 2026-09-29; re-verified fix round 1, 2026-09-30).** The review
path is now **schema-constrained** (`ollama_runner._generate` sends Ollama's `format` as a JSON
Schema — `REVIEW_SCHEMA` — not the bare `format: "json"` string) and the prompt carries a
deterministic **FACTS** block (`F1`-`F7`: moneyness, breakeven cushion, earnings-vs-expiry timing,
fair-value edge, IV rank/RV, and — full-universe path only, see the fix-round-1 note below — a
gate-pass line) plus a **DECISION RUBRIC** that defaults to `"sell"` on a gate-passing candidate
unless a specific fact argues otherwise — see the `src/claude/` table in `ARCHITECTURE.md`. This
fixed the pre-Task-10 failure mode: 6/6 single-candidate reviews came back `"wait"` and a
3-candidate prompt reviewed only 1/3 candidates.

Initial evaluation (Task 10) used `scripts/review_eval.py` against real stored candidates (7 rows,
all META/AMZN CSPs) at 2 runs each, but built the prompt with no `analytics`/`market_conditions`/
`history` — understating the real prompt a scan sends. Fix round 1 corrected this:
`review_eval.py` now reuses `scan.py`'s own `_fetch_analytics`/`_load_memory` and
`get_market_conditions` (the exact functions the real scan calls, none needing an IBKR
connection), and the re-measurement below uses a 10-candidate batch — `risk_limits.yaml`'s
`portfolio.max_new_positions_per_run` ceiling, the largest a real scan sends:

| Model | Download | Reviewed | Verdicts | Empty evidence | Cold-start (first call) |
|---|---|---|---|---|---|
| `qwen3:8b` (was active) | 5.2 GB | 7/7 (warm run) | all `sell` | 0/7 | **timed out** (>120s) |
| **`qwen3.5:4b` (active now)** | **3.4 GB** | **14/14 (both runs)** | all `sell` | **0/14** | **80.7s — no timeout** |
| `qwen3.5:9b` | 6.6 GB | 7/7 (warm run) | 5 sell / 1 wait / 1 skip | 0/7 | timed out (>120s) |
| `gemma4:e4b-it-qat` | 6.1 GB | 14/14 (both runs) | all `sell` | 0/14 | 76.8s — no timeout |

(Table above: original 7-candidate, non-production-shaped run, kept for the download-size/model
comparison across four models. `qwen3:8b`/`qwen3.5:9b`/`gemma4:e4b-it-qat` were not re-run
production-shaped — the ruling that motivated fix round 1 only requires re-testing an alternative
if the active model *fails* the production-shaped re-check, and it didn't.)

**Fix-round-1 re-check, `qwen3.5:4b` only, production-shaped, 10-candidate batch (2026-09-30):**

| Run | Candidates reviewed | Verdicts | Empty evidence | `prompt_eval_count` | `eval_count` | Wall time |
|---|---|---|---|---|---|---|
| Warm | 10/10 | all `sell` | 0/10 | 12,461 | 2,222 | 99.6s |
| Cold (`ollama stop` first) | 10/10 | all `sell` | 0/10 | 12,461 | 2,568 | 110.4s |
| Warm (after num_ctx/keep_alive change) | 10/10 | 8 sell/1 wait/1 skip | 0/10 | 12,461 | 2,443 | 103.3s |
| Cold (after num_ctx/keep_alive change) | **9/10 distinct** (1 duplicate `candidate_id`, 1 candidate never reviewed) | 9 `sell`/1 dup | 1/10 | 12,461 | 2,629 | 113.8s |

`prompt_eval_count` was identical (12,461) across all four calls — deterministic given the same
candidates/analytics/history/market-conditions. `eval_count` (the model's own output length)
varied 2,222-2,630. Every run cleared "not all wait" and "≥90% non-empty evidence"; three of four
runs cleared "every candidate reviewed" — the fourth returned a duplicate review for one
`candidate_id` and silently never covered a different one, a occasional small-model robustness gap
`review_eval.py` now reports explicitly (it counts *distinct* `candidate_id`s covered, not raw
review-object count, and prints any requested id left uncovered) rather than masking it as "10/10".
This did not change the model pick — `qwen3.5:4b` still clearly outperforms the pre-Task-10
baseline (1/3 reviewed) and no other model was shown to do better under the same harness — but is
recorded here for anyone tuning the prompt further.

`qwen3.5:4b` is the smallest model, met every acceptance criterion in **every** run including a
cold start (the 6-9 GB alternatives needed a warm model already resident to finish inside the
original `ollama_timeout_seconds: 120`), and a spot-checked full review (see `STATUS.md`) correctly
read an OTM put as OTM, a genuinely ITM put (real live spot had moved) as ITM, and a post-expiry
earnings date as no-risk — the two specific misreadings Task 10 set out to fix. It also frees
~1.8GB vs the prior `qwen3:8b`. Alternatives (from the original 7-candidate comparison):
- **`qwen3.5:9b`** — showed more verdict diversity (sell/wait/skip) on the same candidates,
  arguably more nuanced judgment, but at 2x the download and a cold load that blew the original
  120s timeout in this environment (14 GB RSS already in use, 7/8 GB swap in use before any model
  loads) — a worse fit for the RAM-constrained M3 Pro this runs on.
- **`gemma4:e4b-it-qat`** — comparable results to `qwen3.5:4b` (14/14 reviewed, 0 empty evidence,
  no cold-start timeout) but 1.8x the download for no measured quality gain over the smaller model.
- **`qwen3:14b`** — ruled out without testing: ~9.3GB weights + ~2.7GB KV cache at 16k context
  (~12GB) exceeds what's free on this Mac.

**`think: true` was tried and rejected:** it is hardcoded `false` in `ollama_runner._generate`
(hybrid-reasoning `<think>` traces otherwise fight the schema constraint and bloat latency). A
manual test with `think: true` on `qwen3.5:4b` against the same 7-candidate prompt **did not
complete within 180s** (`httpx.ReadTimeout`) — well past the original `ollama_timeout_seconds:
120` — so it stays off.

**Expectations:** a small local model is noticeably less reliable at nuanced multi-signal judgment
than Claude — expect occasional validation failures (which fail soft to `[]`/`None`, same as a CLI
failure) and, per the fix-round-1 finding above, an occasional duplicate/missed candidate_id on a
larger batch. Schema-constrained `format` grammar-forces valid JSON matching the schema shape, but
the *content* (which facts the model actually reasons from, and whether every requested id gets
exactly one review) still depends on the model following the prompt — `evidence` being non-empty
and every candidate_id appearing exactly once are both rough proxies, not guarantees.

**`ollama_num_ctx` (24576, raised from 16384 in fix round 1).** The requested window must cover
the *whole prompt plus the generated JSON*, or Ollama silently left-truncates the prompt (dropping
the universe context + candidates at the start) and/or cuts the output mid-JSON — both yield
unparseable output and dropped reviews. **Measured 2026-09-30** on the production-shaped
10-candidate prompt: `prompt_eval_count` a stable 12,461 tokens, `eval_count` up to 2,630 — a worst
observed total of ~15,100, which was **92% of the old 16384 ceiling** (inside the ~20%-of-capacity
danger zone). The earlier Task-10 measurement (8,413 tokens on a 7-candidate, non-production-shaped
prompt) understated real usage because it omitted the analytics/history/market-conditions blocks a
real scan sends — **do not use that smaller figure to justify a lower `ollama_num_ctx`.** 24576
leaves ~40% headroom over the worst observed total. Re-measure with `scripts/review_eval.py`
(prints `prompt_eval_count`/`eval_count` every run) before changing this again — never lower it
without checking your own longest prompt still fits. RAM estimate: `qwen3.5:4b` is roughly half of
`qwen3:8b`'s parameter count, so its per-token KV cache should be roughly half-sized too — at
24576 tokens the estimated KV cache is still smaller than `qwen3:8b`'s was at the old 16384, a
combination this system ran under for months without incident.

**`ollama_keep_alive` (2m, lowered from 10m in fix round 1 — the prior justification was wrong).**
The 15-minute intraday scan cycle (`scheduler.intraday_loop_minutes`) is already *longer* than any
keep_alive value below 15m, so the scan loop's own review call was **already cold-loading every
cycle** under the old 10m setting — lowering it to 2m changes nothing for the scan loop
specifically; it only stops holding the model resident for 10 minutes nothing in the scan loop
actually uses. Checked the other three callers for a real 2-10 minute gap that would lose a
warm-call benefit under 2m but keep it under 10m: `write_journal_narrative` fires once/day at EOD,
never close in time to anything else; single-ticker `/scan TICKER` is ad-hoc/manual with no fixed
cadence; `review_roll` fires per triggered position from `monitor.intraday.fire_alerts` — when
several positions cross a threshold together (e.g. a correlated market move), those calls land
seconds apart on the same `ThreadPoolExecutor`, well inside even a 2-minute window; a *lone* roll
alert following a >2-minute gap now cold-loads, but that path already tolerates extra latency (the
Telegram send simply waits on the review) and its prompt is a single object, smaller than the
10-candidate review prompt measured above. No deterministic 2-10 minute repeated-call cadence was
found, so `keep_alive` moved to `2m`.

**`ollama_timeout_seconds` (180, raised from 120 in fix round 1) folds in the cold-load
measurement above:** warm wall time measured 99.6-103.3s, cold (`ollama stop` first) 110.4-113.8s
— both on the production-shaped 10-candidate prompt. 180 leaves real margin over the slowest
cold figure (110.4s), and since `keep_alive: 2m` means most calls are now effectively cold loads
(see above), the timeout must comfortably clear a cold call, not just a warm one — this Mac's OS
file cache was still warm from repeated recent use during measurement, so a genuinely cold
model (first use in days, or after heavier memory pressure has evicted its pages) could plausibly
be slower than what was measured. Latency is typically 100-115s per call on Apple Silicon for the
4B model with a 10-candidate production-shaped prompt.

### News-grounded review (Task 11, 2026-09-30) — no API key needed

Every review the Ollama backend produces now also sees recent news. Two pieces, both **keyless**
(no signup, no API key — `data.news_search_provider: google_news`, `src/data/google_news_backend.py`,
keyless Google News RSS search):

1. **A static `=== NEWS ===` block** (`src/claude/news_context.py`) injected into the strategist
   prompt on both the full-universe and single-ticker (`/scan TICKER`) paths — recent headlines
   per candidate symbol plus 3 broad-market headlines, numbered `N1`...`Nk` so the prompt's
   DECISION RUBRIC can cite them in `evidence` alongside the deterministic `F#` facts.
2. **A bounded tool-calling research turn** (`src/claude/ollama_tools.py`) — before the final
   review, the model gets one `/api/chat` turn with a `search_news` tool available and an
   explicit budget; it may call it up to `claude.max_tool_rounds` times for anything the NEWS
   block left open (e.g. "AAPL guidance", "Fed meeting this week"), or not call it at all. Any
   failure here (a model without tool support, a timeout, a malformed response) is logged and
   falls straight back to the Task 10 single-shot `/api/generate` path — this is enrichment, it
   can only add to a review, never block one.

**One switch turns the whole thing off:**

```yaml
claude:
  tool_research_enabled: false   # default: true — set false to fully revert to Task 10 behaviour
```

With it `false`, no NEWS block is built, no `/api/chat` research call is made, and
`review_candidates` goes straight to the original single-shot `_generate` (`/api/generate`) path
— byte-identical to the pre-Task-11 prompt. The other Task 11 keys (`news_per_symbol`,
`news_days`, `news_max_items`, `max_tool_rounds`, `tool_research_timeout_seconds`,
`news_fetch_budget_seconds`) only matter while it's `true` — see the `src/claude/` and
`settings.yaml` rows in `ARCHITECTURE.md` for what each one tunes.

**Time bound (2026-09-30):** the whole review — NEWS fetch, research turn, final call and the
single-shot fallback — shares one deadline, `tool_research_timeout_seconds +
ollama_timeout_seconds` (240s), plus at most one `review_min_call_seconds` floor (60s) for a late
fallback: never more than 300s. The intraday chain-fetch budget
(`market_data.chain_fetch_budget_seconds`, 350s) is sized against that 300s — if you raise either
timeout, re-check the sum in `config/settings.yaml` (a test will fail if it no longer fits in the
15-minute cycle).

**Live-measured (2026-09-30, `qwen3.5:4b`, this deployment):** `python -m scripts.review_eval
--model qwen3.5:4b --runs 2` against 7 real stored candidates (META/AMZN CSPs, the only rows in
the default `--since` window) with the NEWS block wired in measured `prompt_eval_count=10,248`
(vs. 12,461 for the same-shaped prompt without news at 10 candidates in the Task 10 table above —
not directly comparable candidate-for-candidate, but confirms the NEWS block's token cost is
modest relative to the rest of the prompt) and wall time 76-89s, both runs 7/7 reviewed, 0/14
empty evidence — comfortably inside `ollama_timeout_seconds: 180`. None of the 7 candidates cited
an `N#` id: every fetched headline was routine business news (product launches, AI partnerships)
with no thesis-breaking development and no earnings inside any trade's window, so the DECISION
RUBRIC's "cite `N#` only when it argues against `sell`" instruction correctly produced zero
citations — a manual `build_news_block(["META", "AMZN"], ...)` call confirmed real, current
headlines were present (13 items, real sources/dates), so the absence of citations reflects the
model correctly judging them irrelevant, not an empty or broken NEWS block. Separately, a direct
live call to `ollama_tools.research_turn` (one META candidate, `tool_research_enabled=True`)
confirmed `qwen3.5:4b` **does** call the `search_news` tool live — it asked `"META earnings
October 2026 guidance"`, the tool executed against the real `GoogleNewsSearchProvider`, and the
new results were numbered continuing from the NEWS block's existing `N#` ids — end-to-end in
2.1s (warm). A full `review_candidates(..., tool_research_enabled=True)` call for one candidate
completed in 33.3s and returned a review citing NEWS ids (`N3`, `N5`).

---

## 15. Trade ledger (optional)

**Status: built on `feat/trade-ledger` (docs/superpowers/plans/2026-10-05-trade-ledger.md) —
the ingestion backend and read-only API, plus the dashboard pages `/ledger` (the overview; it redirects to Activity, Ledger),
`/ledger/trades`, `/ledger/ticker/[symbol]` and `/ledger/import`. Everything below works from the
CLI or the dashboard.** A broker-truth
ledger of every execution the IBKR account has ever recorded — not just what this system placed
— rolled up into trades → tickers → portfolio, with CSV/Flex/live ingestion and a one-way mirror
to a Google Sheet.

1. **Import your history.** Download an IBKR Activity Statement as CSV (Client Portal →
   Performance & Reports → Statements → Activity → the date range you want → CSV), then:
   ```bash
   python -m scripts.ledger_import ~/Downloads/<statement>.csv --dry-run  # parse + count, writes nothing
   python -m scripts.ledger_import ~/Downloads/<statement>.csv            # import for real
   ```
   Or use the dashboard's `/ledger/import` page (choose the CSV file; it shows the result, feed
   status, corporate actions awaiting review, and import history). The **first** import (CSV or Flex) locks the ledger to that statement's account — every later
   import for a different account fails `account_mismatch`. Override the lock explicitly with
   `ledger.account` in `config/settings.yaml` if you need to set it before importing (e.g. to
   reserve the real account while only paper history exists so far).
2. **Flex Web Service** (keeps the ledger current automatically — pulled once per day, inside
   the EOD report, step 7b, after the Telegram send, so a slow Flex poll never delays it):
   - Client Portal → Performance & Reports → Flex Queries → Activity Flex Query. Sections:
     **Trades** (level of detail **Execution**), **Cash Transactions**, **Corporate Actions**,
     **Conversion Rates**. Format XML; date format `yyyyMMdd`; time format `HHmmss`; separator
     `;`. Period: **Last 7 Calendar Days** (the nightly pull only needs to cover since
     yesterday).
   - Client Portal → Settings → Flex Web Service → enable it, generate a token. Put
     `IBKR_FLEX_TOKEN` and `IBKR_FLEX_QUERY_ID` (the query's numeric id, not its name) in
     `.env`.
   - Optional one-time FX backfill: create a second query with a 365-day period (Conversion
     Rates only is enough) and run `python -m scripts.ledger_flex_pull --query-id <that id>`
     once — this seeds `fx_rates` for the USD summary further back than the daily 7-day pull
     ever will on its own.
   - Verify before relying on it: `python -m scripts.ledger_flex_pull --dry-run` fetches and
     parses without writing, and prints executions/cash/FX counts plus a `codes` breakdown —
     confirm expiries and assignments show up with codes like `C;Ep` (expired) and `A;C`
     (assigned-and-closed).
   - If `IBKR_FLEX_TOKEN`/`IBKR_FLEX_QUERY_ID` aren't set, both the EOD step and
     `scripts.ledger_flex_pull` are no-ops (the script prints a message and exits 0) — the
     ledger runs fine on CSV + live fills alone, just without the automatic daily catch-up.
3. **Google Sheet mirror** (optional — a one-way, read-only copy of the ledger in a spreadsheet
   you already have open day to day; `gspread`/`google-auth` are base dependencies — already
   installed by `pip install -e ".[dev]"` in step 2, no separate extra needed):
   - Create a Google Cloud project, enable the **Google Sheets API**, create a **service
     account**, and download its JSON key.
   - Share your spreadsheet with the service account's email (as **Editor**).
   - Set `GOOGLE_SHEETS_CREDENTIALS_PATH` (path to the JSON key) and `LEDGER_SHEET_ID` (the id
     in the sheet's URL, between `/d/` and `/edit`) in `.env`.
   - **Which tabs it writes** is set by `ledger.sheets_tabs` in `config/settings.yaml`, a map of
     role → tab **gid** (the number after `gid=` in the tab's URL — *not* the spreadsheet id):
     `options` (one row per option trade), `credit_spreads` (optional: the spreads book's legs, which
     then leave `options`; unmapped, they stay in `options`), `buy_and_hold` (one row per ticker with open stock
     lots: shares, avg cost, cost basis, source bought/assigned, dividends — native currency, so
     SGD/GBP lines stay SGD/GBP), `tickers` (per-ticker roll-up) and `summary` (portfolio
     summary + an `Updated (UTC)` row). Each listed tab is **fully rewritten** whenever the
     ledger changes (throttled to at most once per `ledger.sheets_min_interval_seconds`, default
     60s), so don't hand-edit or add columns inside them. A role you leave out and every other tab are never read or written. With `sheets_tabs: {}` the
     mirror falls back to creating three tabs it owns: `Ledger (auto)`, `Tickers (auto)`,
     `Summary (auto)`. The mirror carries no unrealized P&L (no live marks in the sheet).
4. **Optional: see manual TWS trades intraday, not just at the nightly Flex pull.** In TWS,
   Global Configuration → API → Settings → set **Master API client ID = 14** — this is the
   approval service's exec connection, and with the master id set, IBKR delivers
   `commissionReportEvent`s for trades placed from *any* client on the account, including a
   manual fill you place by hand in TWS itself, so the ledger picks it up the same day instead
   of waiting for the next Flex pull.
   **Caveat:** the exec process's orphan-fill reconciliation matches by contract as a
   fallback, so with the master id set a manual TWS sell-to-open of the exact same contract as
   a recoverable SUBMITTED, REJECTED or CANCELLED system order could be booked as that order's
   fill. Leave the setting off if you routinely place manual trades in contracts the system
   also trades.
5. **Checking it worked:** the CLI commands above print what they did. From a running API
   (`python -m scripts.run_api`), `curl -H "Authorization: Bearer $WEB_API_TOKEN"
   http://localhost:8787/ledger/summary` (or `/ledger/trades`, `/ledger/tickers`) confirms the
   book is populated; `GET /ledger/imports` reports the Flex/Sheets feed status (`configured`,
   `last_run`, `last_status`/`last_error`) and the last 50 import runs — the same data the
   dashboard's `/ledger/import` page renders (including the "Google Sheet mirror: failing: …"
   line).

Also update:
- Troubleshooting rows: `account_mismatch` on a ledger import, a Flex `1012` error, and the
  Sheets mirror not updating — see the Troubleshooting table below.

---

## 16. Daily credit spreads (optional)

A second, isolated system that trades same-day SPY credit spreads beside the wheel, in the same
paper account and through the same IB Gateway. It ships **disabled** and, once enabled, in
**shadow** mode: it records the trades it would have made (simulated fills with slippage and
commission) and places no orders.

### What it costs

| Item | Needed for | Cost |
|---|---|---|
| IBKR **OPRA Top of Book** (US options L1) | Live SPY/SPX option quotes | USD 1.50/mo, waived above USD 20/mo commissions. You likely already have it for the wheel |
| IBKR **Cboe index data** (SPX index value) | The SPX spot the GEX map is built around (SPY's own price comes from the stock quote the wheel already uses) | A few USD/mo. Check Client Portal → Settings → Market Data Subscriptions for the current package name and price. Without it the service logs "no index price" and builds no map |
| **ThetaData Options Standard** | The backtest only (tick-level NBBO since 2016, SPX index since 2022) | USD 80/mo. Subscribe for one month, run the backtest (it caches to `data/spreads_bt/`), then cancel |

### Enable it

1. Add `TELEGRAM_THREAD_SPREADS=<topic id>` to `.env`, or leave it empty for the main chat.
2. Copy the template: `cp config/examples/spreads.yaml config/spreads.yaml` (your copy is git-ignored). Make sure your private `config/settings.yaml` has `spreads: 30` under `ibkr.client_ids`.
   - **Sizing (risk in shares of net liquidation, 2026-11-14):** the service reads the account's NetLiquidation (USD) from its own account stream at every entry check, and every cap is a share of it. A spread's full max loss is at most `risk.max_loss_pct_of_nlv` (0.5%; about 7 SPY 5-wides on a $650k account, rounded down) and all open spreads together at most `max_total_risk_pct_of_nlv` (0.5%). Today's realised plus open loss at 1% of NLV (`max_daily_loss_pct_of_nlv`) stops entries for the day; the month to date at −2% (`max_monthly_loss_pct_of_nlv`) sets the **month stop**, which blocks entries across months until you clear it with `python -m scripts.spreads_reset_month` (in a later month: a same-month reset trips again). The excess-liquidity floor is 40% of NLV (`min_excess_liquidity_pct_of_nlv`). An unreadable NLV blocks entries (`nlv_unknown`). `starting_capital_usd` now only feeds the P&L report; the old `*_pct_of_capital` and `min_excess_liquidity_usd` keys are read and ignored, so an older private copy still loads, but delete them to avoid confusion.
   - **Costs (the cost standard, 2026-11-14):** every simulated fill and every cost Claude reads pays, per leg, `execution.shadow_slippage_per_leg` (the measured median entry crossing, $0.01) plus `slippage_margin_per_leg` ($0.01), and `commission_per_contract` ($0.65, IBKR's schedule) plus the class's `exchange_fees` entry (SPY $0.00). `python -m scripts.spreads_costs` measures the crossing and the paper commissions against it. SPXW and XSP fees ship `null`: fill them from IBKR's published fee page before trading either (config load refuses an enabled book whose traded class has no fee).
   - Fill in `risk.ex_dividend_dates` with SPY's upcoming ex-dividend dates (quarterly); no new call spreads go on those days or the day before.
3. In `config/spreads.yaml`, set `enabled: true` and keep `mode: shadow`. Restart: `./ibkr restart` (the supervisor starts `scripts.run_spreads` with the other daemons; `--no-spreads` skips it).
4. Each trading day you get, in the spreads thread: one **day card** posted at 09:31 ET and edited in place all day (spot, regime, expected move, put wall / flip / call wall, Claude's plan as bullets when `ai.enabled`, today's trades, a **GEX map line** (built HH:MM ET, how many builds, or "failing since HH:MM" during an outage), a **Trades line** (checks assessed, last check time, what the entry loop is waiting for) and a status line with the latest entry check; the card is re-stamped "updated HH:MM ET" at least every 5 minutes while the session is live), a separate message for every entry and exit and for non-map alerts, and a 16:10 ET summary. Entries are rare by design: the system sells only after the market has moved at least half a day's expected move and stopped extending it for 10 minutes, and only on the side against that move. An entry message names its gamma regime; **NEGATIVE GAMMA** trades are taken on purpose and tagged so you can judge them later.
5. Weekly: `python -m scripts.spreads_report --mode shadow`. Compare **win rate against break-even win rate**. A 90% win rate with a 95% break-even is a losing strategy. The report repeats the numbers for negative vs positive gamma, puts vs calls, gap days and each exit reason; `--csv data/spreads_trades.csv` exports every trade with its tags.
6. **Scheduled events.** FOMC decision days come from the committed `config/macro_calendar.yaml` (FOMC, CPI, PPI, NFP and PCE dates a year ahead, each row naming the agency page it came from): `risk.calendar_block` (default `[FOMC]`) lists the kinds that stop new entries all day (`macro_event_day`). The 08:30 ET prints land before the entry window, so they are not blocked unless you add them (`calendar_block: [FOMC, CPI]`). The day's calendar events appear in Claude's prompt either way. For anything else, maintain `risk.events` yourself: `- {day: 2026-08-28, label: Fed chair speech}` blocks a whole day; `- {day: 2026-08-28, until: "10:30", label: Fed chair speech}` blocks entries only until 10:30 ET. Refresh `config/macro_calendar.yaml` when the agencies publish further dates (a test fails once it reaches less than 300 days ahead).
7. **Stop new entries instantly:** `touch data/spreads.halt`. Exits keep running. Delete the file to resume. The account's own stops reach this book too: while the wheel is halted (`/halt`, or a circuit-breaker trip) or the slow drawdown breaker has tripped, the spreads service opens nothing new (`account_halted` / `slow_breaker`, and the day card says why) and keeps managing what is open. If it cannot read that state from the trading DB it blocks new entries and alerts once a day.

### Backtest before paper

1. Install and start the Theta Terminal (v3, port 25503).
2. Run the one-time symbol check: `curl "http://127.0.0.1:25503/v3/option/list/expirations?symbol=SPXW&format=csv" | head`. If that's empty, set `backtest.option_symbol: "SPX"`.
3. Run `python -m scripts.spreads_backtest --start 2026-06-01 --end 2026-06-30 --csv data/spreads_bt/june.csv`.
4. Compare one setting at a time (the cache makes reruns free):
   - profit take: `--profit-take 50` vs `--profit-take 80`
   - entry rule: `--trigger move` (sell after a stalled move) vs `--trigger always` (the original every-check rule)
   - negative gamma: `--negative-gamma allow` vs `--negative-gamma skip`

   Each run prints the settings it used, the totals, average hold and MAE, and the breakdown by regime, side, trigger, gap day and exit reason.
5. **Sizing and costs are the live ones.** Every cap is a share of `--nlv` (USD; default: the latest net liquidation in the trading DB's `portfolio_snapshots`, read read-only), compounding with the backtest's own realised P&L, and every fill pays the worse of `backtest.fill_haircut` of the mid→natural gap and the cost standard's slippage, plus commission and exchange fee on each leg.
6. **The paper bar (ruling P8).** Run the longest history the subscription reaches, at least 3 years including 2020 and 2022 if it has them: `python -m scripts.spreads_backtest --start 2023-01-03 --end <last session> --report`. It prints, and with `--report` writes to `data/envelope_reports/spreads_paper.json`: sessions, trades, mean P&L per session after costs, the 5th percentile of 10,000 session-clustered bootstrap means, win rate beside break-even win rate, worst day, worst 20 sessions against the limit (−2% of the stated NLV) and the tag breakdowns. **PASS** = the bootstrap 5th percentile is above 0 **and** the worst 20 sessions lose no more than 2% of NLV; under 60 sessions is **insufficient data** (changes nothing); a FAIL changes nothing either. The harness has never run against a real Theta Terminal: expect fixes on first contact.

### Moving to paper orders

**Shadow until the paper bar (risk-envelope ruling E1).** `mode: paper` in `config/spreads.yaml` trades paper only while the data-gated switch `spreads_paper` is `on`; until then the service trades the **shadow** book and the day card's header says *shadow until the backtest passes*. The EOD run applies a PASSed `spreads_paper.json` (the switch turns `on`, in paper only, with a Telegram notice); you can also set it by hand: `python -m scripts.envelope switch spreads_paper on` (and back: `… off`). The switch is read once at the service's start, so `./ibkr restart` after it changes. A paper spread still open when the book drops to shadow is still managed to its close by a closes-only paper executor; nothing new opens on paper. In live the switch always reads `off`, and the service idles in live anyway.

Only do this if shadow **and** backtest both show positive expectancy after costs (the paper bar above is that test).

1. During RTH, run `python -m scripts.spreads_combo_check --short <spot−60> --long <short−5>`. TWS must show the BAG as a **credit**. If it shows a debit, stop: see STATUS.md.
2. Still during RTH, run `python -m scripts.spreads_combo_check --short <spot−5> --long <short−5> --fill`. It opens a one-lot near the money and closes it straight away, then prints `OK` or `MISMATCH` for each fill price's sign (the executor expects a negative average for the opening credit and a positive one for the closing debit), followed by every execution IBKR reported with its secType and commission. Any `MISMATCH`: stop and see STATUS.md. Note in STATUS.md whether a `secType=BAG` line appears and whether every line has a commission: the executor waits for a commission on every fill. If it says the close did not fill, close the SPY spread by hand in TWS at once.
3. Leave the trade ledger on your **real** account. It tracks one account and ignores paper fills by design (`ledger.account`; changing it to the paper account would make every real-account import fail `account_mismatch`). Paper spread results live in `data/spreads.db`: `python -m scripts.spreads_report --mode paper`.
4. Set `mode: paper` and restart.
5. If the Spreads thread says *the broker does not hold all of* a spread, a leg is still live at IBKR: check the position in TWS and close the rest by hand; do not mark it settled. If it says the broker *shows neither leg* of a spread, or that a spread *expired … but spreads.db still holds it open*: check TWS for what happened (an assignment, or a close that filled while the Gateway was down), then record it with `python -m scripts.spreads_resolve --spread-id <id> --debit <price paid per share> [--contracts N] [--commission USD]`.

Live trading is not supported by this build. The service refuses to run with `LIVE_TRADING=true`.

### Commands

| Command | What it does |
|---|---|
| `python -m scripts.run_spreads` | The spreads service (clientId 30). Normally started by `scripts.start` / `./ibkr restart`; `--no-spreads` skips it. Logs to `logs/spreads.log` (`./ibkr logs spreads`). With `spreads.ai.enabled: true` it also wires in the Claude picker (§16) |
| `python -m scripts.spreads_report --mode shadow\|paper [--csv path] [--compare] [--day YYYY-MM-DD]` | Results from `data/spreads.db`, split by every trade tag; `--compare` sets Claude's picks against the baseline book, `--day` prints one day's plan, picks, prompts and replies |
| `python -m scripts.spreads_backtest --start … --end … [--profit-take N] [--trigger move\|always] [--negative-gamma allow\|skip] [--csv path] [--nlv USD] [--report]` | ThetaData minute replay of the live rules, sized at the live shares of `--nlv` (default: the latest portfolio snapshot's) and on the cost standard; prints the paper bar (P8), and `--report` writes it to `data/envelope_reports/spreads_paper.json` for the EOD run to apply. A day whose data won't load is listed as skipped instead of ending the run |
| `python -m scripts.spreads_combo_check --short K --long K [--fill]` | Paper-only check of the combo order sign: display only by default, a filled-and-closed one-lot with `--fill` |
| `python -m scripts.spreads_costs [--db path]` | The cost standard against the record (read-only): median and p90 entry crossing beside the modelled slippage, and the modelled commission per leg beside what paper fills paid. Run it before a record window opens and after any change to `execution.*`; an instrument whose `execution.exchange_fees` entry is still `null` reads BLOCKED |
| `python -m scripts.spreads_reset_month` | Clear the month stop (the human reset): prints what it cleared and posts a notice to the spreads thread. A reset inside the month that tripped changes nothing, since the next entry check finds the month still down 2% |
| `python -m scripts.spreads_resolve --spread-id ID --debit D [--contracts N] [--commission C]` | Settle by hand a spread the service can no longer close (it expired while still open, or the broker no longer holds it) |

### Letting Claude pick the spread (optional)

1. Make sure `claude -p` works for the user the supervisor runs as: `echo 'Reply {"ok":true}' | ~/.local/bin/claude -p --output-format json` prints a JSON envelope.
2. In `config/spreads.yaml`: keep `enabled: true` and `mode: paper` (or `shadow`), then set `ai.enabled: true`. The defaults (Opus — medium for the 09:31 day plan, high for the pick — 45 s pick timeout, 4 pick decisions a day, `menu_size: 4`) are in `config/examples/spreads.yaml`. **The defaults are Opus at medium effort for the day plan and high for the pick. When Opus is unavailable (a usage limit), the call fails with `cli_error` within a second or two and is retried once on `ai.fallback_model`/`fallback_effort` (default `claude-sonnet-5-5`/`high`) inside the same timeout (45 s for a pick, 120 s for the brief; no retry with under 15 s left, since Sonnet/high takes ~12 s; a failed exit that prints plain text counts as `cli_error` too). The PICK and DAY PLAN records then show the Sonnet model. If Claude still cannot answer (anything but a timeout) and at least 15 s remain, the local Ollama model (`claude.ollama_model`, schema-constrained) answers the same prompt: `spreads.ai.ollama_fallback` (default `true`, `false` turns it off), and the PICK/DAY PLAN record shows the model as `ollama:<model>`. Only if that fails too does the pick fall back to the baseline item (`picker failed (cli_error)`). `fallback_model: ""` turns the retry off.** Check the configured model with `echo 'Reply {"ok":true}' | ~/.local/bin/claude -p --model <pick_model> --output-format json` before enabling. `ai.workdir` (default `~/.cache/ibkr-spreads-ai`, created on first use) is where `claude -p` runs; keep it outside the repo so the project `CLAUDE.md` is not loaded into the prompt.
3. `./ibkr restart`. In the spreads thread the day card gains Claude's **Plan** after the 09:31 map, and a 🧠 pick message per decision (the menu, Claude's choice and reason, and what the baseline book did). A failure says `picker failed (...)` and trades the baseline item.
4. Weekly: `python -m scripts.spreads_report --mode paper --compare`. Read the by-decision rows first (did Claude's skips and strike changes make or lose money against the baseline?), then the by-condition rows — rows marked *noise* have fewer than 5 decisions. `--day YYYY-MM-DD` shows exactly what Claude saw and said; `--csv data/spreads_compare.csv` exports every decision. `--compare` covers only the `--mode` you name and only trades opened since the first pick (the header line says so); a recorded pick that was never sent shows as `not_sent`, and `not_sent`/`fallback` decisions stay out of the by-condition tables. The choice distribution splits `took_outer_1`/`took_outer_2` when the menu has two outer strikes.
5. To stop Claude picking, set `ai.enabled: false` and restart: the system goes back to the baseline rule alone.
   Note: the simulated baseline book is only managed while `ai.enabled` is on. Turning it off (or the process being down through the 15:45 time stop) leaves any open `baseline` row unmanaged; it then raises an `expired_open` alert the next day (ignore its "check the broker for an assignment" wording — a baseline spread is simulated and has no broker position) and keeps counting in the baseline gate's open-risk until you settle it. Find its `spread_id` (it ends in `-BL`) in `data/spreads.db` (`sqlite3 data/spreads.db "select spread_id from spread_positions where mode='baseline' and status in ('open','expiring')"`) and settle it with `python -m scripts.spreads_resolve --spread-id <id> --debit <D>`. That script looks the spread up by id only, so it accepts baseline rows, but it books the debit you give it: use the simulated close, or `0` if it would have expired worthless.

---

## 17. News thread

A news service that posts short, number-grounded macro, market and ticker news with what it
means for your book into its own Telegram topic, answers `/news TICKER`, and backs the web
`/news` page. It is **enrichment only**: nothing it produces reaches ranking, the Rules Engine or
sizing, and it holds **no IBKR connection and no clientId** (prices come from yfinance). It runs
as its own process (`scripts/run_news.py`) with its own database (`data/news.db`), and ships
**enabled**: after `./ibkr restart` it starts with the other daemons.

### What it costs

Nothing by default. Every source is free: RSS feeds, Google News search, yfinance headlines and
quotes, the ForexFactory weekly calendar (schedule), and Nasdaq's calendar (economic actuals and
earnings timing, asked with the system `curl`; when it gives no actuals for a day, Yahoo's economic calendar is asked
instead, and its figure is used only when its previous reading matches the schedule's). [Finnhub](https://finnhub.io/register)'s free key is optional and adds company
news with images, general market news and earnings actuals (personal use, 60 calls/min; the
client stays under 50). **Earnings-release alerts need the Finnhub key**: it is the only source
that reports EPS actuals. The 🧠 read uses the same LLM chain as the trade review (`claude -p`,
then local Ollama), capped at `news.llm.max_calls_per_day` (**44** since 2026-10-22: 30 general calls for cards,
digests and briefs, 10 reserved for triage and picture builds, 4 for the dossiers; see "The market picture and the
dossiers" below).

### Enable it

1. In your Telegram group, create a forum topic (e.g. "News"), find its `message_thread_id`
   (§3 "How to create a Telegram bot"), and set `TELEGRAM_THREAD_NEWS=<id>` in `.env`. Optionally
   set `FINNHUB_API_KEY=<key>`.
2. Reinstall to pick up the new chart dependency: `pip install -e ".[dev,sentiment]"`
   (`matplotlib` is now a core dependency).
3. `cp config/examples/news.yaml config/news.yaml` (your copy is git-ignored). Every key has a code
   default, so a missing file just runs the shipped settings. **An existing private `news.yaml`** needs
   `llm.max_calls_per_day: 44` if its `llm:` line spells out 40 (that keeps only 26 general calls a day: 40 less the
   10 reserved for the picture and the 4 for the dossiers); copy the `dossier:` block from the example too, and
   `triage:` and `picture:` if you want to tune them: all three have code defaults identical to the example, so
   leaving them out changes nothing, but then you cannot see what is in force.
   `actuals_lookback_days: 14` (top level, since 2026-11-19) is how many days back a scheduled release with no
   actual yet is polled again (it was 2, which left the October CPI row without its print); the code default is 14.
4. Probe the sources: `python -m scripts.news_probe`. It prints item counts per RSS feed, whether
   Finnhub answers, and re-derives Nasdaq's economic-calendar date offset. Delete any feed that
   returns `0 items` twice from `sources.rss_feeds`. If the probe prints
   `nasdaq econ date offset: inferred 0 (configured 1)`, set
   `sources.nasdaq_econ_date_offset_days: 0` (Nasdaq returned day D−1's US releases under
   `date=D` when probed on 2026-10-09; the probe tells you if that changed).
5. Choose the LLM: `llm.backend` is `cli` (`claude -p` only), `cli_then_ollama` (ships; Ollama when `claude -p` fails, not on a timeout) or `ollama`; `llm.model`
   pins the CLI model, `llm.ollama_model` overrides `claude.ollama_model` (empty = the same model
   the trade review uses).
6. Quiet hours are **Singapore time**: `quiet_hours: {tz: "Asia/Singapore", start: "00:00",
   end: "07:00"}`. Inside them non-critical posts arrive silently (nothing is held back);
   critical ones (high-impact US releases, index drops of 2% or more, VIX spikes, a held name's
   2σ move or earnings, breaking geopolitical news with a market reaction) still notify.
7. `./ibkr restart`. The topic gets `📰 News service online (backend: cli)`.

**Optional: FinBERT sentiment.** `pip install -e ".[finbert]"` (transformers + torch) and set
`sentiment.model: finbert`. The first run downloads the ~440 MB `ProsusAI/finbert` model once. It
scores each headline at ingest (classification, no text generation); if it cannot load, the
service logs one warning and uses VADER. Both feed the same deterministic `det_sentiment` column
the scan's news sentiment reads.

### What you get

| Post | When |
|---|---|
| 🗞️ Pre-market brief | 08:00 ET on US trading days: market tape and futures, overnight stories with a 🧠 read each, today's calendar |
| 🗞️ Close recap | 16:30 ET: index moves, top stories, the day's biggest movers in your universe, tonight's and tomorrow's calendar |
| 🗞️ Week ahead | Sunday 18:00 ET: the week's high-impact US releases and earnings, plus **held options with earnings before expiry** |
| 📊 Macro print | A high-impact US release (CPI, NFP, FOMC, …) gains its actual: first the numbers and the 📘 textbook reaction, then about 15–20 minutes later the same message is edited with the 📈 measured reaction and the 🧠 read. Medium releases the playbook knows (jobless claims, ISM services, UoM) post non-critical cards (silent in quiet hours, inside the hourly cap) |
| 📈/📉 Ticker move | A held name moves ≥ 2σ (a universe name ≥ 3σ) versus SPY, with its chart and your strike drawn on it; "no identifiable catalyst" when the store has no matching story |
| Earnings | A held or universe name reports (needs the Finnhub key) |
| 🔴/🟢 Market move, ⚠️ VIX | SPY/QQQ/DIA crossing −1/−2/−3% or +2/+3%, each level once a day; VIX +15% or crossing 25/30 |
| 🌍 Breaking | A war/ceasefire/sanctions/tariff/Fed/fiscal/energy story from at least two publishers that moved ES/SPY ≥ 0.5% within 30 minutes of first appearing |
| Brief | `/news TICKER` in Telegram or "Request fresh brief" on the web |
| Late promotion | A story the triage dismissed as noise that the market then moved against: "Dismissed earlier; the market moved -1.8% after it. Cause not confirmed." It proves a move, never a cause; at most `triage.max_promotions_per_hour` (2) an hour, each story once, silent in quiet hours and counted in the hourly alert cap |

At most `alerts.max_per_hour` (6) non-critical alerts per hour (the rest roll into the next digest
under "Also flagged (alert cap)"); a second development on the same
story edits the original card's tail (`🔄 Update …`) up to `alerts.max_edits` (3) times, then
replies in-thread. The web console's `/news` page shows the same posts, a calendar column, and a
per-ticker page at `/news/NVDA`; `GET /news/status` shows the service heartbeat, the last
successful answer per source, the news process's breaker states and today's LLM calls against
the cap. A digest whose time passed more than `digests.max_late_minutes` (120) ago while the
service was down is skipped, not posted late. The watchdog (§6b) alerts when
the heartbeat is older than `watchdog.news_max_age_minutes` (30). While a released event's actual has not arrived, the service asks every `sources.econ_pending_poll_seconds` (120)
until `alerts.macro_max_late_minutes` passes, so a slow source still alerts. Likewise a macro print whose
actual first arrives more than `alerts.macro_max_late_minutes` (180) after release (the service
was down, or the source was slow) is not alerted. An in-line print's 📘 column reads ⚪ (no
textbook move), not blank. Law-firm "investors have opportunity to lead … lawsuit" ads are kept
out of cards and digests by `tagging.noise_terms`; a 🧠 read that cites nothing is withheld
(`🧠 withheld (uncited)`) rather than posted.

### The market picture and the dossiers (2026-10-22)

The news service now also keeps two things every `claude -p` call reads (the trade review, `/scan TICKER`, the
roll review, the EOD journal, the spreads picker and the news cards themselves), and the web page *What Claude
knows* (`/more/claude`, §18) shows them. Both are deterministic first: Python computes every number, decides what
is kept, and checks what the model writes; nothing the model writes is kept unless Python can verify it.

| Part | What it does | Config (`news.yaml`) |
|---|---|---|
| **Triage** | New stories are ranked by a Python presort, then one batched model call puts each in a pile: 1 shapes the picture, 2 is worth telling, 3 is noise. It runs at 10:30, 12:30 and 14:30 ET and inside each digest. A story an alert rule fired on, or one about a held name, is never below pile 2. The digest now orders its stories by this (the old editor pass is gone). | `triage.enabled`, `batch_size` 40, `rth_batch_times` |
| **Noise check** | After a story was dismissed, if the market moves against it (a ticker's move net of its beta to SPY, or an index move) it is promoted to pile 2 and posted late (the "Late promotion" card above). | `triage.promote_index_move_pct` 1.0, `promote_ticker_residual_pct` 3.0, `promote_window_min` 60, `max_promotions_per_hour` 2 |
| **The market picture** | Up to five multi-week stories (Python decides how long each lives; the model cannot keep one alive) plus both indices' regimes from the trading process, numbered facts, upcoming events, SPY's calendar-month tendency (labelled a weak signal) and the noise counts. Rebuilt after the pre-market and close digests or when a top story was judged, at most 4 times a day. A failed rebuild keeps the stories by title and marks the picture stale. | `picture.enabled`, `max_rebuilds_per_day` 4, `max_stories` 5, `story_window_days` 7, `story_min_new_clusters` 2, `story_match_jaccard` 0.3, `staleness_hours` 26 |
| **Dossiers** | One note per name the book cares about (`would_own`, `actively_wheeling` and held, about 33). Python refreshes the numbers, a health label and the 7-day sentiment every hour with no model call (outside the window below nothing is refreshed); Claude writes a short profile, the current story (using only the name's own numbers), up to three figures it quotes from the news (shown apart, labelled "Reported in news (not computed by the system)", each checked against the cited story) and proposed events whose dates Python verifies. Six names per call, under their own daily cap. The refresh and the builds run only from the pre-market to the close digest time on trading days: a name added at night has no notes until 08:00 ET. A rejected name keeps its previous notes marked stale; a whole-batch failure makes the service wait an hour (the dossier's four daily calls are then not burned on a down model). | `dossier.enabled`, `batch_size` 6, `max_calls_per_day` 4, `facts_refresh_min` 60, `prose_min_interval_hours` 6, `profile_days` 7, `story_window_days` 7, `max_event_days` 45, `staleness_hours` 26, `max_names_in_review` 8, `keep_days` 30, `health.de_strong` / `de_weak` A `/scan` of a name, or a Claude review of it, also makes its note due again (3 h after its last one, `dossier.researched_min_interval_min`) and rebuilds the market picture once it is 90 min old (`picture.touch_min_age_min`), still inside the daily caps; `dossier.touch_enabled: false` turns that off. |

The daily call budget is `llm.max_calls_per_day` (44): general calls stop at that less `llm.reserved_for_picture`
(10) less the dossier's own cap, so 30; picture and triage calls draw on the reserve; a disabled dossier hands its
4 calls back to general. `GET /news/status` still shows the day's total against the cap. The first day builds the
whole dossier backlog (about 33 names at 24 a day), so a few names wait for the second day. A name's notes appear in
a trade review as a compact note (at most `max_names_in_review` names), and a review that was reused earlier in the
day is redone when a name's story or events changed.

### Commands

| Command | What it does |
|---|---|
| `python -m scripts.run_news` | The news service. Normally started by `scripts.start` / `./ibkr restart`; `--no-news` skips it. Idles when `config/news.yaml → enabled` is false. Logs to `logs/news.log` (`./ibkr logs news`) |
| `python -m scripts.news_probe` | Live probe of every news source (read-only, writes nothing): RSS item counts, Finnhub, and the inferred Nasdaq date offset against the configured one. Run before go-live and whenever a source looks dead |

---

## 18. Market regime, regime sizing and the first restart (2026-10-22)

What the market picture build changes for you (full design: `ARCHITECTURE.md`, the rulebook paragraph and "The news
thread"; status and limits: `STATUS.md`): in a falling market the system now opens **fewer and smaller new puts**
(a regime for SPY and QQQ from the VIX, a per-trade size, a daily count, a small guaranteed floor), waits for a
**lower price** before adding to a name that is dropping (the scale-in ladder, with a same-day block after a loss
exit), pushes **covered-call strikes out** after a breakout, sizes **leveraged ETFs smaller** in every regime, and
lets Claude **lower (never raise)** an auto-opened put's size. Every Claude call also reads a shared market picture
and a note per name. Closes, profit-takes, loss exits and rolls are never limited. **Everything here ships on** (the
regime, the leveraged ceiling, the breakout rule, triage, the picture and the dossiers) **except
`claude_cut.apply_live`, which is off.** It has only been tested offline: nothing has run against real data yet.

### Before the first restart

1. **Add the new blocks to your private config.** `diff config/risk_limits.yaml config/examples/risk_limits.yaml`
   and copy `regime:`, `leveraged_sizing:`, `claude_cut:` and `cc_timing:` (reference: §5, "the regime,
   leveraged-ETF, Claude-cut and covered-call-timing blocks"). Without them the shipped defaults apply and **the
   regime is enabled** at the restart. A mistyped key in a block you add holds new puts and calls (and says so on
   Telegram at start-up) until it is fixed; queued rolls still go. Keep `claude_cut.apply_live: false`. Confirm TSLL's factor in
   `leveraged_sizing.leverage` (2 is a guess; it only matters if you ever sell puts on it).
2. **Add to your private `config/news.yaml`:** `llm.max_calls_per_day: 44` (if your `llm:` line says 40) and the
   `dossier:` block, so you can see and tune it (§17; its code defaults match the example).
3. Nothing else in `.env` or `settings.yaml` is new.

### Restart

Daemons do not hot-reload, so nothing here is live until you restart. `./ibkr restart` restarts the whole stack in
one go (the supervisor starts the approval service and monitor first, then the API, the research worker, the spreads
service and the news service). What matters is that the new code reaches the **trading service** (it creates
`sizing_actions` and owns the regime record), then the **news service** (four new tables in `data/news.db`), and
the **API** last: the API opens both read-only and answers `available: false` or empty sections until they exist,
and fills in on the page's next refresh. Restarting pieces by hand, use that order: trading service, news
service, API. The web page needs the web app to serve this build (`next dev` picks it up; a `next start`
deployment needs a build first).

### Scripts

| Script | What it does |
|---|---|
| `python -m scripts.sizing_report [--since YYYY-MM-DD]` | **Read this before switching `claude_cut.apply_live` on.** Per action kind (regime budget, ceiling and daily-limit trims, the leveraged ceiling, floor lots, ladder and loss-exit blocks, bottoming lots, Claude's cuts, covered-call breakout floors) it prints how many lots were withheld and what they would have earned, as two marks side by side: **exact** (some contracts traded, so the withheld ones are valued at the traded contract's realised P&L) and **shadow** (Black-Scholes at the entry IV on daily closes, not a real fill). The EOD run does the valuing, so recent rows stay unvalued until their expiry settles. Read-only. |
| `python -m scripts.replay_week --db PATH` | Replays the real CSP entries of a window (default 2026-09-30 to 10-20) through the real regime and ladder code, read-only, and prints per entry the verdict and the size and P&L before and after. Open legs are marked at intrinsic value only, so compare shapes, not cents. |
| `python -m scripts.export_week_fixture --db PATH --out DIR` | One-off. Writes the daily bars the replay test (`tests/test_week_replay.py`) runs on. You never need it unless you rebuild that fixture. |
| `python -m scripts.claude_usage` | Where the `claude -p` tokens go, by call kind (§5, the `claude:` block). The picture, the book and the name notes add to every review prompt (offline fixture measurements: STATUS.md post-restart list); check the real weight after a day. |
| `python -m scripts.vrp_lane status` / `report` / `stop --yes` / `reset --yes` | The robust-RV lane's mode, the P7 gate and the kill record; its lots against the pre-registered bars; trip the kill by hand; clear it after a trip (the human reset; see "The robust-RV lane" below). No IBKR connection. |

### Using it

| Where | What you get |
|---|---|
| `/regime` in Telegram | The two regimes, the limits they imply and whether they apply; `/regime off` suspends the regime limits for the day, `/regime on` resumes. A change of regime is announced in the orders thread. |
| An order card | A size line when the regime or the leveraged ceiling cut a put, it took a guaranteed lot, or its fair-value floor was waived (a bottoming-signal lot); the ladder zone for a name under it; a `Breakout` line on a covered call; `Claude suggests N of M` on a manual card when Claude would cut. A trimmed order says so in its detail and in Telegram. |
| The web page **What Claude knows** (`/more/claude`, from More) | Read-only: the market picture, the regime and its limits (with `Off in config`, `Suspended today` and `Cuts paused today` flags), whether Claude's cut is applied (paper) or recorded only (live), what each of the seven Claude calls reads, the stories the triage dropped as noise, and each name's notes. Every piece of Claude's text is labelled as Claude's; Python's numbers are not. |

### The robust-RV lane (week review W-16, paper only)

A put on a short list of liquid names normally has to clear three premium tests: the credit against a fair value
at recent swings, implied over realized volatility, and IV rank. The lane lets a put that fails **only** those
tests open anyway, as a one-contract lot, when its credit is still at least 85% of what Black-Scholes says it is
worth at a steadier realized volatility (RV*: the median of the 20, 60 and 120 day figures) and the market, the
regime and the spread are healthy. Every other gate still applies, at decision time and again at send time, and
Claude's cut still applies. The caps and floors are the `income.vrp_lane:` block of `config/risk_limits.yaml`
(copy it from `config/examples/risk_limits.yaml`; reference: §5). **It ships `record`**: it writes what it would
have opened and opens nothing. The premium trial (§5) and the lane are two separate exemptions; the trial stays
off while the lane is set `on`.

**The low-delta list has its own delta band (week review I-3, your ruling 2026-12-23).** `names_low_delta` (NVDA, AVGO,
CRWD, VST, PLTR) is held to a 0.20 delta, but the ordinary put band (`cash_secured_put.delta_min` 0.20 plus the edge
margin of 0.015 for an IBKR delta or 0.025 for any other) starts at 0.215, so before this change those five names could
never produce a lane lot. They now have a band of their own, `income.vrp_lane.delta_min_low` (0.15) to `delta_max_low`
(0.20), the floor narrowed by the same edge margin (0.165-0.20 on an IBKR delta). For those names only, a put inside it
may have its delta test set aside by the lane (in `on`; in `record` it is only recorded), and at send time the plain
band 0.15-0.20 applies. Every other limit, the main list and every other name are unchanged.

**To turn it on**, in this order:

1. The P7 stabilisation gate reads open (`python -m scripts.vrp_lane status` prints it). The lane never opens a put
   while it is shut, whatever the config says.
2. The pre-registration, `docs/runs/run-2/preregistration-vrp-lane.md`, is committed (it is fixed once the first lane
   lot opens) and Section D of the week-review plan is merged.
3. In your private `config/risk_limits.yaml` set `income.vrp_lane.mode: on` **and** `premium_trial.enabled: false`.
4. Restart the trading service (`./ibkr restart`; daemons do not hot-reload).

**The kill and the reset.** After the close, the EOD run reads the lane's lots since the later of `start_date` and
your last reset. A put that was assigned counts at its value at the expiry close (the premium less what it was in the
money by; with no stored close for that day it counts as the premium kept, with a warning in the log). If their
realised plus marked P&L is down 0.4% of net liquidation, or the mean realised P&L is
negative after 20 closed lots, the lane turns record-only and one line goes to the account thread. A later good day
never clears it; only you do.

| Command | What it does |
|---|---|
| `python -m scripts.vrp_lane status` | The configured and effective mode today and why it is not `on` (gate shut, kill tripped, start date ahead, live, a block that does not load), the gate, the kill and its reason and day, the last reset, and today's lots and open collateral. Writes nothing. |
| `python -m scripts.vrp_lane report [--since YYYY-MM-DD]` | The resolved lane lots against the pre-registered bars (`docs/runs/run-2/preregistration-vrp-lane.md`): each bar met or not, beside the same sessions' ordinary puts. Read-only; it grants nothing. |
| `python -m scripts.vrp_lane stop --yes` | Trips the kill by hand (reason `manual`). Without `--yes` it prints what it would do and returns 1. |
| `python -m scripts.vrp_lane reset --yes` | Clears the kill and stores today as the reset day: the loss window counts lots opened from today. Run it when nothing is tripped and it still stores the day. |

None of the three connects to IBKR; they read and write only the lane's two settings.

### After the restart

Check the first-day items and keep the 4-week review: the **Post-restart review** list in `STATUS.md`
(the first scan writes the regime and `/regime` answers; the first send does not say "ladder not re-checked";
the breakout rule on real bars; `/more/claude` with real data; the real prompt sizes). The review owed about 4
weeks later covers ladder over-blocking (`recovery_closes`, `min_gap_*`), Claude's floor-lot vetoes and
`claude_cut.apply_live`, how often the variance-premium waiver fired, and the dossier stories and quoted figures
that survived checking.

---

## 19. The value book, Parts 1–6: the scorecard, the nightly process, the shadow record, its re-evaluations, Claude as the analyst, money in paper and the Telegram and web surfaces

The value book scores healthy companies against what they are worth
(`docs/superpowers/specs/2026-10-28-value-swing-book-design.md`). Part 1 is the scorecard and
a one-off **calibration dry run**; Part 2 adds a nightly process and the **shadow record**; Part 3
adds **re-evaluations** (spec §7.1) and **Stage 1b**, the point-in-time backtest; Part 4 adds
**Claude as the analyst** (spec §8). None of Parts 1–4 places an order or sends a message; Part 5
(step 10) does, in paper only and off by default.

1. `cp config/examples/value.yaml config/value.yaml` (git-ignored; every key has a code default).
2. The research worker refreshes the value universes nightly (`research_sweep.enabled`, on since
   Part 2; Part 1 shipped it off and the dry run backfilled a database copy itself).
   To follow a company the S&P 100 snapshot and your `universe.yaml` lists do not carry, add its ticker to
   `universe.extra_names` in `config/value.yaml` (default `[]`). It then joins the trading list and the
   nightly sweep, and is scored by exactly the same health, earnings-quality, list-entry and data gates as any
   other name: being on the list exempts it from nothing, and it does not change the rules (no
   `ruleset_version` bump). Restart the value process after editing.
3. The dry run (normally run for you by the plan's orchestrator, on copies, from the branch's
   worktree): `python -m scripts.value_dry_run backfill --env-file .env` then
   `python -m scripts.value_dry_run run --report value_dry_run.txt`. It prints how many names
   fall at each gate per list, GOOGL, META, BAC and MU with every number, the raw companyfacts
   storage and the run time.
4. `ruleset_version` is frozen at `v3` (`src/value/ruleset.py::FROZEN`: v1 = the entry rules the
   operator froze after the dry run, v2 = v1 + `rules.exits`, v3 = v2 + `rules.reevaluation` and
   Part 3's exit-engine rules); a rule change is a version bump with a written reason. **After
   pulling Part 2 or Part 3, refresh the private copy before restarting:**
   `cp config/examples/value.yaml config/value.yaml` (a private file still saying v1 or v2 makes
   the value process idle with a CRITICAL line in `logs/value.log`).
5. **The nightly process (Part 2).** `scripts.start` / `./ibkr restart` runs `value_service`
   (`python -m scripts.run_value`; `--no-value` skips it). With `research_sweep.enabled: true` the
   research worker fetches every value name's filings and bars at 02:00 ET (the first sweep stores
   ~2 GB of raw companyfacts in `data/research.db`). From `service.run_hour_et` (06:00 ET) the value
   process scores the newest settled session once — no night until the sweep has filings for 90% of
   the universe — writes the ticker files and runs the **shadow record**: Python's READY verdicts
   enter at the next session's open with control groups beside them, each READY entry is carried
   under the three exit policies (`value` is the live one; `full` and `hold12` are diagnostics), and
   returns are marked at 21, 63 and 126 sessions against SPY. Nothing is ever ordered. A night
   that fails is retried at most once an hour (CRITICAL in `logs/value.log` after three failures for
   one session). A name the record holds that you later remove from the universe is still scored
   (as `held:<universe>`, never opening a new entry) and its bars and filings stay fresh: the
   process writes their symbols to `data/value_keep_fresh.json` (git-ignored) for the research sweep.
6. **Read the record:** `python -m scripts.value_report` (add `--postmortems` for one postmortem per
   closed position). It proves nothing for months; spec §12 says what it can and cannot show.
7. **Re-evaluations (Part 3).** Each night every open READY shadow entry is checked, session by
   session, for spec §7.1's triggers: a move net of its sector ETF (XLK, XLF, ...: the research
   sweep now fetches their bars, and every name's EDGAR filing list, each night), a five-session
   drift, an earnings report, a 10-Q/10-K or an 8-K item, a news-volume spike, a step into a stressed
   or crisis regime, 90 quiet days. A re-evaluation is recorded in `value_reevaluations`; a Major 8-K
   item (1.03, 3.01, 4.02) sells the main plan's position under every policy (the original-plan twin
   is untouched); under `full` only, a shock moves the stop. From the first trigger the entry also carries its **original plan** untouched, and
   `value_report` prints whether re-evaluating saved money. Splits and dividend adjustments are
   rebased mechanically. For the names the record holds, the research worker reads each new
   10-K/10-Q once for a going-concern doubt the filing asserts; one is a thesis exit.
8. **Stage 1b:** `python -m scripts.value_backtest` scores Python's rules on the first session of
   each month over ~8 years, point in time, and prints the caveats first (survivorship, stand-ins).
   It reads `research.db` read-only and caches ten years of bars in `data/value_backtest/`
   (`--bars research` uses only what research.db holds; `--limit N` or `--names A,B` for a quick run).
   The full evidence universe takes a while and fetches ~500 price histories the first time.
9. **Claude as the analyst (Part 4).** `ruleset_version` becomes `v4` (v3 + `rules.claude`: the
   driver bounds, the 1.5x clamp, the kill-trigger ranges): refresh the private copy
   (`cp config/examples/value.yaml config/value.yaml`) before restarting. Claude reads are **off**
   until you set `claude.enabled: true` in `config/value.yaml` (they spend your subscription's
   tokens: at most `standard_reads_per_day` 15 and `deep_reads_per_day` 3, Sonnet by default). Then,
   after each night, the value process reads the top 15 healthy trading names per list Claude has not
   read (and re-reads one of those top 15 when a new filing lands, Python's fair value moves more
   than 5%, or the verdict is a month old; a name outside a list's top 15 is not re-read), and a
   filing read of each READY name's newest 10-K/10-Q once the research
   worker has sliced it. Claude picks a verdict and a **scenario letter** (A bear to E bull, or X for
   "no view"); Python builds the five scenarios from the company's filed history, computes each one's
   fair value and uses the chosen one's, with no cap (**ruleset v5**, Run 2: copy the new keys into
   the private `config/value.yaml`: `ruleset_version: v5`, delete `rules.claude.clamp_multiple`,
   add `claude.breaker.extreme_share_max: 0.35`, `rules.valuation.ttm_margin_min_share: 0.5` and
   `rules.valuation.capex_ramp_min_ratio: 1.5`, the base reset for a name in a capex ramp: its TTM
   FCF margin under half its own 5-year median *and* its TTM capex/operating cash flow at least 1.5
   times its own 5-year median, so a deteriorating business is not reset). **X is not "no verdict"**
   (operator ruling 2026-11-20): it names no scenario, so the fair value used is Python's own, but
   Claude's validated verdict still decides the effective verdict, bounded by Python's price and
   timing gates, and so, through the usual gates and the autonomy ladder, an X verdict can still
   make the book auto-buy. A bad letter reads as X; a missing or malformed reply, a verdict that
   fails validation and every Ollama reply mean Python's baseline, and a verdict from before v5 is
   no opinion until the name is read again). On a healthy name Claude's verdict becomes
   the **effective** verdict (in paper; in live only with `claude.apply_live: true`), recorded in
   `value_effective`, and a `claude` shadow track runs beside the baseline. A breaker stops Claude's
   verdict applying if its READYs run past 3x the baseline's or its extreme letters (A or E) are more
   than 35% of its letters (at least 8 of them); `python -m scripts.value_claude` shows the breaker, today's budget and the queue,
   `--read SYMBOL` queues a read (run at the next poll) and `--reset-breaker` lets Claude's verdict
   apply again (only nights after the reset count toward the next trip, so the window that tripped
   it cannot trip it twice). `python -m scripts.value_report` prints Claude's track beside the baseline's. In
   Claude Code, `/value SYMBOL` runs the interactive skill (`.claude/skills/value/`), which reads
   `python -m scripts.value_report --symbol SYMBOL --json`.
10. **Money, in paper (Part 5).** Off until you set `book.enabled: true` in `config/value.yaml`
    (paper only: the book idles with `LIVE_TRADING=true`). Before that: refresh
    `config/settings.yaml` (`ibkr.client_ids.value: 31`) and `config/risk_limits.yaml`
    (`portfolio.max_gross_notional_pct`, `max_combined_name_pct`, `value_maintenance_pct`) from
    their examples; set `TELEGRAM_THREAD_VALUE` in `.env` (optional); import the account's trade
    history into the ledger (Flex or an Activity CSV) so the wheel's own share count is complete;
    **add "Order Reference" to the Activity Flex Query's Trades fields** (Client Portal -> Flex
    Queries -> edit the query -> Trades -> Order Reference). The value book's fills reach the ledger
    mainly through Flex, and a Flex query returns only the fields it selects: without Order
    Reference every value fill arrives untagged, counts as the wheel's shares (W), and the name
    freezes after `attribution_grace_hours` (36 h); re-pull after changing the query;
    and run the seven scripted fault drills of the Part 5 plan. Then the night proposes buys for
    READY names with a tranche due (auto when the autonomy ladder allows, else a tap) and sells from
    each held position's `value` plan (Python's exits auto with `automation.auto_close_enabled`;
    anything only Claude's number would sell always waits for a tap), and every 15 minutes in RTH
    the book reconciles its shares with the wheel's, sends approved orders on clientId 31 and, when a
    buy is short of cash, asks the wheel to **release capital**: the trading process closes the
    fewest of the wheel's cash-secured puts at breakeven or better (25% of max profit first), each
    gated twice by the Rules Engine; the buy goes once the cash is there.
    `python -m scripts.value_book` shows holdings, proposals, funding requests and freezes;
    `--approve N` / `--reject N` are the taps; `--clear SYMBOL` clears a frozen share attribution;
    `--split SYMBOL 2:1` restates the book after a split.

11. **Taps, cards and the digest (Part 6).** Every value proposal that waits for a tap is a card in
    `TELEGRAM_THREAD_VALUE` with **Approve** and **Reject** buttons (or a click on the web). A tap is an
    intent the **value process** drains within ~15 seconds (`value.telegram.commands_poll_seconds`),
    never the approval service: it refuses a stale card (the proposal changed), an expired or already
    decided proposal, and anything while `LIVE_TRADING=true`. **Approving only marks the proposal
    approved:** the next RTH cycle (every `book.cycle_minutes`) re-gates it on a fresh quote and only
    then sends; if cash is short the approval may let the wheel close up to
    `book.release.max_closes_per_request` of its cash-secured puts at breakeven or better to fund it,
    and those closes need no further tap. When the book falls `book.drawdown_trim_pct` (25%) from its
    high, **one trim card** per drawdown episode offers to trim every holding to half (a tap creates
    approved half-size sells, each still re-gated and capped at send time). The card stops working after
    30 hours or as soon as the drawdown eases back under 25% (a tap then says the card is out of date, and
    Home stops saying "Trim offered"); if nothing was trimmed, the next breach opens a new offer with a
    new card;
    `python -m scripts.value_book --reset-drawdown` ends the episode. A **Major** re-evaluation of a held
    name posts a card the same day; after each night one **digest** message lists the Minor
    re-evaluations since the last, review cards (a kill trigger fired; held `telegram.no_progress_months`
    with no progress; fair value down `telegram.fv_drop_pct` since entry while the price is not) and
    the proposals waiting (nothing is sent when all are empty; `telegram.digest_enabled: false`
    silences it). Held names with no shadow entry get the same re-evaluation triggers as a shadow
    entry. The wheel's trade review, roll review and `/scan NAME` prompts carry a short **VALUE NOTE**
    about the names the book knows (context only, and it can only ever lower a cash-secured put's
    size; `prompt_note.enabled: false` removes it). The watchdog (§6b) alerts when the nightly run is
    missing. **After pulling Part 6, re-copy** the `telegram:` and `prompt_note:` blocks of
    `config/examples/value.yaml` into `config/value.yaml` and `watchdog.value_grace_hours` of
    `config/examples/settings.yaml` into `config/settings.yaml` (every key has a default, so a stale
    copy still loads), then `./ibkr restart` (the trading service before the API).
12. **The web reads the book** (no setup beyond the API): `GET /value/top`, `/value/book`,
    `/value/positions` and `/value/{symbol}` (`docs/web/api.md`). Opening a ticker file whose research
    inputs moved computes it on the spot from `research.db` and asks the value process to store it.
13. **The web surfaces (Part 6, no setup).** Home carries a **Value** card (the book's holding, ceiling, breakers
    and each open proposal with Approve / Reject, which send the same intents as the Telegram buttons) and a
    **Value** filter on its existing cards (pay stub, positions, Done today, the realised calendar); the stock page
    shows a value block with **Run Claude's analysis**; Research shows **Top opportunities**. A web tap, like a
    Telegram one, approves only: the value process sends at its next RTH cycle. The trim button is Telegram only.
    Restart the trading service before the API after pulling.
14. **First checks after the restart** (book still off): send `/value`, `/value GOOGL` and `/value GOOGL analyse`
    and confirm the reply and that the value thread gets the refreshed card. Once the book is on (after Part 5's
    fault drills), approve one proposal from Telegram and one from the web, confirm the next RTH cycle sends it on
    clientId 31 and `decided_by` reads `telegram` / `web`, then read the first digest and the watchdog's value line
    and confirm a stale card's tap answers "out of date".

### Scripts

| Script | What it does |
|---|---|
| `python -m scripts.value_dry_run backfill [--env-file PATH] [--universe-file PATH]` | Queues and drains companyfacts and daily-bar jobs for both value universes (~520 names; a few GB of raw payloads the first time). |
| `python -m scripts.value_dry_run run [--as-of DATE] [--names A,B] [--limit N] [--no-persist] [--out cards.json] [--report report.txt]` | Scores every name, ranks both lists, writes `data/value.db`, prints the funnel. |
| `python -m scripts.value_universe_snapshot` | Rebuilds the two committed universe CSVs from Wikipedia. |
| `python -m scripts.run_value` | The value process. Normally started by `scripts.start` / `./ibkr restart`; `--no-value` skips it. Logs to `logs/value.log` (`./ibkr logs value`). |
| `python -m scripts.value_report [--track baseline\|claude] [--universe all\|trading\|evidence] [--ruleset V] [--postmortems]` | Prints the shadow record from `data/value.db` (read only), with Claude's track beside the baseline's (Part 4). `--symbol NVDA --json` prints one ticker file. |
| `python -m scripts.value_book [--approve N] [--reject N] [--clear SYMBOL] [--split SYMBOL N:M] [--reset-drawdown]` | The value book's money (Part 5): holdings, proposals, funding requests, freezes; the taps. |
| `python -m scripts.value_claude [--read SYMBOL] [--reset-breaker]` | Claude's side of the value book (Part 4): the breaker, today's read budget and the queue; queues a read; resets the breaker. |
| `python -m scripts.value_backtest [--universe evidence\|trading] [--names A,B] [--limit N] [--start D] [--end D] [--bars provider\|research] [--refresh] [--out F]` | Stage 1b: the point-in-time backtest of Python's rules (Part 3). |

## 20. The risk envelope: its switches, replays, book repair, LES shares and the bridge hedge (2026-11-14 to 2026-11-18)

The risk-envelope build (`docs/superpowers/plans/2026-11-14-risk-envelope.md`) ships behaviours that
must wait on data behind **switches**. Each is a row in `system_settings`; a replay or capture report that
PASSes turns its switch on automatically in **paper** (you get a Telegram notice in the account thread),
and you can set or reverse any of them by hand. In **live** every switch reads its default whatever is
stored (`spxw_ready`, which only records the E3 verdict, excepted). A report never overwrites a value you
set by hand, and a FAIL never turns anything off: only you do.

**The `envelope:` block (Task 12).** `config/examples/risk_limits.yaml` gains an `envelope:` block (the S10 and
U_ew targets, the glide length, the beta settings, the semis names, the leveraged ETFs' governing indexes and the
live-IV chunk size). Your private `risk_limits.yaml` does not have it; without it the code defaults apply, which
match the example, so copying it across only makes the values visible. A mistyped key in it is refused at first use.

**What the envelope does after a restart on this code (Task 13).** Every scan cycle, before the put
generator runs, the trading service measures the book: S10 (the loss, as a share of net liquidation, if
SPY falls 10% in one step, every option repriced with Black-Scholes and **no long option counted**), its
net-of-long-options twin, S20, G10, P20, T20, S-SMH and U_ew (leverage-weighted stock and short-put
strike over net liquidation). It stores one snapshot on stored IV (labelled as such) and, unless
`envelope_enforce` is `off`, one on live IBKR model IV, read for every option position at most ten
market-data lines at a time. The switch ships `record`: nothing is refused, and the limits are
computed as if the glide started today. The **glide** starts on the first session the switch reads
`on` (paper only; it turns on after the survivability harness PASSes and ten clean record sessions,
or by hand): its start is that session's live S10 rounded up to a whole percent and U_ew rounded up to
0.01, and the limits step down weekly to 15% and 1.25 over 13 weeks. A missing live IV, or an
unreadable glide record while `on`, reads as unmeasured and fails closed. If T20 ever exceeds S10 by
more than 3 points on a live measurement, switch `t20_limit` turns on once (paper) with a Telegram
notice.

**What it gates once `on` (Tasks 18-19).** Every new cash-secured put is tested three times against the
same room: the put generator trims its size to the most contracts that keep S10_gross under L(t) and
U_ew under its limit (the card says "risk envelope: S10" or "U_ew"; no lot fits: the strike is
rejected `shock_budget` / `gross_budget`), the Rules Engine refuses one still above them at scan time and
again in the order poll (the poll measures the book on live IV itself), and the executor re-prices the
put's own line at its fresh quote's IV just before it sends. Covered calls, rolls and closes are never
tested. A missing live IV, a failed measurement or an unreadable switch refuses every new put
`envelope_unmeasured`. While the switch reads `record` (the shipped value) nothing is refused: each place
writes what it would have done to `sizing_actions`, kind `envelope_record` (keys ending `:generator`,
`:scan`, `:ticker_scan`, `:send_gate`, `:send`), which `python -m scripts.sizing_report` lists with the
regime's rows. The wheel no longer reads `portfolio.max_gross_notional_pct` (U_ew replaced it; the value
book still does).
The value book (Stage 3, paper) tests each buy at send time the same way on its own cycle's live-IV
measurement: a buy that would take S10 above L(t) or U_ew above its limit is refused and asks the wheel
for no released capital; in `record` its would-be refusals are kept on the proposal (`gate_json`, prefixed
`envelope_record:`). While `on`, value buys wait until the wheel's scan has started the glide.

**Where you see it (Task 14).** The EOD report ends with a **Risk envelope** block: S10 gross and net beside
L(t), S10 at +10 vol points, S20, G10, P20, T20 and S-SMH (gross / net), U_ew beside its limit, *cash after
every ITM put is assigned*, whether it was measured on live or stored IV, and a line per Leveraged Entry Signal
(QQQ, SOXX, XBI: trend, pullback, washout, breadth, tier). When you buy stock in TWS, the account thread gets one
line per buy (within one ledger sweep, `ledger.live_sweep_minutes`, during RTH, once the ledger tracks the
account) with S10 and U_ew before and after and the headroom against tomorrow's L(t); the system never gates
a manual order. The web API serves the same through `GET /envelope` (`docs/web/api.md`); the API reads
the new `envelope_snapshots` table, so restart the trading service before the API.

**The second glide and the S20 limit (Run 2 foundations Tasks 7-8).** L(t) now has two phases: it steps down weekly to
`envelope.s10_target_pct` (15%) at week 13, then to `envelope.s10_target2_pct` (10%) by `envelope.glide2_end_week`
(26) and stays; U_ew keeps its single phase. A glide record written before this reads one-phase, so a running glide
is unchanged until you reset it (`python -m scripts.envelope reset-glide`, §21). A **fixed** S20 limit,
`envelope.s20_limit_pct` (25%, not glided), is tested beside S10 under the same `envelope_enforce` switch: an opening
whose S20_gross after the trade is above it, and which raises S20, is refused `s20_budget`. The bridge hedge still ends
with the first phase (week 13). The three new keys are in `config/examples/risk_limits.yaml`; the code defaults
match, so your private copy loads without them.

**The P7 stabilisation gate and the switches it guards (Run 2 foundations Task 18; hard line 12).** Each EOD run
computes and stores one gate row (`open` or `shut` with its reasons) after the canaries and the mandate state. The gate is shut while
`envelope_enforce` is not `on` or the process is live (`envelope_not_on`), S10_gross sat above L(t) on more than 5
consecutive measured sessions (`over_limit_streak`), the account's mandate state was `breach` on any of the last 20
sessions (`mandate_breach`), a gate canary failed in the last 10 (`canary_failed`), or the current run has fewer than 10
canary sessions (`canary_history_short`); a missing, unreadable or more-than-4-day-old row reads shut. While it is shut,
**setting `leveraged_entry`, `leveraged_sleeve`, `spreads_paper` or `index_1x` to `on` is refused**, whether by
`python -m scripts.envelope switch` or by a PASSed replay report (the report is named in the EOD notice, not applied).
Every limit switch and every `off` / `record` value is exempt. `python -m scripts.envelope gate` shows the rows. Keep
`leveraged_entry` at `record` until it reads open.

### Scripts

| Command | What it does |
|---|---|
| `python -m scripts.envelope show` | Every switch with its value, source (`cli`, `report:<id>` or default) and when it was set; then the latest envelope snapshots (live IV and stored IV: S10 gross and net beside its limit, S20, G10, P20, T20, S-SMH, U_ew beside its limit, cash after every ITM put is assigned) and the glide (start, week, end, today's limits). |
| `python -m scripts.envelope stabilisation` | Spec §3.8's three conditions for raising a limit after the glide: the market-level bottoming signal (from the regime record), the latest survivability-harness result file, and your ruling. Reads only; it never raises a limit. |
| `python -m scripts.envelope gate` | The P7 stabilisation gate (hard line 12): its last 20 daily rows (`open` or `shut` with the reasons), then whether `gate_open()` reads open now. While it is shut, `switch leveraged_entry on`, `leveraged_sleeve on`, `spreads_paper on` and `index_1x on` are refused (and a PASSed report for one of them is reported, not applied); every limit switch and every `off`/`record` value is exempt. The EOD run computes and stores the gate each session after the canaries and the mandate state. Reads only. |
| `python -m scripts.envelope switch NAME VALUE` | Set one by hand (refused if the value is outside the switch's set); sends a Telegram notice. Reverse a report's change with the default it prints, e.g. `python -m scripts.envelope switch slow_breaker off`. |
| `python -m scripts.envelope apply-reports` | Apply the PASSed result files in `data/envelope_reports/` now. The EOD run does this every evening. |
| `python -m scripts.envelope reset-slow-breaker` | The human reset of the slow drawdown breaker (below): clears the trip, sends a notice, and restarts the drawdown window from today's high. Nothing else clears it. |
| `python -m scripts.envelope reset-glide --yes [--allow-above-target]` | Delete the glide record so the next live measurement starts a fresh one, anchored at the run boundary's date (§21). Prints the record it would delete and needs `--yes`; **refuses when the latest live S10_gross is above `s10_target_pct`** unless you add `--allow-above-target` (a reset with a full book would re-anchor L(t) above the target). |
| `python -m scripts.envelope rewindow-slow-breaker [--at ISO]` | Restart the slow drawdown window at an instant (default now) **without** a trip (`reset-slow-breaker` is for a trip). Refused while the breaker is tripped. Used at a run boundary (§21). |

### The slow drawdown breaker (Task 22, 2026-11-15)

A second drawdown leg beside the 3-session one: net liquidation against its highest level of the last 20 sessions
(`envelope.slow_breaker.window_sessions`). Its threshold is the `slow_breaker` switch: `off` (the shipped value, and
always in live), or 8, 10, 12 or 15 percent; a PASSed E14 replay turns it on in paper, or you do
(`python -m scripts.envelope switch slow_breaker 10`). **A trip is not a halt**: orders, rolls and closes keep
running. The wheel's total CSP allocation is halved (`envelope.slow_breaker.csp_budget_fraction`, 0.5), the spreads
book opens nothing, and you get one Telegram notice. It stays tripped when the drawdown recovers; only
`python -m scripts.envelope reset-slow-breaker` clears it, and the window then restarts at the reset's timestamp (only
snapshots captured after it count, so a book still under its old high is not tripped again at once). With the switch
`off` a stored trip blocks nothing: neither the wheel's CSP budget, the spreads book nor the hedge's buys.
`python -m scripts.envelope show` prints its state. It is evaluated on each scan and on each order poll.

**An E14 replay with data always passes.** It writes `passed: true` with the lowest threshold that trips in the
Oct-Nov slide and stays within the episode limit, and **falls back to 15 percent when no threshold qualified**: 15 is the
spec's own answer for that case, so the file is a PASS either way. The notice says which it was (`E14 PASS (fallback: no
threshold qualified): slow_breaker -> 15`) and `fell_back_to_15` is in the result file's metrics. A fallback is not
evidence that 15 percent suits the book: read the replay's table before leaving the switch on. It is `None` (no change)
only when there is no net-liquidation series at all.

### The leveraged sleeve (Task 23, 2026-11-15)

Leveraged ETFs (TQQQ, SOXL) get **no** cash-secured put by default (`leveraged_sizing.csp_mode: drawdown_only`). The
`leveraged_sleeve` switch (`off`; set it by hand, or a PASSed sleeve replay turns it on in paper:
`python -m scripts.envelope switch leveraged_sleeve on`) opens the one exception: above the governing index's
200-day average (QQQ for TQQQ, SOXX for SOXL) a pullback in the nightly Leveraged Entry Signal allows a lot (3% of
net liquidation, leverage-weighted; 6% on a breadth washout); below the 200-day only a bottoming signal plus a 60-session
drawdown of at least one sigma-60 and an IV rank of 50 allows one, at 1.5%. A sleeve put has its own windows (7-14
days, delta 0.15-0.20), at most one lot per name per 3 sessions and two open, and the tier counts every leveraged
put (and, from Task 32a, every LES share) at its leverage, so at today's prices a TQQQ lot (~2.8% of NLV at
leverage) fits only the 3% tier, never the 1.5% one: lots round down and are never raised to one. The windows live in
`leveraged_sizing.sleeve:` of `config/examples/risk_limits.yaml`; your private copy needs the block added by hand (the
code defaults match). The signal must be recent (the EOD run records it); a missing or stale one keeps the sleeve shut.

### The index class and the T20 limit (Task 24, 2026-11-15)

`regime.csp.budget_multiplier_by_class.index_1x` (in the `regime.csp:` block of `config/examples/risk_limits.yaml`; copy it into
your private file, the code defaults match) eases the CSP budget cuts for the broad-index ETFs in
`portfolio.broad_index_etfs` (QQQ): cautious 1.0 instead of 0.7, stressed 0.8 instead of 0.4, crisis 0.5 instead of 0.1,
for the name's own budget and the total CSP allocation. It applies only while the `index_1x` switch is `on` (it ships
`off`; a PASSed research report turns it on in paper, or you do:
`python -m scripts.envelope switch index_1x on`; always off in live). While off, `sizing_actions` rows of kind
`index_1x_record` show what it would have sized (`python -m scripts.sizing_report`). The `t20_limit` switch (H8) turns on by
itself the first session T20 exceeds S10 by 3 points; once on, a put that would raise T20_gross above L(t) is refused
`t20_budget`.

### The tech-linked cap and the stacking rule (Task 25, 2026-11-15)

Two more switches, both `off` until a replay passes (or you set them: `python -m scripts.envelope switch tech_cap on`,
`... switch stacking_rule on`; always off in live). **`tech_cap`:** the book's tech-linked exposure (stock plus short-put
strike x 100 over the `regime.tech_linked` names, TQQQ and SOXL counted at 3x, the value book's stock included) may not
pass `envelope.tech_cap_pct` (60%) of net liquidation for a new tech-linked put: the scan trims the put to the room or
refuses it (`tech_linked_cap`). **`stacking_rule`:** a new put is cut to half size (rounded down; a one-lot put is refused,
`stacking_halve`) when the name already has a short put expiring within 7 days of it, and blocked (`stacking_block`) when
the name has an in-the-money short put or 2 puts were already sent today. The `envelope:` block of
`config/examples/risk_limits.yaml` carries `tech_cap_pct` and `stacking:`; your private copy needs them added by hand (the
code defaults match). While a switch is off, `python -m scripts.sizing_report` shows rows of kind `tech_cap_record` and
`stacking_record`: what it would have done.

**R11, the underwater rule (Run 2 foundations Task 9, behind the same `stacking_rule` switch).** A name held across every book (the wheel's shares, the value book's and the LES book's, at the spot, plus the strikes of its open short puts) at 10% of net liquidation or more (`envelope.stacking.underwater_block_pct`) while the spot is more than 2 ATR(14) (`underwater_atr`) below its basis blocks a new put (`stacking_underwater_block`); a smaller holding that far under halves it (`stacking_underwater_halve`, a one-lot put is refused). The basis is the wheel-adjusted basis for the wheel's shares and the ledger's average cost for the other books' shares. A held name with no price history, basis or ATR is blocked until the bars exist (fail closed). Both keys are in `config/examples/risk_limits.yaml`; your private copy needs them added by hand (the code defaults match).

### Quote capture (Section E, 2026-11-14)

**Hedge-menu quotes (Task 16).** From the first restart on this code, the trading service quotes the index
hedge's candidate legs twice a session, at 10:30 and 14:30 ET (`hedge.capture_times_et`), in the first intraday
cycle after each time: XND (the Nasdaq-100 micro index) and QQQ, 60-120 day puts and put verticals at least
10% wide, bid, ask, displayed size and delta, into the `hedge_quotes` table. It is capture only (no order), at
most ten market-data lines at a time (cancelled between chunks), and it waits while a scan is running. The
`hedge:` block of `config/examples/risk_limits.yaml` is new; your private `risk_limits.yaml` does not need it
(the code defaults match the example, and a mistyped key is refused at first use).

**SPXW wing capture (Task 17).** While the spreads service runs, every time it builds a SPY baseline candidate
it also quotes the same vertical on SPXW (25- and 10-wide) and on XSP (5-wide) at the same distance in expected
moves, into the `spread_wing_quotes` table of `data/spreads.db` (`spreads.wing_capture` in
`config/examples/spreads.yaml`, on by default; a mistyped or missing block falls back to the defaults). It quotes
only: nothing is ordered, and it stays inside `spreads.max_market_data_lines`. After at least 15 capture
sessions run `python -m scripts.spxw_cost_report`. **It needs the SPXW and XSP exchange fees**: set
`execution.exchange_fees.SPXW` and `.XSP` in your private `spreads.yaml` from IBKR's published schedule (they
ship `null`, which blocks the comparison). It writes `data/envelope_reports/E3.json`; E3 passes only when the
spreads paper bar (`spreads_paper.json`) has passed too, and a PASS **only notifies**: the next EOD run sets
`spxw_ready` and posts "Run Task 39 of the risk-envelope plan at a flat-book cutover". Nothing else changes until
you run that task.

**Before the first capture, run the one-off probe** against the paper Gateway (it connects with the
healthcheck clientId and places nothing): `python -m scripts.hedge_capture_report --probe`. It prints what
IBKR says about XND's contract (the underlying's exchange, the option chains and trading classes). The
shipped XND fields (`IND` on `NASDAQ`, trading class `XND`, multiplier 100) were written from the plan, not
from IBKR; if the probe shows different fields, correct `hedge.instruments.XND` in your private
`risk_limits.yaml`. A capture that cannot qualify XND logs a warning and records QQQ only; after 20 sessions
the H4 report then falls back to QQQ.

After at least 20 capture sessions run `python -m scripts.hedge_capture_report` (add `--dry-run` to print
without writing). It writes `data/envelope_reports/H4.json`; the next EOD run applies a PASS (switch
`hedge_instrument` = `XND`, paper only, a Telegram notice in the account thread). When XND fails the bar it also
writes `H4_fallback.json` and the switch becomes `QQQ`. Fewer than 20 sessions writes "insufficient data" and
changes nothing. Reverse by hand with `python -m scripts.envelope switch hedge_instrument none`.

| Command | What it does |
|---|---|
| `python -m scripts.hedge_capture_report [--dry-run]` | The H4 hedge-instrument report over the captured quotes: median quoted spread of the default item's legs (at most 8% of mid), displayed size against the bridge's contract count (at least 80% of captures), all-in cost per protected point against QQQ's (at most 1.5x); writes `H4.json` (and `H4_fallback.json`). |
| `python -m scripts.hedge_capture_report --probe` | One-off: print XND's and QQQ's contract fields from the paper Gateway. |
| `python -m scripts.spxw_cost_report [--db path] [--dry-run]` | The E3 cost report over the SPXW wing capture (read-only): median all-in round-trip cost per $1,000 of max loss for SPXW 10- and 25-wide and XSP 5-wide beside SPY 5-wide; writes `data/envelope_reports/E3.json`. |

### The replays and the harness (Section H, 2026-11-15)

Each replay below reads the trading database **read-only** (SQLite `mode=ro`; `--db` points it at a copy), prints a
PASS / FAIL / "no result" with its numbers, and writes a result file plus a `*_report.txt` under
`data/envelope_reports/`. The EOD run applies every PASSed result file by turning its switch on, in paper only
(`python -m scripts.envelope apply-reports` does it by hand). **A FAIL, or "no result" (not enough data), never turns a
switch off**, and a switch you set by hand is never overwritten by a report; only
`python -m scripts.envelope switch NAME VALUE` changes one back. A replay that cannot read its inputs (no database, no
snapshot, a price series missing) writes nothing and says why; it never invents data.

| Command | What it does |
|---|---|
| `python -m scripts.envelope_harness [--db PATH] [--since DATE] [--attempt-every N] [--dry-run]` | The survivability harness (P1, P2): today's book on the `price_history` panel, the analytic worst case (S10, S20, G10, P20, T20, S-SMH, gross and net, plus the spreads book's 2% month) and the always-most-aggressive path under the envelope against the status-quo path, with the `record` sessions in `envelope_snapshots` and their defects. A PASS needs no admission above L(t) or L_ew(t), a worst 20-session drawdown no worse than the status quo's, **and** at least 10 clean record sessions; writes `harness.json` (switch `envelope_enforce` -> `on`). Run it after the envelope has been in `record` for 10 sessions. |
| `python -m scripts.envelope_rules_backtest [--db PATH] [--start DATE] [--end DATE] [--dry-run]` | The E15 backtest: replays the tech-linked cap and the stacking rule against the 10 `claude_cut` puts and the profitable uncut system CSP opens of Oct 13-Nov 12. Each rule is judged on its own: it must trim or block at least 6 of the 10 cut puts and block at most 25% of the profitable uncut opens. Writes `E15_tech_cap.json` (switch `tech_cap`) and `E15_stacking.json` (switch `stacking_rule`). The value book's stock is not in its tech exposure. |
| `python -m scripts.slow_breaker_replay [--db PATH] [--since DATE] [--dry-run]` | The E14 replay: picks the slow drawdown breaker's threshold (8, 10, 12 or 15 percent from the 20-session NLV high): the lowest that trips in the Oct-Nov 2026 slide on your real NLV history and has at most 2 trip episodes in the panel's first 12 months (today's book on `price_history`); 15 if none does. Writes `E14.json` (switch `slow_breaker`); the EOD run sets the switch to that threshold in paper unless you set it by hand. |
| `python -m scripts.sleeve_replay [--db PATH] [--since DATE] [--dry-run]` | The E7 replay: the leveraged-ETF lots the drawdown sleeve would have opened on the `price_history` panel (the Leveraged Entry Signal above the 200-day, the half tier on the bottoming path below it), valued with the wheel's leveraged rules (roll first, buy back at the 2x line). PASS: total P&L at least 0, no lot losing over 1% of your net liquidation, at most 2 open at once; no lot opened is "no result". Writes `E7.json` (switch `leveraged_sleeve`). Needs `iv_history` and `price_history` for TQQQ/SOXL and their governing index (QQQ, SOXX; SMH stands in for SOXX). |
| `python -m scripts.cc_floor_replay [--db PATH] [--since DATE] [--dry-run]` | The E12 replay: monthly 30-day covered calls on your held stock under the basis floors 1.00, 0.95 and 0.90 (call delta 0.20), counting premium, call-aways, upside forgone and S10. A floor below 1.00 passes when it earns more premium than the extra upside it gives away and S10 is no higher; the lowest passing floor is written to `E12.json` (switch `cc_basis_floor`). The leveraged ETFs you hold are replayed on their own at no floor and delta 0.25 (`E12_leveraged.json`, switch `leveraged_cc_auto`); until that passes a leveraged call stays tap-only. |
| `python -m scripts.les_replay [--fill-lag 0\|1] [--refresh] [--ignore-reproduction] [--dry-run]` | The L8 replay of the Leveraged Entry Signal: QQQ->TQQQ and SOXX->SOXL, each on a synthetic 3x (2000-06-01..2016-12-31) and the real ETF (2017 on), for buy and hold, the 200-day filter and LES. It downloads daily closes from 1999 through the price provider (about four series, cached under `data/envelope_reports/les_cache/`; `--refresh` fetches again) and the Nasdaq-100 breadth history, so it needs internet the first time. PASS: LES's Sharpe at least the filter's in 3 of 4 cells and its max drawdown no worse than buy-and-hold's in all 4; writes `LES.json` (switch `leveraged_entry` -> `on`, paper only; always refused in live). **It checks its own numbers against the spec's table to within 0.5 points; a larger gap prints STOP and writes no verdict until you have looked** (`--ignore-reproduction` writes it anyway). The criterion was set after seeing the same numbers, so a PASS is a reproduction check; the forward `record` period is the clean evidence. |

### Book repair (Section I, 2026-11-15)

Each evening, after the EOD report, the system posts **tap-only repair cards** to the account thread
(`repair_proposals` in the trading database). Every card shows S10 (gross) and U_ew before and after the
proposal beside today's L(t). **A repair card never acts by itself, at any autonomy level**: your tap is the
only way, and an approved order is still checked by the Rules Engine when it is decided and again, on a
fresh quote, when it is sent.

| Card | What Approve does |
|---|---|
| Covered-call overlay | Queues the call like any approved card. It is the best call the day's scans found on shares that are still uncovered, at the strike floor the `cc_basis_floor` switch allows (never above `covered_call.min_strike_vs_basis`). On TQQQ/SOXL a call below your cost basis is allowed only at delta 0.25 or less and stays tap-only until the `leveraged_cc_auto` switch is on |
| Stop adding | Removes the name from `would_own` (no new cash-secured put on it). Shown while S10 is above L(t), for the names that carry most of it. Undo it on the web Universe page |
| Trim | Sells the whole shares that take `envelope.trim_points` (default 1) points off S10, as a limit order at the mid of a fresh quote. Shown while S10 is above L(t). It only ever sells the wheel's own shares that are not under a covered call: never a value-book share, never an LES share. The order is refused (and the card says why) if the shares are no longer there, the quote is missing, or the account has changed |
| De-lever | For every leveraged ETF the wheel holds (TQQQ, SOXL): sells the shares not under a covered call, then buys the unleveraged twin (QQQ, SOXX) worth at most the same index exposure. "Sell only" skips the twin. The buy waits for the sell to fill, is sized to what filled, and is refused if it would take S10 or U_ew over L(t); LES shares are never sold here |

Every proposal, tapped or not, is re-valued each evening from stored closes (`repair_proposals.shadow_value`),
so you can read later what acting on it would have earned.

### LES share orders (Task 32a, paper only)

The Leveraged Entry Signal can buy and sell TQQQ, SOXL and LABU shares **by itself**, in paper only, behind the
`leveraged_entry` switch. It ships at `record`: from 10:00 ET each cycle it writes every would-be buy or sell, with
the Rules Engine's verdict, to `sizing_actions` (kind `les_record`; `python -m scripts.sizing_report` and the database
show them) and sends nothing. The LES replay's PASS (`python -m scripts.les_replay`) turns it `on` in paper; in live
it is always refused, even if you set it by hand.

When it is `on`, a notice in the account thread names each order: `LES BUY 16 TQQQ (paper): filled, 16 @ 60.00.
Signal QQQ 2026-11-13: tier 3%; ...` (the signal's reasons and tier follow). A **buy** comes on a pullback (3% of net
liquidation, leverage-weighted, with the sleeve's puts) or a breadth washout (6%) while the index is above its 200-day
average, at most once per ETF every 3 sessions, and only if S10 and U_ew stay within L(t) after it; `refused: ...`
names what stopped it. A **sell** of every LES share comes at the first cycle after two closes under the 200-day
average (a trend break), and is never blocked by the envelope. LES shares are their own book (`orderRef les:<id>`,
ledger `book="les"`): the wheel never writes a covered call against them, never counts them, and a trim or de-lever
never sells them. Turn it off with `python -m scripts.envelope switch leveraged_entry off`.

**LABU on XBI (W-12, 2026-12-23).** `regime.leveraged_entry.governing` maps `LABU: XBI` and
`regime.leveraged_entry.pullback_only: [LABU]` (every entry must be a governing key, or the config refuses to load):
LABU's signal has the trend and pullback legs only (a 3% tier on a pullback above XBI's 200-day, a sell on a trend
break), never the Nasdaq-100 breadth washout, which says nothing about biotech. LABU stays CC-only in the universe;
XBI is not added to it, and `envelope.governing` is unchanged **on purpose: `regime.leveraged_entry.governing` maps LABU to XBI for the signal, but `envelope.governing` does not.** Adding `LABU: XBI` there would change how the shock engine prices a held LABU (`shock.name_move`: 3 x beta(XBI), 4.5 x until XBI has history, instead of min(beta(LABU), 3)), and `tests/test_shock_inputs.py::test_the_envelope_block_parses_to_the_shipped_defaults` pins the shipped default. The cost is cosmetic (the signal and the envelope name different references for one ETF; measured exposure is unaffected). **Pending an operator ruling.** The mapping also makes LABU a key of the signal's `governing`, which `regime_limits.les_index` reads: if LABU ever joined `would_own` with `leveraged_sleeve` on, the drawdown sleeve would open to it, so that is part of the same ruling. The EOD price append and `scripts.backfill_prices` now
take every governing index, so XBI history is kept from the next run. **Your steps after updating (the private files
are yours):** add `LABU: XBI` to `governing:` and `pullback_only: [LABU]` under `regime: leveraged_entry:` in your
private `config/risk_limits.yaml` (copy the two lines from `config/examples/risk_limits.yaml`), restart, then run
`python -m scripts.backfill_prices --refetch XBI` once so XBI has the 201 closes the signal needs. Until then XBI has no
signal and LABU is never bought. The switch still ships `record`.

### The bridge hedge (Section J, paper only)

The trading service can buy index puts by itself, **in paper only**, as a cushion while the book is repaired: the
bridge of spec §3.10. Python runs all of it: it picks the item, sizes it, prices it and sends it, and every order is
checked by the Rules Engine (`validate_hedge`) when it is decided and again on a fresh quote when it is sent. No
Claude output reaches it. In live it does nothing.

**Before it can run:** add `hedge: 32` under `ibkr.client_ids` in your private `config/settings.yaml` (the bridge
connects as clientId 32 for one cycle and disconnects; without it the bridge logs a warning and does nothing; two
client ids that share a number now stop the config from loading). The `hedge:` block's `underlyings`, `budget`,
`stress`, `max_hedge_delta_share` and `t_minus_close_sessions` keys are in `config/examples/risk_limits.yaml`; your
private copy needs them only to change a default.

**When it starts:** on the first intraday cycle on which `envelope_enforce` reads `on` and the H4 report has set
`hedge_instrument` (XND, or QQQ as the fallback). It fixes NLV0 (net liquidation that day) and posts "Bridge hedge
started". From then on, each cycle: with no position open it buys the default item (the put or put vertical with
the best minimum protection per dollar, 60-120 days, sized to half the gap between S10 and 15%, within the budget:
at most 1.0% of NLV0 net over the bridge, 0.25% a month plus two months' allowance, 0.6% open at cost, and never
more than half the book's beta-weighted delta); at 30 days to expiry it rolls (sells the old, buys the current
default). After a VIX close at or above 25, or a VXN close at or above its one-year 90th percentile, during a halt
or while the slow breaker is tripped, it buys nothing new; a roll goes ahead only if the sale pays for the new
item, otherwise the position is held. On QQQ it closes the position two sessions before expiry, and if that
close does not fill it tells IBKR not to exercise the put (a lapse instruction), so the put never sells shares. For a vertical it sends no lapse instruction when the underlying's price is unknown (it tells you instead), and none when both legs are in the money; a contract that does not qualify gets none either, with a message to check the position by hand.
XND settles in cash; the settlement is booked from the last captured price (an estimate; your statement has the
exact cash).

**Its notices** (account thread): "Bridge hedge started ...", "Bridge hedge buy: QQQ outright 3/3 @ 6.05 (filled;
ref hedge:h20261118-ab12cd)" (or "not sent: <reasons>"), "roll sale" / "roll buy", "roll held under the stress
block", "sale (t_minus_close)" with "Lapse instruction sent ...", "settled in cash at ...", "ended at the glide's
end". The hedge's day P&L counts in the daily loss breaker **net** (a gain offsets the wheel's loss), and a trip
card names the wheel, spreads and hedge books.

**When it ends:** at the end of the envelope's glide nothing new is bought or rolled; the open position is sold at
its roll date. Then, or earlier if the size rule has asked for nothing for 20 sessions, it posts the **review
record** once: premium spent, what each down leg returned, execution against mid, and the R² of the book on the
instrument. **The default is off**: continuing needs a fresh ruling. Stop it by hand at any time with
`python -m scripts.envelope switch bridge ended` (nothing new is bought; the open position is still managed).

| Command | What it does |
|---|---|
| `python -m scripts.hedge_report` | The bridge's record (read-only): premium paid, received and net against NLV0; each down leg (the index at least one 60-session sigma below its 60-session high) with the hedge's value and the book's change at the trough and at exit and the cover ratio; execution against the approved mid; the rolling 60-session R² of NLV on the instrument. |
| `python -m scripts.hedge_report --review` | Prints the one-page review record and posts it to the account thread ("Default: off"). |

### Claude's paper put budget, HP (Mastermind B2 Part 2, paper only)

A small, separate way for the system to buy index puts, **in paper only**, where **Claude chooses when and which**, and Python does
everything else. After each close the Mastermind's brief (§23) is shown a menu Python built from the day's captured quotes (up to
eight items: puts and put verticals on the hedge's instrument, XND, 30-45 and 60-90 days out, long delta about 0.30 or
0.15-0.20; each lettered A-H, every price and size Python's). Claude names one letter or `N` (no buy). The next session between
10:00 and 10:30 ET (or within 30 minutes of an amendment that named a letter) Python re-quotes the item, sets the contract
count from **one fixed unit** (0.1% of NLV0, where NLV0 is the Run 2 boundary's net liquidation), checks it with the Rules Engine
(`validate_hedge`) and again on a fresh quote when it sends, and sends a limit order at the mid. It sells the put at 21 days to
expiry. Claude never sets a unit, a count, a strike, a price, a tenor or an exit. **It is not the bridge (above)**: HP has its own
unit, its own pace and its own ref (`hedge:claude:<id>`), earns no headroom and is exempt from the bridge's VIX block.

**The limits** (all in `hedge.hp`): one unit accrues on the day you start it and one more every 30 days, at most 3 banked; at most
one buy a session, 3 units open at cost, 12 buys in any 365 days.

**It sends nothing until all of these hold:**

1. `hedge.hp.enabled: true` in your **private** `config/risk_limits.yaml`. **It ships `false`**: no menu is built and nothing is
   sent. Copy the `hedge.hp:` block from `config/examples/risk_limits.yaml` (git-ignored; never `git add` it).
2. `ibkr.client_ids.hedge` is set (HP connects as clientId 32 for one cycle, like the bridge).
3. You ran `python -m scripts.hp start --yes`, which fixes the start day. **HP starts only with this command**; until then it is
   record-only.
4. The P7 stabilisation gate is open (`python -m scripts.envelope gate`). While it is shut, a letter is **recorded as a shadow
   decision** and valued from captured quotes, and nothing is sent. In live HP does nothing at all (the Rules Engine refuses every
   `hedge:claude:` order under `LIVE_TRADING=true`), and nothing here turns it on.
5. The Mastermind is on (§23) and names a letter. A missing, malformed, stale, failed or Ollama-written answer is no buy.

**Before you turn it on (re-review owed):** Part 2 was built with the hedge instrument gate waived (2026-12-02). Check HP's menu
against the real captures (`python -m scripts.hedge_capture_report --funnel`, `hedge_hp_menus`) once at least 15 of the last 20
captured sessions carry a priced XND default item, then set `hedge.hp.enabled`.

**Its breaker.** At HP's first cycle each session it checks: 6 units lost since the start or your last reset (realised and marked), or HP's
own series (its sent and shadow letters) 4 units behind the schedule control over any rolling 6 months, or any circuit-breaker halt or the
slow breaker. A trip sets HP record-only (a Telegram notice in the account thread) and only you clear it, with `python -m scripts.hp reset --yes`.
A reset is your ruling to continue: it opens a new window from the reset day, so the loss that tripped it is not counted again, and a fresh
loss of 6 units (or 4 behind) trips it again. A trip on an account breaker still stands until that breaker clears. While the gate is shut, a
shadow letter uses the virtual unit, so a second letter with no unit banked is `refused`, not another shadow.

| Command | What it does |
|---|---|
| `python -m scripts.hp show` | HP's state (started, record-only and why), the unit and where NLV0 came from, the bank, buys in 365 days, the open cost and the P7 gate. Writes nothing. |
| `python -m scripts.hp start --yes` | Fixes the start day once (one unit that day). Without `--yes` it prints what it would do and returns 1. |
| `python -m scripts.hp stop --yes` | Record-only by hand (`operator`): letters are valued in shadow, nothing is sent. |
| `python -m scripts.hp reset --yes` | Clears record-only after a breaker, keeps the start and opens a new breaker window from today. The only way to clear it. |
| `python -m scripts.hp_report [--since DATE]` | HP's and C1's record on captured quotes (read-only, no IBKR connection): decisions by status, net per unit under Python's exit with the expiry value beside it, the split by VIX state, the four controls (the schedule, random timing with Claude's percentile, no hedge, the block counterfactual), the stance record and the breaker. |

**The 12-month review.** HP is paper only and nothing in the record promotes it. After a year (`docs/runs/run-2/preregistration-mastermind-b2.md`
section 15) read `hp_report`: it shows the cost, the state mix, execution and gross failures, and nothing more. Going live, or
raising the unit, is a separate ruling and a change to the permanent hard lines (`CLAUDE.md`).

**C1 (the bridge stance) is record only.** The brief also writes `hold`, `add`, `cash_in` or `none` for the bridge (`mm_stances`);
`add` names a letter of the same menu and is valued against none in `hp_report`. Nothing sends it.

### After the merge: your checklist (risk envelope)

The daemons do not hot-reload, and your private configs are git-ignored, so nothing below happens by itself.
Every key has a default that matches the example, so a missing key never stops the system; the edits make the
values visible and the first two are required.

1. **`config/settings.yaml`** (private): add `hedge: 32` under `ibkr.client_ids` (the bridge connects on it; two
   names sharing an id now stop the config loading) and `market_data.reference_iv_symbols` /
   `reference_price_symbols` (the example shows SPY, `^VIX`, `^VXN`; the IV sanity check reads the last two).
   **Before you restart, confirm your private `settings.yaml` gives every process its own client id and has
   `hedge: 32`**: the config now refuses to load when two names under `ibkr.client_ids` share a value, and every
   service would then fail to start.
2. **`config/spreads.yaml`** (private): leave `mode: paper` (the `spreads_paper` switch keeps it in shadow until the
   paper bar is met) and copy the new keys from `config/examples/spreads.yaml`: the `risk:` block (the old
   `*_pct_of_capital` caps are replaced by `*_pct_of_nlv` ones, plus `calendar_block`), the cost-standard keys under
   `execution:` and the `wing_capture:` block; fill each `execution.exchange_fees` entry that is `null` (SPXW, XSP) before the
   E3 cutover.
3. **`config/universe.yaml`** (private): the SOXX and SPY-IV edits in `config/examples/universe.yaml`, then
   `python -m scripts.backfill_prices` and `python -m scripts.backfill_iv --symbols SPY,SOXX`.
4. **`config/risk_limits.yaml`** (private): the `envelope:`, `hedge:`, `iv_sanity:`, `regime.leveraged_entry`,
   `leveraged_sizing.csp_mode` and `portfolio.broad_index_*` keys, if you want them visible.
5. **Restart** with `./ibkr restart` (the trading service first, then the API: the API reads the new tables).
6. **LES and breadth:** run `python -m scripts.breadth backfill` once. `config/breadth_constituents.yaml` is committed
   (101 tickers as of 2026-12-29, after the December reconstitution). **Refresh it after each quarterly
   rebalance** (next: March 2027; then June, September, December): edit it by hand from Nasdaq's own list (`as_of`, `source`, `ndx: [...]`,
   100-102 tickers) and commit it (`python -m scripts.breadth refresh-constituents` refuses to write on a page without
   the components table). `leveraged_entry` ships `record`; it
   turns `on` (paper only, buying and selling) from the LES replay's PASS, and
   `python -m scripts.envelope switch leveraged_entry record` reverses it.
7. **`config/macro_calendar.yaml`:** spot-check its 39 CPI, PPI and Employment Situation rows against bls.gov. They
   were read through a summarising fetch, never from raw HTML.
8. **The spreads backtest** needs a ThetaData Options Standard subscription and its Terminal running: `python -m
   scripts.spreads_backtest --start <earliest> --end <latest> --report`. Expect harness fixes on the first run.
9. **Read each PASS or FAIL notice** in the account thread; reverse any switch with
   `python -m scripts.envelope switch <name> <value>`.
10. **Research sessions (not built as scripts):** the wheel-faithful index-class replay (E10, S&P 1991-2026 and NDX
    2002-2026) and the hedge monetisation replay (H5) are meant to be run as Claude Code research sessions, each
    writing an `EnvelopeReportResult` file to `data/envelope_reports/E10.json` / `H5.json` (switch `index_1x` /
    `hedge_monetisation`). Until they do, those two switches stay `off` / `none`.
11. **E3:** after the PASS notice (`spxw_ready` set), the spreads move to SPXW and SPY to the wheel is a separate
    plan task (plan Task 39) run at a flat-book cutover. Nothing in this section does it.
12. **E4:** read the bridge's review record when it posts. Continuing the bridge needs a fresh ruling.

**First live-paper watch.** None of the order paths below has run against the paper broker; the first of each
should be watched: a tapped trim or de-lever, the first LES buy once `leveraged_entry` is `on` (does its
`orderRef` reach the ledger as `book="les"`), and the first bridge hedge order (the BAG sign of a vertical,
XND's tick sizes). Run `python -m scripts.hedge_capture_report --probe` first.

## 21. Starting a run: the boundary procedure (Run 2 foundations, 2026-11-19)

A **run** is one labelled stretch of the paper (or live) account under one rule set. Run 1 ended with the
liquidation of 2026-11-18; Run 2 starts from cash. Every Run 2 report (the scoreboard, the glide's start, the slow
drawdown window, retention) reads the **run boundary**: one row in `run_boundaries` holding the run number, the UTC
instant, the ET session date and the account's net liquidation then. A boundary is history and is never rewritten
(`mark` refuses a run number already marked, a non-positive NLV and a row that would break the order, since runs and instants must increase together; an earlier run may be marked after a later one, which is how Run 1 is added after Run 2). `mark` does **not** touch the
glide or the slow window: each re-anchor is its own command so it shows in the log, and `show` prints all three states.

**The procedure** (Mastermind spec §6A P9). Do it in order; stop at any step that does not look right.

1. **Stop new openings.** `/halt` (or `/autonomy observe`); cancel any open approvals; reject any open repair proposal.
2. **Close in one RTH session**, with limit orders at or near mid: buy back every short put, then sell every share
   line. Never let a short expire into assignment.
3. **Let the ledger and the reconciler book it.** `python -m scripts.healthcheck` must show no position, and no open
   approval or repair proposal may refer to a closed position.
4. **Close the campaigns.** `python -m scripts.campaigns close-flat --dry-run`, read the list, then without `--dry-run`.
   It closes every open campaign whose name holds no short option and no shares (it reads the newest stored portfolio
   snapshot and refuses when there is none). The EOD run does the same every night.
5. **Mark the boundary.** `python -m scripts.run_boundary mark --run N --at <the last liquidation execution, UTC> --nlv <the first flat snapshot's NLV> --yes`
   (without `--yes` it prints the row and writes nothing).
6. **Re-anchor.** `python -m scripts.envelope reset-glide --yes` (only if a glide record exists; it refuses above the
   target without `--allow-above-target`), then `python -m scripts.envelope rewindow-slow-breaker --at <the same instant>`.
   The next live envelope measurement writes a new glide dated from the boundary, starting at the target on a flat book.
7. **Check.** `python -m scripts.run_boundary show` prints the boundary, "glide: not started" (or a record dated from
   the boundary at the target) and the slow window's start; then `/resume`.

**Worked example (Run 2).** The Run 1 liquidation finished at 2026-11-18T18:53:54Z with net liquidation $588,867:

```bash
python -m scripts.campaigns close-flat --dry-run
python -m scripts.campaigns close-flat
python -m scripts.run_boundary mark --run 2 --at 2026-11-18T18:53:54Z --nlv 588867 --note "Run 1 liquidated" --yes
python -m scripts.envelope reset-glide --yes
python -m scripts.envelope rewindow-slow-breaker --at 2026-11-18T18:53:54Z
python -m scripts.run_boundary show
```

Run 1's start may be marked as well (`--run 1 --at 2026-06-22T20:00:00Z --nlv 787576`) so reports can label it; mark
run 1 first, since runs and instants must increase together.

### What a boundary changes

- **The glide** starts at the boundary's ET date (not the day of the first measurement), so it is measured from the
  run boundary.
- **Retention is run-scoped.** The EOD run no longer deletes any `portfolio_snapshots` row, or any non-generator
  `risk_verdicts` row, at or after the previous run's start (the current run plus one is always kept); before a
  boundary exists the day rules stand. `risk_verdicts` rows of stage `generator` (99% of the table) keep 14 days, and
  before pruning the EOD writes a permanent per-day count by stage and reason into `risk_verdict_daily`, so "did this
  reason ever fire?" stays answerable. `envelope_snapshots` are never pruned.
- **The assignment backstop.** Besides the position-diff detector, the EOD run reads the broker ledger: an
  assignment execution marks the open campaign of its underlying assigned, once per execution (this is what catches a
  rolled leg the detector cannot see, the GOOGL Oct 26 case).

### What the EOD report and the gates show in Run 2

- **The scoreboard (Task 14).** With a run boundary marked, the EOD summary opens with the account's return since the
  boundary against the 50/50 SPY/QQQ benchmark and the excess, its drawdown against the benchmark's, and the **mandate
  state** (the line reads "Against the market:" then `within limits`, `OVER THE LIMIT` naming the leg, or `not measured yet`): the beta leg breaches above 1.0 (60-session beta, else 20),
  the drawdown leg above 1.1 times the benchmark's drawdown plus 1 point. The mandate state is an alert and a P7 gate
  input; it gates and sizes nothing. A protection-status block follows (each protection, its value and when it last
  fired), and `/account` carries the same lines. Home shows them as the Against the market card and the Risk limits and Extra-risk features cards;
  `GET /scoreboard` serves them. The tunables are the new `scoreboard:` block in `config/examples/settings.yaml`.
  The old realised headline is relabelled "premium booked (assignments book zero)". Benchmark closes (SPY, QQQ, JEPI,
  JEPQ, XYLD, QYLD) come from a nightly research-worker job (`research.benchmarks`, `research.benchmark_hour_et`).
- **Gate canaries (Task 16).** Every session the EOD builds a synthetic opening for each control (S10, U_ew, S20, the
  per-name cap, the tech-linked group cap, the two stacking rules, the leveraged sleeve, the discretionary budget) and
  checks the pure validator refuses it with the right reason. A failing or unmeasured canary sends one main-chat alert
  (paper only) and shuts the P7 gate for 10 sessions. Canaries test the validators and today's config, not the wiring.
- **The activation ledger (Task 17).** The EOD message ends with one line (`Activation: ...`) listing controls
  present, pending, overdue, blocked by a stale daemon or unknown. `python -m scripts.activation show` lists them; the
  target dates live in `config/activation_ledger.yaml`. Every daemon records its start (process, pid, git head); one
  that started on code older than the checkout is `blocked_stale`, and until a daemon has restarted after the merge it
  reads `unknown`.
- **The unintended-position alarm (Task 20).** After each reconcile and at the EOD, a broker position that no book explains
  (a long option outside the hedge book, a short stock position, a short option larger than the wheel's, the
  spreads' and the hedge's shorts on that contract) is sent once a day per contract to the main chat. It changes nothing.

### After the merge: your checklist (Run 2 foundations)

The daemons do not hot-reload and your private configs are git-ignored, so none of this happens by itself.

1. **Private config** (every key has a code default matching the example; copying makes the values visible):
   `config/risk_limits.yaml` gets `envelope.s10_target2_pct`, `glide2_end_week`, `s20_limit_pct`,
   `discretionary_budget_points`, `escalation_pct` and `stacking.underwater_block_pct` / `underwater_atr`;
   `config/settings.yaml` gets `scoreboard:` and `research.benchmarks` / `benchmark_hour_et`; `config/news.yaml` gets
   `actuals_lookback_days`; `config/value.yaml` gets `ruleset_version: v5`, loses `rules.claude.clamp_multiple` and gains
   `claude.breaker.extreme_share_max` (§19 item 9). **A private `value.yaml` still on v4 will not start the value
   process on this code.**
2. **Mark the Run 2 boundary** with the procedure above if you have not (Section A is already on `main`).
3. **Restart:** `./ibkr restart` (trading service before the API: the API reads the new tables and `GET /scoreboard`).
4. **Watch ten sessions:** the EOD's scoreboard lines, the canary outcomes, the activation line and the P7 gate line.
   `python -m scripts.envelope gate` and `python -m scripts.activation show` read them.
5. **Run `python -m scripts.universe_report`** and edit `config/universe.yaml` by hand if you rule so (the report changes
   nothing); then `python -m scripts.capacity_report`, rule on `max_risk_units_per_ticker_pct` and `..._sector_pct`, and
   `python -m scripts.activation mark calibration_ruled --note "<ruling>"`.
6. **Browse `/trades/manual` once at desktop and phone width** before relying on it: the form has had lint and the design
   pre-flight but no browser review.

### Scripts

| Command | What it does |
|---|---|
| `python -m scripts.run_boundary show` | Every boundary (`run N <UTC instant> (ET date) NLV $X <note>`), then the glide record and the slow window's start. Reads only. |
| `python -m scripts.run_boundary mark --run N --at ISO --nlv X [--note TEXT] [--yes]` | Mark run N's start. Without `--yes` it prints the row and returns 1; with it, writes the row, prints it and sends a Telegram notice. A trailing `Z` means UTC. Run 1 may be marked after Run 2 (Mastermind B1; the order check is on both the run numbers and the instants). |
| `python -m scripts.activation show` | The activation ledger: each control, whether its live signal has been seen (present), is still due (pending), is late (overdue), cannot count because its daemon runs old code (blocked_stale) or cannot be checked (unknown), and the first day it was seen. Evaluating stores first-seen days; it changes nothing else. The EOD message ends with the one-line summary. |
| `python -m scripts.activation mark ITEM_ID --note TEXT` | Record a manual ledger item (the `max_risk_units_per_*` calibration ruling) as done. Any other item is refused: its signal is read from the database. |
| `python -m scripts.campaigns close-flat [--dry-run]` | Close every open campaign with no short option and no shares held (newest `portfolio_snapshots` row). Connects to nothing. |
| `python -m scripts.envelope reset-glide --yes [--allow-above-target]` and `rewindow-slow-breaker [--at ISO]` | The two re-anchors of step 6 (see §20's scripts table). |

## 22. The Mastermind knowledge layer (B1, 2026-11-25)

Mastermind B1 gives Claude's two existing calls, the candidate review and the roll review, a read-only **fact layer**,
makes the roll review structured with a tap-only close proposal, and builds the records that will let a person judge,
later, whether Claude should be trusted with more. **It grants Claude nothing new.** The reduce-only contract cut of
an auto-opened put is still its only say on size, and it applies only while that lever's rung reads R1 (below). Paper
only: nothing here changes live.

### The fact blocks

Five blocks of numbered, dated facts are built by Python from stored data and added to both prompts:

| Block | Ids | What it holds |
|---|---|---|
| BOOK | `BK1`... | Each short's live mark (the close, labelled, when there is no live mark), its N(d2) (not delta), the roll policy's own newest answer, per-name exposure, the account's -5% / +5% / -10% scenario losses, cushion, sleeve, drawdown and protections, the stop-outs of the last five days |
| MARKET STATE | `MK1`... | SPY and QQQ regime, VIX and VXN with their 1-year percentiles, sector-ETF relative strength, RV/IV, the Nasdaq-100 breadth oscillator, the newest SPY GEX map |
| EVENTS (45 DAYS) | `EV1`... | The macro calendar (now with retail sales), option expiries, each named company's earnings date with the IV30 implied move and the last reported moves, ex-dividend dates, any High-impact print overdue 30 minutes |
| NAMES | `NM1`... | Per name: IV rank, ATR14, the close against SMA50 and SMA200, up to three Python support levels, the 8-Ks of the last 30 days |
| TRACK RECORD | `TR1`... | The scoreboard, the system's own closed trades and a sizing line, per-name or per-class cells only at 10 or more closed trades, Run 1 as one labelled line |

They add at most 3,000 tokens to a candidate review and 2,000 to a roll review. Every block names its time and source,
and **a stale block shows no fact at all** (it prints `STALE since ...; not shown`): BOOK is fresh for 20 minutes in RTH (the monitor's 15-minute
snapshot plus jitter; a live short mark must be under 5 minutes old) and 18 hours outside it, the market picture for 6 hours, dossier prose for 3 weekdays, the daily blocks for 26 hours counted
in trading time. Claude cites fact ids; an id the call did not show is removed, and a sentence that holds a number no shown
fact carries is dropped before the card is built. The local Ollama reviewer gets no fact block.

### The config keys

Copy these from `config/examples/settings.yaml` into your private `config/settings.yaml` (every key has a code default
equal to the shipped value, so nothing breaks if you do not):

| Key | Ships | Meaning |
|---|---|---|
| `claude.facts.enabled` | `true` | `false` gives the prompts as they were before B1 (no fact blocks, no grounding; the stamp is still recorded) |
| `claude.facts.roll_mark_minutes` | `5` | How often the monitor records a watched short's live mark in RTH |
| `claude.facts.review_max_tokens` / `roll_max_tokens` | `3000` / `2000` | The most the fact blocks add to one candidate review / one roll review (characters / 4) |
| `claude.x1_max_per_day` | `3` | Claude's close or let-it-assign proposals shown on roll cards per ET day; the rest are recorded, not shown |
| `claude.rungs.apply_live` | `[]` | Levers allowed to apply in live (the `cut` lever reads `risk_limits.yaml -> claude_cut.apply_live` instead) |
| `claude.rungs.tail_demotion_usd` | `2500` | One applied decision losing more than this against the baseline demotes its lever to R0 at once |

### The X1 button on a roll card

When Claude's roll review disagrees with the roll policy and recommends closing, and the review is grounded, from the CLI
backend and inside the day's cap, the roll decision card ends with `Claude proposes: close now` and a **Close now (Claude)**
button. **It is a proposal, not an action.** Tapping it runs the existing close handler (a limit order through the normal close path); a tap on a short
that is no longer open sends nothing and records `not_open`, and one with no quote records `no_quote`. While a roll of that short is pending approval or working, a tap on either close button (Claude's or the plain Close now) sends nothing and says so (`roll_pending`): reject the roll first; the roll in turn will not send while a close of the same short is working. An auto-approved roll's card shows no Claude close button. When
Claude would rather let the short assign, the card says so and a tap on Reject keeps the short. Ignoring any of it is a valid
answer and is recorded too. With roll execution disabled the card says the buttons are off.

### Claude's rungs

A lever's rung is Claude's authority over one decision, stored in the database. `python -m scripts.claude_rungs show` prints
them: `cut` ships at R1 (the existing reduce-only cut; paper applies it, live records it), `select`, `exits` and `repair`
at R0 (record only); the Mastermind's `plan_cap` (§23) also ships at R0. **No rung moves up without the P7 gate open and a signed report.** Promotion needs (1) the P7 stabilisation
gate open, (2) an episode report that meets the pre-registered bars and that you have signed with `sign-off`, matching the
current prompt window, and (3) in live, the lever's `apply_live`. `promote` prints whatever blocks it and writes nothing while
anything does, even with `--yes`. **Demotion is free and automatic**: at a live restart without evidence, while a breaker
stands (risk-changing levers), and at the EOD when the pre-registered rules fire (the probability that Claude's effect is
below zero above 0.95 with at least 20 clusters, or one applied decision losing more than `tail_demotion_usd`). Each demotion
posts one notice. B1 expects to promote nothing.

### Reading an episode report

`python -m scripts.episode_report --lever cut` (or `exits`) builds the human-read report from `decision_episodes`, which
the EOD fills from Run 2's boundary on (an entry's contract count, a short's roll decision, a blocked lot, a repair proposal),
valuing every menu item under one fixed rule. The text file lists Claude's pick against the baseline, a matched placebo, a
dumb rule and always-skip, the bootstrap lower bound, the market legs covered and each bar. **`bars_met: false` is the
expected answer for a long time**: the bars are at least 100 scored episodes, a lower bound above 0 against every control,
the same sign under the expiry valuation, one prompt window and both a down and an up-or-calm market leg of at least 10
sessions. The pre-registration is `docs/runs/run-2/preregistration-mastermind-b1.md`; once the record window opens at the
merge restart, a change to it is a new version file. Reports are written under `data/episode_reports/` and packets under `data/claim_audits/`; both folders are git-ignored, so neither is ever committed.

### The weekly claim audit

B2 (the Mastermind brief) is written only after the blinded audit passes four weeks in a row. Each week:

1. `python -m scripts.claim_audit sample` draws two of the last week's reviews into blinded packets under `data/claim_audits/`
   (no model, backend or prompt shown; re-running the week prints the same packets). A drawn week is frozen, so the current (unfinished) ISO week is refused unless you pass `--allow-partial`.
2. Read each packet and judge its claims one by one against the facts it shows (or ask a Claude Code session to, by the
   packet's rubric). Fill the packet's `claims:` YAML list: a `claim`, the `fact_ids` checked, a `verdict` (`supported`,
   `hallucinated`, `overstated`, `understated`, `judgment` or `unverifiable`) and a `note`.
3. `python -m scripts.claim_audit record --sample ID --answers FILE.yaml --by NAME` for each packet, then
   `python -m scripts.claim_audit report`.

A week passes with at least 8 factual claims judged, none hallucinated and at most 10 percent overstated or understated.
`report` prints the run of consecutive passing weeks; a failed, unanswered or unsampled week breaks it. The audit is a
record for a human: it never feeds a gate.

### Scripts

| Command | What it does |
|---|---|
| `python -m scripts.episode_report --lever cut\|exits [--since D] [--until D] [--out-dir DIR]` | The decision-episode report above (`plan_cap`, `ease` and `repair` are §23's). Reads the trading DB; writes only its two files; promotes nothing. |
| `python -m scripts.record_episodes --day YYYY-MM-DD [--day ...]` | Records the decision episodes of the named ET days (the EOD's own function, `record_episodes`) and prints the count per day: the one-off backfill for a session the EOD never recorded, such as 10 and 11 Dec 2026 (week review MM-5). Idempotent on the episode key; nothing before run 2's boundary; writes only `decision_episodes` rows; no IBKR, no Telegram. |
| `python -m scripts.claude_rungs show\|promote\|demote\|sign-off` | Show, promote, demote and sign off Claude's rungs (`--lever`, `--to`, `--reason`, `--report`, `--by`; every write needs `--yes`). Promotion is refused while anything blocks it. |
| `python -m scripts.claim_audit sample\|record\|report` | The weekly blinded claim audit above. |
| `python -m scripts.run_boundary mark --run 1 ...` | Now accepts Run 1 after Run 2 (see §21). |

### After the merge: your checklist (B1)

1. `./ibkr restart` (the trading service before the API; the daemons do not hot-reload, and the record window opens at this restart).
2. Mark Run 1: `python -m scripts.run_boundary mark --run 1 --at 2026-06-22T20:00:00Z --nlv 787576 --note "Run 1 start" --yes`, then `show`.
3. Copy `claude.facts`, `claude.x1_max_per_day` and `claude.rungs` into your private `config/settings.yaml` and confirm `tail_demotion_usd`.
4. Read the pre-registration before the restart: after it, it is fixed.
5. Spot-check the retail-sales dates in `config/macro_calendar.yaml` against census.gov (and the BLS dates its header already owes).
6. One week later, `python -m scripts.claude_usage --since <restart date>`: expect a candidate review at 10.5K tokens of context or less and a roll review at 4.7K or less.
7. Weekly, the claim audit above. Whenever you are curious, never as a gate, the episode report.

## 23. The Mastermind (B2): the brief, record-only

The Mastermind is a second Claude call that runs outside the trading path. **After the close** it reads the same fact layer
as the reviews (§22) over the names you hold or may trade, plus Python's own lists of the day's blocked and trimmed lots and
open repair proposals, and writes **a plan for the next session**: one stance per name (`add`, `hold` with a number of new
lots, `no_adds` or `reduce`), the reasons, falsifiers (a Python level that would break the thesis), a few probability
questions (below) and notes to you. At **08:45 ET** a deterministic check (no model) asks whether anything overnight broke
the plan: a falsifier's level, a High-impact release that missed its consensus, an earnings date today, a gap of
`mastermind.gap_atr` ATR. If it flags a name, one **amendment** call rewrites that name's item. Between 09:30 and 15:00 ET a
regime change, a circuit breaker, an SPY or QQQ drop of `mastermind.index_shock_pct` percent or a held name's move of
`mastermind.name_move_atr` ATR can cause up to two more amendments (every move of an index's regime to a label not yet seen
as a move that day counts, the open's daily reclassification included), on a day that has a brief (without one there is nothing
to amend and no call is made). A plan never carries over: each is for one session.
Nothing the Mastermind writes is a number Claude typed into a gate: a falsifier is a level Python showed, a menu answer is a
letter Python offered, and a sentence with a number no shown fact carries is dropped. **It ships off** (`mastermind.enabled:
false`): with it off the launcher schedules nothing, the process exits at once and the trading process records no triggers.
**Part 2 adds a `hedge` answer** to the brief and the amendments: a letter of HP's menu (Claude's paper put budget, §20) and C1's stance
on the bridge. It is shown only with `hedge.hp.enabled`, and a letter reaches an order only as §20 describes.

### What it changes before you promote it

The plan reaches the trading path through one read-only window and one rung. **The `plan_cap` rung ships at R0**, so a plan's
cap on new cash-secured puts is only **recorded**: every auto-opened put gets a `plan_cap_records` row (what the plan allowed,
what the review allowed, what each would have cut), at queue time and again at send time. A brief changes no price and no gate.
In one sentence: `plan_cap` ships at R0, so the plan's own cap is recorded, never applied; the plan's stances are context in the reviewer's `=== PLAN ===` block, and the review's cut applies under the `cut` rung (R1 shipped, paper), so a stance can lower a CSP only through that cut.

The candidate reviewer is shown the plan as labelled prose (a `=== PLAN ===` block, whose header says only the reviewer's cut
can lower a size) in three scans out of four (`mastermind.holdout_pct` of scans, 25, are held out, so the record can say
whether the reviewer anchors on it; the local Ollama reviewer is shown none, and neither is `/scan TICKER`), and the EOD
records what each plan, blocked-lot and repair view would have done (the `plan`, `blocked` and `repair` episodes of §22).

**What promotion would take.** `plan_cap` is promoted only by your commands, under pre-registration `b2-v1`
(`docs/runs/run-2/preregistration-mastermind-b2.md`), and the plan then becomes a second input to the existing cut
(`min(Python's size, the review's cut, the plan's cap)`):

1. the P7 stabilisation gate open (§21);
2. `python -m scripts.episode_report --lever plan_cap` says `bars_met: true`: at least 100 scored plan episodes with a
   lower bound above 0 against every control (the §22 bars), **at least 60 sessions counted from the first brief**, the plan's
   cap below what the review alone allowed on **at least 10 puts over at least 5 days** where the review was absent or kept
   the full size, and **4 consecutive passing claim-audit weeks, the newest ended no more than 21 days before the report is
   built** (build it when you are about to sign). The holdout's two groups are printed as figures only; no bar reads them;
3. `python -m scripts.claude_rungs sign-off --lever plan_cap --report PATH --by NAME --yes`, then `promote --lever plan_cap --to R1 --reason TEXT --yes` (§22);
4. in live, `claude_cut.apply_live: true` (the one flag covers both inputs). The cut's other settings still apply
   (`apply_in_paper`, the daily breaker), and the `cut` rung must also read above R0.

Demotion is free and automatic, as for `cut`: the EOD applies the posterior and tail rules to the `plan` episodes. The
reports `--lever ease` (Claude's view on lots the system blocked or trimmed) and `--lever repair` (Claude's endorsement
of a repair proposal; a proposal stays tap-only at every level) are **records with no bar and can never promote**.

**The pause (only once promoted).** When the plan input applies to a lot, an intraday trigger on its name holds the lot back
for up to `mastermind.pause_minutes` (20) while an amendment is awaited; an amendment ends it at once. At R0 nothing pauses.
After the 20 minutes the lot is judged as before, the unamended cap included (inert at R0).

### Turning it on

1. **Only when `python -m scripts.claim_audit report` reads `consecutive passing weeks: 4 of 4`** (§22). The record that says
   whether to trust a Claude-written plan has to start from a reviewer whose claims have been checked.
2. Copy the `mastermind:` block from `config/examples/settings.yaml` into your private `config/settings.yaml` and set
   `enabled: true`. Every key has a code default equal to the shipped value.
3. **The model.** `mastermind.model` ships as the alias `opus`: when the alias moves to a newer model your record carries on
   in the same measurement window. **Set it to a full model id if you want a model update to start a new window.** The
   window is the model as configured, the effort, the prompt file and the fact blocks (so a change to any starts a new one;
   leave `holdout_pct`, `max_new_lots` and the cut's settings alone while the record runs).
4. `./ibkr restart` (trading service first). The launcher then logs `Mastermind on trading days (ET): brief 17:30, check
   08:45, ...`.

| Key (`mastermind:`) | Ships | Meaning |
|---|---|---|
| `enabled` | `false` | Off: nothing is scheduled and the process exits at once |
| `db_url` | `sqlite:///data/mastermind.db` | Its own SQLite file (never the trading database) |
| `brief_time` / `check_time` / `amend_deadline` | `17:30` / `08:45` / `09:20` | ET, on trading days: the post-close brief, the pre-open check, and the time after which a pre-open amendment is recorded `late` and not made |
| `intraday_from` / `intraday_until` / `trigger_poll_minutes` | `09:30` / `15:00` / `5` | The window in which the launcher polls for an intraday trigger, and how often |
| `model` / `effort` / `degrade_model` | `opus` / `high` / `""` | The model and effort of every call. `degrade_model` is one retry on a usage limit only (its answers are a window of their own); empty means none |
| `timeout_seconds` / `run_timeout_minutes` | `420` / `20` | One call's timeout; the launcher kills a run past the second |
| `fact_build_timeout_seconds` | `180` | How long the run may spend gathering the facts the call is shown (30 to 900). Past it the run is recorded `missing` with cause `facts_timeout` and nothing is sent, so a stuck read ends in minutes with a line in the log and not in the launcher's 20-minute kill |
| `brief_retries` / `amendments_per_day` / `intraday_amendments_per_day` | `1` / `3` / `2` | The call budget per plan day. A retry spends the budget; past it a run records `missing` (`budget`) and calls nothing |
| `usage_retry_minutes` / `usage_retry_until_et` | `30` / `08:30` | When Claude's usage limit stops the brief, the launcher tries it again every `usage_retry_minutes` (10 to 120) until `usage_retry_until_et` (ET, `HH:MM`) on the day the plan is for, so the limit's reset still leaves a plan before the open (each retry is told the session it is to plan, `--plan-day`, so one that starts after midnight ET still plans that day and not the next). Nothing is retried once a brief succeeds, and a brief that failed for any other reason gets only the one retry below |
| `pause_minutes` | `20` | The pause above (0 to 20) |
| `holdout_pct` | `25` | The share of scans whose reviewer is shown no plan |
| `max_new_lots` | `20` | The clamp on a `hold` item's number of new lots |
| `facts_max_tokens` / `prompt_max_tokens` | `16000` / `40000` | The fact blocks in the brief (0 shows none); a larger prompt is not sent |
| `gap_atr` / `name_move_atr` / `index_shock_pct` | `1.5` / `2.0` / `2.0` | The 08:45 gap and the intraday triggers |
| `probability_questions` | `5` | The guardrail's count per brief (0 to 10) |
| `workdir` | `~/.cache/ibkr-mastermind` | Where the headless calls run: it must be outside the repo (config load refuses a path inside it) |

### The schedule and the log

On a trading day the launcher spawns `python -m scripts.run_mastermind --kind brief` at or after 17:30 ET (the plan is for the
**next** session), `--kind check` at or after 08:45, and `--kind amend` every `trigger_poll_minutes` between 09:30 and 15:00
(an idle poll calls nothing and writes no row). At most one run is alive at a time. Each of the brief and the check is
spawned once a day (`data/mastermind_scheduler_state.json`, git-ignored): a restart does not fire it twice, and one missed
while the launcher was down runs when it starts (a check caught up after 09:20 records `late` and calls nothing). **A brief that
was killed (past `run_timeout_minutes`, for instance after the Mac slept) or that ended `missing` is run once more** the same plan
day, while the plan day's `check_time` is still ahead; a second failure is not retried (`brief_retry` in the same state file). **A brief that stopped on Claude's usage limit** (its run is `missing` with cause `usage_limit`) is run again every `usage_retry_minutes` until `usage_retry_until_et` on the plan day, apart from that one retry; the time of the last such retry is `brief_usage_retry` in the state file, so a restart does not retry early. Both retries start the brief with `--plan-day` (the session the first brief was for), so a retry after midnight ET still plans that session; only the scheduled brief plans "the next session after today". A run the
launcher killed is closed `missing` with cause `killed` by the next run, so `mm_runs` no longer shows it `running` for ever. Every run writes one log line for each phase it reaches (`start`, `facts built`, `prompt sent`, `reply`, `validated`, `stored`, `end`), each with the run id and its kind, so a run that hangs shows where it stopped. Tail the
runs with **`./ibkr logs mastermind`** (`logs/mastermind.log`). Never run `scripts.run_mastermind` by hand against the live
`data/mastermind.db`: the launcher owns its schedule.

### Reading it

* **The "Today's plan" card** on **More > What Claude knows** (`/more/claude`): the day's plan state and cause, each name's
  stance in words (`No new puts`, `Hold: up to 2 new lots`, `Add: recorded, no effect`), the 08:45 check's flags, the plan's
  availability counts and a 20-day strip of which sessions had a plan. It reads `GET /claude/plan`. The line under its title
  says what the plan can reach: the review of a new put may read it, and in paper that review can lower an automatic put's
  contracts, never raise them. The plan's own cap is only logged while its rung is R0.
  With the Mastermind off it says so and not "no plan".
* **One health line in the EOD message.** While `mastermind.enabled` is true the end-of-day Telegram message carries one line for the
  session it reports on (the brief written the evening before, that morning's 08:45 check and the day's amendments), for example
  `Mastermind: brief ok (late) · check ok · 1 amendment ($0.42) · 9 items · 0 removed`. A brief that landed at or after 07:00 ET on its
  plan day says `(late)`; a lost one names its cause (`brief missing (usage_limit)`); `record unreadable` means the Mastermind's
  database could not be read. "removed" counts the sentences, ids and notes the grounding check took out. With the Mastermind off the
  line is left out.
* **The reports.** `python -m scripts.episode_report --lever plan_cap|ease|repair` (§22; the file names the window and each
  bar). The pre-registration is fixed once the brief is turned on: a change is a new version file.
* **The weekly issues report and the refinement protocol.** The Mastermind is improved in scheduled steps, one release at most every
  4 weeks, each built only from queued issues and each opening one measurement window (`docs/runs/run-2/mastermind-refinement.md`:
  the weekly review, the issue sources, the release rule, what a release may never change, the release log and the issue queue;
  release 1 is the week-review Section D). Every Monday run `python -m scripts.mastermind_issues --week 2026-W52` (the ISO week that
  ended): it prints the week's failed or late runs with their causes, the items dropped by reason, the grounding removals, the 08:45
  check's flags per day with how many falsifiers fired, and cost and latency per day, then a candidate-issue list to copy into the queue.
  It opens `data/mastermind.db` only `mode=ro` and writes nothing; the claim audit's findings are read from its own report.
* **The probability guardrail.** `python -m scripts.probability_report [--since D]`: each brief asks a few exogenous questions
  ("does the name close at or above this level in five sessions"), stores Claude's probability beside the market's N(d2),
  Python settles each at its date's settled close, and the report prints Claude's Brier score against the market's, the
  skill, the resolution and a reliability table. **Claude is never shown the market's number, and the report feeds nothing**:
  it is cut at the Phase 4 ruling if no lever reads it.
* **The hedge capture funnel** (a diagnostic for the hedge's instrument gate). `python -m scripts.hedge_capture_report --funnel`
  prints, per hedge instrument, the stage the last quote capture reached and every count behind it (stored in
  `system_settings` as `hedge_capture_funnel`), so an empty menu names where it emptied.

### Scripts

| Command | What it does |
|---|---|
| `python -m scripts.run_mastermind --kind brief\|check\|amend` | The Mastermind's one-shot run. **Spawned by the launcher; never by hand on the live database.** No IBKR connection, no clientId; keeps its state in `data/mastermind.db` (its own trading-DB reads are `mode=ro`; the one write outside that file is the fundamentals-cache refresh); exits 0 at once when disabled. |
| `python -m scripts.probability_report [--since D]` | The guardrail's calibration report above. Reads `data/mastermind.db` read-only. |
| `python -m scripts.mastermind_issues --week YYYY-Www` | The weekly issues report above (week review Task 24). Prints one section per issue source and a candidate-issue list; reads `data/mastermind.db` `mode=ro` through `brief_view`, writes nothing. |
| `python -m scripts.episode_report --lever plan_cap\|ease\|repair` | The b2-v1 reports (see §22 for `cut` and `exits`). |
| `python -m scripts.hedge_capture_report --funnel` | The capture funnel per instrument; writes nothing. |
| `python -m scripts.start --no-mastermind` | The launcher without the Mastermind's scheduled runs. |

### After the merge: your checklist (B2 Part 1)

1. `./ibkr restart`, **trading processes first** so `init_db()` adds the new columns (`review_outcomes.plan_shown` and `plan_brief_id`,
   `claude_reviews.plan_key`) and tables (`plan_cap_records`, `mastermind_triggers`) before the API reads them. The reviewer's
   prompt and the fact context changed, so a new `cut` measurement window opens at this restart.
2. Copy the `mastermind:` block into your private `config/settings.yaml`; leave
   `enabled: false` until the audit reads 4 of 4.
3. Read `docs/runs/run-2/preregistration-mastermind-b2.md` before turning the brief on: after that it is fixed.
4. When you turn it on, pin `mastermind.model` to a full id if you want an update to start a new window, and watch
   `./ibkr logs mastermind` for the first brief's cost and latency (`python -m scripts.claude_usage`).

### After the merge: your checklist (B2 Part 2: HP and C1)

1. `./ibkr restart`, trading processes first, so `init_db()` adds the `hedge_hp_menus` and `hedge_hp_decisions` tables before the
   approval service runs the HP cycle and the capture builds a menu. **The brief's prompt changed** (it now shows HP's menu and
   asks for a `hedge` object), so a new `plan_cap` measurement window opens at the first brief after the restart (the b2-v1
   pre-registration, section 12): sessions recorded before it do not count toward the 60.
2. Copy the `hedge.hp:` block from `config/examples/risk_limits.yaml` into your private `config/risk_limits.yaml` and leave
   `enabled: false`. With it off no menu is built, the brief is not shown one and nothing is sent.
3. Turn HP on only as §20 ("Claude's paper put budget, HP") describes: the re-review of the menu against real captures first, then
   `enabled: true` and `python -m scripts.hp start --yes`. It sends nothing while the P7 gate is shut.

## 24. The weekly community ticker scan (optional)

Once a week it looks for names that might be worth adding to your universe, checks each with public
market data, asks Claude for a second opinion and writes a report. **It changes nothing**: no
config, no universe, no orders. You read the report and add names by hand. It holds no IBKR
connection. Claude is shown only tickers, counts and figures, never anyone's post.

Names reach it three ways:

1. **The market screen** (no sign-in, no forum). It starts from the S&P 500 snapshot
   (`config/value_evidence_universe.csv`) plus the funds and large names in
   `community.screen.extra_symbols`, leaves out names already yours, and drops on daily prices the
   ones that trade too little, swing too hard, have fallen too far or cost too much for the account.
   The rest take turns: `max_checks` (60) get the option check each run, last run's passes first,
   so the whole list is covered over several weeks. It runs only while the US market is open.
2. **Pages you save.** While reading a forum, select all, copy, then run **`./ibkr paste`**. It reads
   the clipboard, keeps only the tickers the page says are being sold (never its text), and says what
   it kept. The next weekly run checks them. Text can also be piped in.
3. **Forums that allow a script** (the table below). Without a sign-in they carry very little.

Names in `config/universe_archive.yaml` (ones you have ruled out) are left out of all three; the
report says how many were. A name you type with `--symbols` is still checked.

The put it prices is on the standard monthly expiry (third Friday) when one falls inside the
wheel's 7-28 day window, and is the tightest-spread of the three strikes nearest your target delta,
so a thin strike does not hide a name; the report's facts carry `strikes_checked` and `best_of_three`.

A run the launcher kills for passing `run_timeout_minutes` is started once more (the slot's retry is
kept in `data/community_scheduler_state.json`; a second kill is not retried). Each step writes an
INFO line to `logs/community.log`, and one lookup slower than `community.request_timeout_seconds`
(30) is read as unmeasured, so one stuck Yahoo call cannot stall the run.

### The current-universe review (W-14)

The report also holds a **"Current universe"** section: every `would_own` and `watchlist` name gets
**KEEP / WATCH / REMOVE** from one fixed rubric on a year of daily prices and the wheel's own records.
Any failing row is a REMOVE; every row holding is a KEEP; anything else, or any figure that could not
be read, is a WATCH. The rows: 1-year volatility (keep up to 60%, remove over 80%), worst fall from a
1-year high (50% / 65%), days with a move of 8% or more (8 / 20), size (market value of $50B or more,
or an unlevered fund; remove under $10B), profitability (operating cash flow above zero; remove when
operating and free cash flow are both negative), leverage (a leveraged fund must be one the
leveraged-entry rule governs), tradability (share of in-band strikes passing the liquidity rule in
the 14 days of the wheel's records kept; 20% to keep, 0% to remove, at least 50 rows or it is
unmeasured) and activity (share of the last 30 sessions it reached the risk gate; 10% to keep, never
to remove). The same six market rows gate a candidate's "passes the rubric, liquidity and IV/RV"
(formerly "ADD"): a WATCH row caps it at WATCH and a REMOVE row makes it too risky. **The rubric is
advisory**: the scan edits nothing. To keep a name the rubric would remove, list it in
`community.rubric.operator_keeps` (for example `[HOOD]`); the report then reads "REMOVE (kept by
operator)". The one line beside each name is written by code from the failing rows, so it cannot
disagree with the verdict. `community.universe_review: false` turns the section off; the keys are the
`community.rubric` block of `config/examples/settings.yaml`.

### What you get

* `data/community/reports/community-<day>.md`: names worth considering (with the list and sector tag
  they would go under), names where the code and Claude disagree, watch / skip / too risky, what the
  screen left out and why, how your own names look, which sources could not be read, and the figures
  behind each verdict.
* One short Telegram summary (`TELEGRAM_THREAD_COMMUNITY`, or the main chat when empty).

### Turn it on

1. Add the `community:` block from `config/examples/settings.yaml` to your private
   `config/settings.yaml` and set `enabled: true`.
2. No sign-in is needed. The ones below add forum talk.
3. Try it from half an hour after the US open: `python -m scripts.run_community --no-telegram`
   (a full run takes a few minutes).
4. `./ibkr restart`. It then runs every **Friday 12:30 ET, which is Saturday 01:30 in Singapore**
   (00:30 during US summer time). It runs then because free option prices exist only while the US
   market is open. If the Mac was off, it runs at the next open session; after `max_wait_days` it runs
   anyway, without the screen, and says the option prices are missing.

### Sources and access rules (checked 2026-12-08)

| Source | Needs | Notes |
|---|---|---|
| Reddit: r/thetagang, r/Optionswheel, r/CoveredCalls, r/options | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` from an app Reddit **already approved** | See "Reddit access" below. r/options is general, so only posts that say something is being sold count |
| Bluesky search | `BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD` | Free and open to anyone: in the Bluesky app, Settings > Privacy and security > App passwords |
| Elite Trader options forum (RSS) | nothing | A published feed; low volume |
| Mastodon hashtags (RSS) | nothing | Published feeds; very low volume and some spam |

**Not used, on purpose:** thetagang.com (no published feed or API), Trade2Win (its policy forbids
automated collection for AI summaries), Substack newsletters (terms forbid crawling), the
early-retirement.org forum (blocks automated clients), StockTwits (blocks anything that is not a
browser). The scan never imitates a browser or works around a block.

### Reddit access

Reddit blocked unauthenticated `.json` pages in May 2026 and ended RSS feeds in November 2026. Press
and developer reports say new Data API access requests stopped being accepted on 31 October 2026,
apps must be registered with Reddit by **12 January 2027**, and public API access ends in **March
2027**. So:

* If you already have an app (<https://www.reddit.com/prefs/apps> shows it), put its client ID (under
  the app's name) and secret in `.env`, and check Reddit's registration notice before 12 January 2027.
* If you do not, assume you cannot get one now. Read it yourself and save pages with `./ibkr paste`,
  or type in names: `python -m scripts.run_community --symbols HIMS,PLTR,SOFI`.

Check Reddit's own pages before relying on these dates; this was written from press reports.

### Reading it

* **Code says** is Python's rule-based verdict. A figure it could not measure never produces "add".
  The option-market, premium, earnings and size lines are your `risk_limits.yaml`; the rest are
  `community.checks`.
* **Claude says** is a second opinion from its own knowledge plus the figures. A reply that is not one
  of the four verdicts is ignored; a sentence with a number that is not in the data is removed.
* A forum name needs `min_people` (2) different people selling it before it is checked. Screened
  names, saved pages and typed names do not.
* A screened name that "passes" can be traded within your rules. That says nothing about whether the
  company is a good one to own. "Watch: options are cheap for how much it moves" is about today's
  prices, not about the company.
* Ticker reading is rule-based: lower-case names are missed, and some posts will be misread.

### The Weekly candidates page

The console shows the newest report at **Research, Weekly candidates** (also in More and in search). It is read-only:
it changes nothing, and "Add on Universe" is a link to the Universe page with the name typed into the add field, where
you still pick and confirm. Names are grouped Worth considering, Differs from Claude, Watch, Not a fit (skip and too
risky), Already on a list, and Too few people. Each card shows why it surfaced, Python's verdict, Claude's view
(a reason, or "n/a" with the status when Claude gave none) and the figures; "Every check" lists the rules.

What the top line says:

| State | Meaning | What to do |
|---|---|---|
| Names listed, "Ran Fri 11 Dec" | The newest report was read | Nothing |
| "Out of date" | The newest report is older than a week plus `community.max_wait_days` | Check `./ibkr logs community` |
| "Did not finish" | A run was started after the newest report and wrote none | Read the log; run by hand if wanted |
| "Never run" | No report file yet (or the check is off) | Set `community.enabled: true`, or run once by hand |
| "No weekly report could be read" | Report files exist but none opens as a report | Delete or re-run the damaged file |

### Commands

| Command | What it does |
|---|---|
| `python -m scripts.run_community` | One run, posting the summary |
| `./ibkr paste` | Save the tickers on the page you copied (same as `--paste`) |
| `python -m scripts.run_community --no-screen` | Forums, saved pages and typed names only |
| `python -m scripts.run_community --no-telegram` | Report only |
| `python -m scripts.run_community --no-claude` | No Claude call |
| `python -m scripts.run_community --symbols A,B` | Also check these tickers |
| `./ibkr logs community` | The scheduled runs' log |

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `./ibkr restart` prints `config error: …` and `restart refused: fix the config error above; nothing was stopped` | A private config file (for example `config/spreads.yaml` or `config/settings.yaml`) does not load: a mistyped key, a value out of range or an invalid YAML. Before 2026-12-22 `stop` raised on it, `start` was skipped and every service stayed stopped; now `restart` runs `python -m scripts.launchd check-config` first and stops nothing | Fix the file the error names (the examples in `config/examples/` show a working set), then `./ibkr restart` again. A mistyped feature block (regime, the premium trial) does not refuse: it prints `warning: <block>: <problem>` and the restart goes on. If `stop` itself reports a problem on a valid config, `restart` says so and starts anyway |
| An order row (an entry, a roll or a close) sits at `submitted` (or `partial`) with the detail `cancel not confirmed: …` and a Telegram line "cancel not confirmed", or with `exception after placement …` | Since 2026-12-15 an executor never records an order `cancelled` or `rejected` on ib_async's word alone: a refused price change also reads `Cancelled` while the order is still live (HIMS 2026-10-23). It cancelled the order, then asked IBKR's open orders, and the broker still listed it or could not be read (a Gateway flap). The row stays working on purpose, so it keeps blocking a second order on that contract | Look at the order in TWS / the Gateway. If it is still working, cancel it there; a fill that lands is recorded by the next fill-reconciliation pass (startup and every intraday cycle). From the next session the same pass asks IBKR again and settles the row once the broker no longer lists it (`not at broker (stale)`, or a `partial` keeps its fill with `the rest is not at the broker (stale)`). Do not queue the same contract again by hand while the row reads `submitted` |
| A daily-loss halt reads `Daily mark-to-market loss $X (...); measured from the YYYY-MM-DD snapshot, not the last session` | The position snapshot the daily leg measures from is older than the previous session: the EOD run did not finish on a day since (a killed run, a sleeping machine), so the "daily" change spans several sessions | Read the loss as a multi-session figure. `/resume` acknowledges it as usual. Find why the EOD run missed (`./ibkr logs`, the EOD message), and let the next run write today's snapshot |
| Weekly candidates page says "Out of date" or "Did not finish" | The Friday run did not start or stopped before it wrote its report | `./ibkr logs community`; run `python -m scripts.run_community` by hand |
| Community report has no screened names ("The market screen did not run") | It ran outside US market hours or in the first half hour (by hand, or a catch-up after `max_wait_days`), or Yahoo's price download failed (the note says which) | Run `python -m scripts.run_community` while the market is open |
| Community report says "Options could not be read for N screened names" | Yahoo limited or refused some option requests | Nothing to do: those names get another turn next run. If it is most of them every week, lower `community.screen.max_checks` or raise `request_pause_seconds` |
| `./ibkr paste` says no name being sold was found | The copied text names no ticker in a sentence about selling puts, covered calls or the wheel | Copy the part of the page with the trades, or type the names with `--symbols` |
| Config load fails with `ibkr.client_ids.X and ibkr.client_ids.Y share clientId N` (every service refuses to start) | The load-time uniqueness check added with the hedge's clientId 32: two processes were given the same IBKR client id in the private `config/settings.yaml` (typically `hedge: 32` was added while another name already used 32) | Give every entry under `ibkr.client_ids` its own number (the example `config/examples/settings.yaml` lists a working set, `hedge: 32` included), then `./ibkr restart` |
| Telegram says *"IV data alert: QQQ <date> flagged as implausible and excluded from IV rank…"*; or a symbol's IV rank or `/health` IV age stops moving | The EOD IV capture stored an observation the sanity check judged implausible (its ratio to ^VIX/^VXN, or its own 20-session median, was outside the band in `risk_limits.yaml → iv_sanity`). The row is kept but every reader skips it, so rank and staleness read from the last good row | Usually nothing: the next good observation resumes it. If a real regime change keeps getting flagged, widen the band in `iv_sanity` (restart the trading service). With no `^VIX`/`^VXN` history in `price_history`, index ETFs are never flagged: run `python -m scripts.backfill_prices` |
| The logs show `usage limit reached — not retrying` / `You've hit your session limit`, and reviews, news cards or summaries come from the local model | The Claude plan's 5-hour (or weekly) limit was reached. The call is not retried; Ollama answers instead | Wait for the reset time in the message. `python -m scripts.claude_usage` shows which call kinds spend the most; the slim call (`claude.slim_context`) and Haiku routing (`claude.review_model`, `news.llm.model`) are what keep this rare |
| Roll / delta-drift / assignment-risk info alerts carry no Claude paragraph | By design since 2026-10-15: `claude.review_info_alerts` is false (they carry no buttons; the roll decision card still gets a review) | Set `claude.review_info_alerts: true` to restore the paragraph at ~1K tokens a call |
| `claude usage:` lines are missing from the logs, or per-call context is ~40K tokens again | The daemons are running pre-2026-10-15 code, or `claude.slim_context` is false, or `claude.workdir` was pointed somewhere that has a `CLAUDE.md` above it | Restart `./ibkr`; check `claude.slim_context`; keep `claude.workdir` outside the repo (config load refuses a path inside it) |
| A roll card says **Let it assign**, **Let it be called away** or **Hold** instead of proposing a roll | The roll policy found no roll within its limits; the card's last lines name the reason and the skipped targets (e.g. `net below floor ×4` — no strike paid the $0.05 credit floor; `earnings before expiry`; `roll limit reached` — the chain was already rolled once) | Working as designed. To change the outcome edit `config/settings.yaml → roll:` (e.g. `new_leg.min_net_credit`, `limits.max_rolls_per_chain`) and restart the monitor. `python -m scripts.roll_backtest` shows how the alternatives have played out historically |
| No roll card at all for a short that is in the money | It is more than `roll.trigger.evaluate_within_dte` (10) days from expiry with time value left, it is before 09:45 ET or outside RTH, or it was checked less than 30 minutes ago | Wait for the next check, or use `/options` → Propose a roll to ask now |
| Scans complete but propose no CSP/CC; logs show `data-feed outage suspected for X: none of N call quotes had a live bid/ask` for liquid names (NVDA, META) during market hours, and most rejections are `illiquid_no_quote` | The per-batch quote wait is shorter than the time IBKR takes to fill a 40-line batch (fixed 2026-10-09: it was a hard 2 s; real-time quotes land at ~2.5-3 s) | Raise `market_data.chain_quote_ceiling_seconds` (default 8; ib_async's 45-requests/s send throttle alone delays a later batch's ticks by ~2 s) in `config/settings.yaml`. Complete batches return early, so it mainly costs time on batches that never fill; `chain_quote_settle_seconds` (2.5) bounds those. Watch for `chain-fetch budget ... exhausted` |
| `claude: CLI not found` in the logs (trade reviews and news explanations fall back or go missing) though `claude` works in your terminal | The launchd supervisor's `PATH` has no `~/.local/bin` | Set `claude.cli_command` to the absolute path from `which claude` |
| The scan thread shows `⏸ Scan skipped · HH:MM — execution halted: …` every cycle, or the watchdog alerts `halt: execution halted by the circuit breaker` | A circuit breaker tripped (daily mark-to-market loss or drawdown from the high-water mark) and the halt is persisted | Check the reason against the account; if it is real, decide before resuming. Send `/resume` to re-enable new entries: it acknowledges the current loss, and the breaker halts again only after a further full threshold of loss (or on the next ET day) — if `/resume` appears to do nothing, check the loss has not grown by that step. Profit-take, loss exits and queued rolls keep running while halted. After a merge or branch switch, restart the daemons (`./ibkr restart`): they do not hot-reload |
| Every intraday cycle logs `Intraday loop: execution halted — skipping new-entry scan` after a `Circuit breaker tripped — Drawdown $… from the 3-session high` that does not match the account | A high-water mark recorded in the account's base currency (SGD) compared against USD net liq (fixed 2026-10-13: the mark is kept under `nlv_high_water_mark_usd` and re-seeds from USD) | Restart `approval_service` on the fix, then send `/resume`. the level comes from `portfolio_snapshots` now (the old `nlv_high_water_mark*` rows are unused) |
| Spreads: GEX maps post, but entry checks produce no candidate and no trade; the day card's status line says `… side armed, no trade — …` | No strike past the action-zone boundary clears both `selection.short_delta_max` and the `selection.min_credit_pct_of_width` floor. The message names the boundary, the nearest strike and its credit | Working as designed for the current tunables. Loosening `min_credit_pct_of_width`, `short_delta_max`, `em_multiple` or `wall_buffer_pct` in `config/spreads.yaml` changes it; compare with `python -m scripts.spreads_backtest` first. Every check's reason is in `logs/spreads.log` |
| `/campaigns` or the portfolio page shows an adjusted cost basis far below IBKR's average cost on a multi-contract assignment (e.g. MARA 8.30 vs 11.64) | The basis was written before 2026-10-13 by a formula that divided premium by 100 instead of by the shares assigned | Restart the services: `init_db()` repairs it and logs `adjusted cost basis repaired …`. A row whose assigned leg can't be found is left as is and the gate falls back to IBKR's average cost |
| Spreads candidates always rejected with `account_unknown` | The account's base currency is not USD and the service could not find a USD exchange rate in the account stream | Fixed 2026-10-09 (it now also reads `$LEDGER-ExchangeRate`). If it recurs, check `ib.accountValues()` for the tag your account sends |
| News: a scheduled US release (CPI, UoM…) posts long after the print | Fixed 2026-10-09: the econ-actuals loop could sleep its full `econ_poll_minutes` past a release's fast window | If it recurs, check `./ibkr logs news` around the release for the `econ_actuals` loop and `GET /news/status` |
| `/regime` says "No regime state yet" or "no market data yet: assumed normal" | The first scan has not run, or yfinance returned nothing for SPY, QQQ, ^VIX or ^VIX3M (with no regime recorded yet it reads normal and says so; with one recorded the last known regime stays and the stale inputs are named: a data gap never makes it calmer) | Wait for the next scan; `/regime` refreshes it. If it persists, check the data provider (`logs/system-approval.log`) |
| Puts are suddenly smaller or rejected with `regime_budget`, `regime_ceiling`, `leveraged_ceiling`, `regime_daily_limit`, `scale_in_zone_not_reached` or `loss_exit_cooldown` | The market regime, the leveraged-ETF ceiling or the scale-in ladder is working as designed | `/regime` for the regime and the limits; `/regime off` suspends the regime limits for the day (not the leveraged ceiling or the same-day loss-exit block); `python -m scripts.sizing_report` for what the limits cost |
| Every put is rejected with `escalation_csp_stop`, and repair proposals are posted every evening marked "Must answer" | The account is at least `envelope.escalation_pct` (15%) under its slow-window high, flows-adjusted (P5 (b)): no new put opens unless S10 is at or under L(t) | Working as designed. Answer each repair proposal (Approve, Reject, or `/hold <id> <reason>`); the stop lifts when the drawdown is back under 15% or S10 is at or under L(t). Paper only; a withdrawal is netted out, not read as a loss |
| A Telegram message "⚠ Position the books do not explain: ..." | The position audit (P8) found a broker position no book accounts for: a long option outside the hedge book, a short stock position, or a short option larger than the wheel's open shorts plus the spreads and hedge books' on that contract (the Oct 23 HIMS duplicate-order case) | Open TWS and look at the position. The audit changed nothing and sends each incident once per day per contract until it is resolved; fix it by hand (close the stray leg) and it stops. If it is a leg the system opened, check `logs/approval.log` for an `Error 103` or a recovered fill |
| An order is refused at send time with *"the bid-ask spread widened past the send-time cap between approval and order time"* (`live_spread_wide`) | The fresh quote at send time was wider than `live_execution.max_live_spread_pct` (10% of mid; `other_max_live_spread_pct`, 15%, for a name not on `liquidity.tight_symbols`) although the card passed its scan-time cap: the market thinned between approval and order (common right at the open). The order is rejected, nothing is sent | Usually nothing: the next scan offers the contract again if it is still liquid. To allow wider markets raise `live_execution.max_live_spread_pct` (0 turns the check off), then restart the trading service. A put refused with *"IBKR-sourced greeks were required at order time and unavailable"* had no IBKR delta on the fresh quote; `live_execution.require_ibkr_delta_at_send: false` restores the paper fallback |
| Telegram says *"New cash-secured puts and covered calls are on hold. The market-regime settings in config/risk_limits.yaml are invalid (…)"* (at start-up, or once a day from the order poll) | A typed block (`regime:`, `leveraged_sizing:`, `cc_timing:` or `claude_cut:`) has a mistyped key or a bad value, or a strategy's `delta_min` was raised to the cap of a guard (`regime.bottoming.signal_delta_max` or `cc_timing.breakout.delta_max`), so no put or call can be sent without its limits | Fix the key or value (the alert names the block), compare with `config/examples/risk_limits.yaml`, and restart the trading service. Meanwhile queued rolls still go, and profit-takes and loss exits are not affected; queued puts and calls wait and expire at their TTL |
| The What Claude knows page shows "no news service" or empty sections | The news service has not run since the restart, `data/news.db` has no picture or dossier tables yet, or the API started before them | Restart in the §18 order and wait one refresh; the regime and the limits show either way |
| A review card lost a sentence, or a roll review's evidence list is shorter than the model wrote | Grounding removed a number the prompt did not show (or a fact id the call never showed): Claude's training-time figures never reach a card (Mastermind B1, §22) | Working as designed. The count is on the call's `review_outcomes` row (`ungrounded`, `invalid_ids`) and the web page `/more/claude`; a call whose context was stale shows `STALE since ...; not shown` for that block and cites nothing from it |
| No plan on the "Today's plan" card for a session (the card says why, or "no plan, no brief was run") | The Mastermind is off (`mastermind.enabled: false`; the card says "The Mastermind is off"), the launcher was started with `--no-mastermind` or was down at 17:30 and has not caught up, or the brief produced nothing: a timeout, a CLI error, an unreadable reply, an over-long prompt, a spent call budget or a usage limit | `./ibkr logs mastermind` for the run. Every run is a row in `data/mastermind.db` (`mm_runs`: its status and `cause`; read it with `sqlite3 -readonly data/mastermind.db "select kind, day, status, cause, detail from mm_runs order by id desc limit 10"`). The trading system ran as it would without a plan; nothing to fix unless a cause repeats. A `timeout` or `oversize` repeating means `mastermind.timeout_seconds` or `prompt_max_tokens` (and the facts' size) needs a look |
| `mm_runs` shows a run stuck at `running`, or the launcher logged `mastermind exceeded 20 min - killed` | The run was killed (by the launcher's `run_timeout_minutes`, a restart or a crash) before it recorded its end. It reads as a missing day (cause `no_plan`) and its in-flight call is not counted against the budget | Nothing to repair. A killed or `missing` brief is run once more the same plan day while the check time is still ahead (R-12); the check's slot is used once, and the next scheduled run is independent. The next run closes a `running` row older than `run_timeout_minutes` as `missing`/`killed` |
| `claim_audit report` says fewer than 4 weeks and the `plan_cap` report shows `claim_audit_4_recent_weeks: false` although you passed 4 weeks | The 4 passing weeks must be in a row, ending at the newest answered week, and the newest must have ended no more than 21 days before the report is built | Sample and answer the latest week (§22), then build the report again |
| `scripts.claude_rungs promote --lever plan_cap` is refused | The P7 gate reads shut (it always does in a live process), the report is not the `plan_cap` report under `b2-v1`, its window is not the current one (a prompt, model, effort or fact-block change since), it says `bars_met: false`, or in live `claude_cut.apply_live` is false | The refusal prints each blocker and writes nothing. Promotion is never forced |
| HP (Claude's paper put budget) names a letter but nothing is sent; `python -m scripts.hp show` says record-only or the P7 gate is shut | By design: HP sends only while it is started (`scripts.hp start --yes`), not record-only, `hedge.hp.enabled` is true, it is paper and the P7 gate is open. The decision is stored `shadow` with the gate's reasons | Read `python -m scripts.hp show` and `python -m scripts.envelope gate`. A breaker trip is cleared only by `python -m scripts.hp reset --yes` |
| `hedge_capture_report --funnel` shows `no funnel stored yet` for an instrument | No capture has run since this build, or the instrument's last capture raised before it had counted anything (no expiry in the window, nothing wanted): then the older funnel stays and the capture's own error line is the cause | Wait for the next capture session; `./ibkr logs approval` has the error |
| No posts in the News topic | The news service is not running, `TELEGRAM_THREAD_NEWS` is wrong, or every source is failing | `./ibkr logs news`; `GET /news/status` (heartbeat age, last successful poll per source); `python -m scripts.news_probe`. With `TELEGRAM_BOT_TOKEN`/`CHAT_ID` unset the service still stores posts (the web `/news` page shows them) but sends nothing |
| News cards end with *"🧠 off (daily cap)"* | `news.llm.max_calls_per_day` (40) is used up for the ET day | Raise it in `config/news.yaml`, or accept deterministic cards until midnight ET. *"🧠 unavailable"* instead means both LLM backends failed or returned invalid JSON twice |
| A macro card keeps *"📈 reaction pending (data delayed)"* | yfinance futures/intraday bars lag ~10 minutes; after `reaction.max_wait_min` (35) the card is finished with whatever bars exist | Raise `reaction.max_wait_min` if it happens on most releases |
| Macro prints never arrive although the calendar shows the release | The Nasdaq calendar refuses the request (`./ibkr logs news` shows `nasdaq: no data from the economicevents calendar ... HTTP 403`, at most once an hour), or its date key moved (actuals found under the wrong day). From 2026-11-10 to 2026-12-03 it answered 403 to Python's HTTP clients; it is asked with `curl` since | `python -m scripts.news_probe`; for a moved date key set `sources.nasdaq_econ_date_offset_days` to the inferred value. Check `curl` is on the PATH. Since 2026-12-30 Yahoo's calendar fills in when Nasdaq refuses, so a refusal alone no longer leaves a print blank; the FOMC rate, JOLTS, the GDP price index, the flash PMIs and the ECI have no Yahoo mapping and still need Nasdaq. Releases older than `actuals_lookback_days` (14) are not asked for again |
| The watchdog alerts `econ_actuals: N High-impact release(s) over 3h old with no actual ... the actuals source last answered ...` | The news service has had no data from the actuals calendar since before the release (a refusal, a changed endpoint, or the service not running) | `./ibkr logs news` for the `nasdaq:` warning, then `python -m scripts.news_probe`. It repeats at most once a day until an answer arrives or the release leaves the 14-day look-back |
| `/news NVDA` replies "Building…" but no brief ever lands | The news service is off or `enabled: false` (the request waits in `news_requests` until it starts) | Start it (`./ibkr restart`, check `./ibkr logs news`); the queued request runs on start |
| Day card's GEX map line says *"⚠️ failing since HH:MM ET · no chain or index price"* (until 2026-11-05 this was a separate post) | Usually transient. Until 2026-10-21 the map gave up on a fresh SPX subscription's first answer (the prior close, before the last print) and on a dormant Gateway data farm (`usfarm.nj` sleeps ~2 min after its last use; the wake takes ~3 s), so the ~10:31 ET refresh failed on most days. The chain build now waits for the last print and subscribes a second time. If it still recurs: no Cboe index-data subscription for SPX, or the Gateway lost its data farm | `grep "no SPX index price" logs/spreads.log`; a map built within ~5 minutes means transient. Otherwise check Client Portal → Settings → Market Data Subscriptions, then run `python -m scripts.healthcheck` |
| Shadow mode records no spreads for days | Expected on quiet days: the move trigger sells only after a move of at least half the day's expected move has stalled | Check that the SPY session stats arrive (`python -m scripts.healthcheck`), and run `python -m scripts.spreads_backtest ... --trigger always` to see what the original every-check rule would have done |
| Spreads thread says *"entries blocked — broker and spreads.db disagree"* | A paper spread was closed or changed outside the system, a fill was missed during a Gateway restart, or an opening order is still working at IBKR | Compare the TWS positions and open orders with `data/spreads.db → spread_positions`. Settle a spread the broker no longer holds with `python -m scripts.spreads_resolve`, or close a stray position by hand. The service re-checks every 30 s and unblocks entries by itself once they agree |
| Spreads thread says *"IB Gateway is disconnected with N spread(s) open"*, or *"URGENT … past the time stop"* | The Gateway (or its connection) is down while spreads are open, so exits are paused | Restore the Gateway. Past the time stop, close the SPY spreads by hand in TWS before the bell: SPY settles in shares |
| Spreads thread says a fill *"… check_fill:positive_sign"* (or `negative_sign` / `off_ladder`) | IBKR reported the combo's average fill price with an unexpected sign or outside the ladder | The magnitude was recorded. Compare it with the fill in TWS and fix the row with `scripts.spreads_resolve` if needed; report it: the sign convention was verified on paper on 2026-10-08, so a surprise means IBKR changed something |
| Config load fails with *"… exceeds market_data.max_concurrent_lines"* | With `spreads.enabled: true`, the wheel's scan batch, the spreads lines and the monitor's reserved lines together exceed the configured market-data cap | Lower `spreads.max_market_data_lines` or `market_data.chain_batch_size`, or raise `market_data.max_concurrent_lines` if your login really has the headroom |
| Config load fails with *"spreads.book_underlyings [...] also appear in config/universe.yaml"* | SPY, XSP or SPX is in the wheel universe (the committed example used to list SPY). They are reserved for the daily credit-spread book | Remove it from `config/universe.yaml`: the two books may never share an underlying |
| Every approved order fails at once with *"Live re-validation failed: delta drifted outside target band … live mid collapsed well below the approved premium"* | Before 2026-09-30, repeat scans read a re-subscribed contract's **cached** ib_async ticker, so candidates were priced from quotes 15–30 min old and the send-time re-gate (correctly) rejected them against a fresh quote | Fixed by `req_fresh_mkt_data` — restart the daemons (`./ibkr restart`) to pick it up. The failure message now shows *live mid vs approved* and *live Δ vs approved*: a small gap is a genuine market move (expected — the gate is working); a large, systematic gap on every order means stale data again |
| `ConnectionRefusedError` on healthcheck | IB Gateway not running, API not enabled, or wrong port | Start IB Gateway and check API settings (Step 4). Confirm `config/settings.yaml → ibkr.paper_port` matches the Socket port set in Gateway (default `4002`). |
| `clientId already in use` | Another process using the same IBKR client ID | Check `config/settings.yaml` for the `client_ids` map; each process needs a unique ID |
| No Telegram messages | Wrong `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, or one of the `TELEGRAM_THREAD_*` vars | Re-check `.env`; confirm values by visiting `https://api.telegram.org/bot<YOUR_TOKEN>/getMe` (validates the token) and re-running steps 3–5 for the chat/thread IDs. With the approval service running, send `/health` to confirm round-trip messaging. |
| Messages arrive in wrong topic | `TELEGRAM_THREAD_SCAN` / `_CSP` / `_CC` / `_BUY` / `_ACCOUNT` missing or incorrect | Re-check the `message_thread_id` from `getUpdates` for a message sent in the correct topic, and set the matching `TELEGRAM_THREAD_*` variable. |
| Approval button presses do nothing | Approval service not running | Start `python -m scripts.run_approval_service` |
| Zero candidates every scan | Liquidity gates too strict, or no positions/universe configured | Check `config/risk_limits.yaml` thresholds and `config/universe.yaml` |
| `/scan` progress message shows "Scan failed" with a ❌ stage | A critical stage (account fetch or scoring) threw an unexpected exception | Check the approval service logs for the full traceback; restart TWS/Gateway if the account stage fails |
| `/scan` progress freezes on one symbol (e.g. "32/46 — SOFI") and never advances | That symbol's option-chain fetch hung waiting on an IBKR response that never arrived (pacing violation, error 10197 competing-session lockout, or a stuck `qualifyContractsAsync`) | Wait up to `market_data.symbol_timeout_seconds` (default 150s) — the scan logs `option chain for SOFI exceeded symbol_timeout_seconds=... — skipping this symbol` and continues with the remaining symbols. If it still never recovers, the process itself has hung; restart it. |
| Every symbol from one point on times out (`option chain for X exceeded symbol_timeout_seconds`), and the logs show an `Error 200, No security definition has been found` storm just before it | A high-IV name built a several-hundred-contract qualification burst of mostly-nonexistent weekly strikes, tripping an IBKR pacing lockout that wedged the session (the 2026-06-22 SMH stall). This is now guarded: `market_data.max_strikes_per_symbol` caps the strike count, qualification is chunked/paced/timeout-bounded, and `drain_market_data_lines` reclaims leaked lines after each failed symbol | If you still hit it, lower `market_data.max_strikes_per_symbol` (default 80) or `qualify_timeout_seconds`, and restart the process to clear any session-level pacing lockout |
| `/scan` progress reaches "Sending results" but nothing arrives | The follow-up message threw an unhandled exception (e.g. malformed MarkdownV2) | Check `logs/approval.log` for `telegram.error.BadRequest` around the scan's completion time; the scan itself likely succeeded — check `scan complete — run_id=... CC=... CSP=... buy=...` in the same log |
| `/scan TICKER` freezes at "🔍 Scanning NVDA…" and never shows a result, but `logs/approval.log` shows `ticker_scan complete — NVDA CC=… CSP=… buy=…` | The single-ticker result card failed to render as MarkdownV2 (Telegram `BadRequest: Can't parse entities`) and the edit error was swallowed. **Fixed (2026-06-24):** the honest-sources footer now escapes its parentheses (`(parity)`/`(fallback)`), and `_ticker_edit_msg` logs the failure at `WARNING` instead of `debug` so a future render bug is visible | On an unpatched build, look for `ticker_scan: failed to edit message` (now WARNING) and a `telegram.error.BadRequest` in `logs/approval.log`; the scan succeeded, only the message render failed |
| After stopping and restarting `scripts.start`, `/status` says "IBKR connection unavailable", `🔁 0 intraday scans run` even minutes later, and `logs/system-approval.log` shows `Error 326 client id is already in use` → `Peer closed connection` → `Could not connect IBKR scan connection` right after startup | A prior `run_approval_service` didn't actually exit when stopped — `_stop_all` used to `SIGTERM` + immediately `sys.exit(0)` with no check that the child died, so a hung shutdown left an orphan still holding clientIds 14/15 and still polling Telegram (`telegram.error.Conflict: terminated by other getUpdates request`). The new process's *one-shot* startup connect then lost the clientId race, exhausted its bounded retries, and — unlike the persistent post-connect `AutoReconnect` — never retries again for the rest of that process's life, so `/status`/`/scan`/`/positions`/`/account` and the intraday loop's `ib_scan.isConnected()` guard stay dark until you restart. **Fixed (2026-08-27):** see "Clean stop, guaranteed" above — shutdown now force-kills stragglers and startup kills any it still finds | On a patched build this shouldn't happen; if it still does, `ps aux \| grep scripts.run_approval_service` for more than one PID and kill the extra one, then restart `python -m scripts.start` |
| Web status shows "IBKR connection" disconnected after Gateway was stopped or restarted (`logs/system-approval.log`: `reconnect failed after 20 attempts — now watching 127.0.0.1:4002`) | Gateway was down — or sitting at its login/2FA screen — longer than the ~16-minute fast-retry window. The daemons then drop to **watch mode**: every 60s they probe the Gateway API port (a bare TCP connect, no clientId) and reconnect on their own once it answers, so no process restart is needed. For unattended nightly restarts, still set up §4 "Automating Gateway login with IBC" so Gateway logs itself back in | Start Gateway and finish logging in; the daemons reconnect within ~60s. If they don't, check the port is listening (`lsof -nP -iTCP:4002 -sTCP:LISTEN`). Since 2026-12-30 a daemon started *while Gateway was already down* waits the same way and connects by itself; before, it needed a second restart |
| The 15-min intraday scan never fires after a restart — `logs/system-approval.log` shows `Approval service running` but no `Intraday loop started`, and the startup happened during a TWS connectivity drop (`Error 1100`) | The approval service started against a half-dead TWS socket (handshake succeeded, but data requests time out). Startup fill-reconciliation called `reqExecutions`, which hung waiting for an event that never arrived, blocking the intraday-scan task from being created. **Fixed (2026-06-23):** `reqExecutions` is now timeout-bounded and the scan loop is armed before startup reconciliation | If you see this on an unpatched build, restart `python -m scripts.start` once TWS connectivity is restored. After the fix it self-recovers (the reconcile pass is skipped and logged) |
| After a restart, `/account` / `/status` / `/scan` / `/positions` say "IBKR account unavailable", and the logs show `Error 326` ("client id is already in use") → `Peer closed connection. clientId 15 already in use?` → `Could not connect IBKR scan connection` | The restart was fast enough that IB Gateway still held the previous session's clientId when the new scan connection tried to grab it. **Fixed (2026-06-24):** `connect_with_retry` retries with backoff so Gateway can release the id, and the launcher waits `STARTUP_GRACE_SECONDS` before starting daemons | Self-recovers within the retry window. If it persists, wait 30–60s before restarting, or restart IB Gateway to clear the stuck clientId. Exec (orders) and monitor connect on their own client IDs, so order execution is unaffected |
| A 🛑 *Scan blocked* message arrives on Telegram, every symbol in the prior cycle timed out (`option chain for X exceeded symbol_timeout_seconds`), and the logs show `Error 1100` flapping beforehand | The scan socket went **half-dead** mid-session — `isConnected()` still reports connected (TCP handshake up) but TWS has lost its IBKR data farm, so every chain request times out. Left unguarded, one cycle grinds for ~2h and blocks every later 15-min cycle. **Fixed (2026-06-24):** a pre-scan `probe_market_data_health` snapshot and a consecutive-timeout circuit breaker detect the dead farm, notify you with the exact reason, and force a reconnect. **Extended (2026-08-28):** the message now also names which symbols never got reached this run and confirms they're queued for the next cycle (`pending_retry_symbols`) — see `How the scan works.md` §4, "The retry queue". **Diagnosis (2026-09-09):** the block message now carries the probe's *root-cause classification* — from the IBKR error codes observed during the probe window — instead of the old hardcoded "Error 1100" label, which mislabelled a real `Error 10197` competing-session block on 2026-09-08. Read the diagnosis line before acting: `10197` means another login on the same IBKR account holds the live-data entitlement (IBKR Mobile, second TWS/Gateway, Client Portal web) and a reconnect will NOT fix it — close the other session, or register a second username for the bot (IBKR supports this for exactly this case). `1100` means Gateway lost its upstream link (the forced reconnect usually recovers it). `354`/`10089`–`10091` mean no market-data subscription for the probe symbol. `1101`/`1102` mean the link is flapping (wait one cycle) | Follow the action hint in the message. For 1100/generic: self-recovers — the cycle is skipped, `ib_scan.disconnect()` triggers `AutoReconnect`, and the queued symbols are forced through the gate on the next 15-min cycle regardless of whether they've moved, so nothing is silently stranded. If blocks persist, restart `python -m scripts.start` once TWS shows all data farms connected. For 10197: close the other logged-in session; a reconnect won't help, and the Gateway stays stuck until it logs in again — under IBC the loop restarts it automatically (`gateway_recovery`, see the 10197 row below), otherwise restart Gateway by hand. Tune `market_data.health_probe_timeout_seconds` / `max_consecutive_chain_timeouts` if needed |
| A 🛑 *Scan blocked* message says *IBKR stopped answering mid-scan* | IB Gateway is up and its farms read OK, but lookups get no reply (2026-12-24: it lasted hours, and only a restart cleared it) | Nothing on the first one. A second in a row restarts Gateway by itself (same `gateway_recovery` cap and cooldown as Error 10197) unless an order may be working; the message then says so, and `./ibkr restart` is the manual fix |
| *N of M option chains were not fetched* | Most of a cycle's chain fetches failed, so an empty screen says nothing about candidates | A name whose fetch timed out or errored is retried on the next cycle, up to `market_data.max_fetch_retries_per_day` (3) a day. If it repeats, read `./ibkr logs approval` |
| `power: the Mac is on battery` | The watchdog's once-a-day warning: a Mac on battery sleeps, and a sleeping Mac misses the report and the brief | Plug it in and keep the lid open |
| The scan thread is silent for the full ~15–25 min of a full sweep or multi-symbol retry, with no sense of progress until results (or a block) finally arrive | Before 2026-08-28 the intraday loop ran `run_scan` with no progress callbacks — the `_Tracker` progress-bar renderer already existed for manual `/scan` but was never wired up for the 15-min loop. **Fixed:** `_run_intraday_scan` now sends its own live-updating "🔍 Scanning…" message (progress bar + current symbol, e.g. `⚙️ Option chain — SOFI (31/46)`) before every spawned cycle, edited in place (throttled to ~1 edit/2s) as the scan progresses, same renderer `/scan` uses | Nothing to do — the message appears automatically on every spawned cycle (including quick 1–2 symbol ones, which just flash through 0%→100%) |
| `/status` is sent during a half-dead-socket episode (see the 🛑 *Scan blocked* row above) and never gets any reply at all — not even an error | `isConnected()` only reflects the TCP/exec-socket handshake, which stays up through the half-dead-socket state, so `handle_status_command` took the "IBKR connected" branch and awaited `get_account_snapshot_async` (`accountSummaryAsync`) with no timeout — it hung forever waiting on a data-farm response that never arrived, so the coroutine never reached `reply_text`. **Fixed (2026-08-27):** the account-snapshot fetch is now bounded by `market_data.health_probe_timeout_seconds` (same budget as the scan loop's own health probe); on timeout it logs a warning and replies with the rest of `/status` (positions, pending approvals, open orders) minus the account section | Self-recovers on a patched build — you still get a reply, just without the account-totals line, within `health_probe_timeout_seconds`. On an unpatched build, wait for TWS to show all data farms connected and retry `/status` |
| Only the terse `⚠️ Intraday scan cycle skipped: data-farm health probe failed (half-dead socket)...` warning arrives — the detailed 🛑 *Scan blocked* message above never shows up, and `logs/approval.log` has `Intraday loop: failed to send scan-blocked notice` followed by a `telegram.error.BadRequest: Can't parse entities: character '(' is reserved...` traceback | The 🛑 *Scan blocked* send itself was broken: it interpolated the plain-English block reason (which contains literal parentheses, e.g. `(half-dead socket)`) into a MarkdownV2 message without escaping it, so Telegram rejected the whole message and the failure was swallowed. This affected every block since the 2026-06-24 fix above shipped — the "notify you with the exact reason" behavior never actually worked. **Fixed (2026-08-13):** the reason is now escaped with `_md_escape` before being sent | Self-recovers on a patched build — you'll get both the 🛑 detail message and the ⚠️ skip warning going forward. On an unpatched build the skip warning alone is enough to know a reconnect is in progress; check `logs/approval.log` for the specific block reason |
| No "Scan blocked" Telegram message during a data-farm outage → fixed 2026-09-29 (unescaped hint); if still silent, check `logs/approval.log` for `scan-blocked notice` | The pre-scan health probe's `action_hint` was interpolated into the MarkdownV2 message unescaped, so a hint containing MarkdownV2-reserved characters (parentheses, periods, etc. — e.g. "Restart Gateway (Error 1100).") still broke the send even after the 2026-08-13 `reason`-escaping fix above, and `_notify_scan_blocked` had no fallback if the MarkdownV2 send failed | **Fixed (2026-09-29):** the call site now sends `_md_escape(probe.action_hint)`, and `_notify_scan_blocked` retries as a plain-text send (no `parse_mode`, no escapes) if the MarkdownV2 attempt still raises. If the alert is still silent, check `logs/approval.log` for the `scan-blocked notice: MarkdownV2 send failed — retrying as plain text` warning (MarkdownV2 failed but plain text should have gone out) or `Intraday loop: failed to send scan-blocked notice` (both attempts failed — a real Telegram outage) |
| A manual `/scan` finishes and shows an ordinary (often empty) results screen, but `logs/approval.log` shows `N consecutive chain timeouts — aborting run, socket appears half-dead (processed X/46 symbols)` with `X` well short of the universe size | The half-dead-socket circuit breaker fired mid-scan and `run_scan` sent whatever partial results it had gathered — with no indication anything was cut short. `handle_scan_command` only checked `result.lease_skipped`, never `result.aborted_unhealthy` (the intraday loop already checked it). **Fixed (2026-08-13):** the `/scan` progress message is now edited to report `processed/total` symbols and that results are partial, and a reconnect is forced the same way the intraday loop does | Self-recovers — a forced reconnect fires automatically. On a patched build just re-run `/scan` once the reconnect completes (a few seconds). On an unpatched build, check `logs/approval.log` for the "consecutive chain timeouts" line to know whether a short results screen is a real empty scan or a truncated one |
| A 15-min intraday cycle you expected (e.g. `13:30 ET`) never shows a `🔄 Scan started` message and `logs/approval.log` has no `Intraday loop: RTH cycle starting` line for it at all — not even a skip warning — while the *previous* cycle's `scan: processing <TICKER>` lines are still advancing past the 15-min mark | The prior cycle's scan was legitimately slow on a perfectly healthy connection (not a dead socket — no circuit breaker involved) and ran past 15 minutes, most commonly right after a restart: with no `scan_state` history yet, the S1 materiality gate treats the entire universe as material (`intraday materiality gate — 46/46 symbols material`) instead of the usual filtered subset, and several large chains can each take 50–60s. **Fixed (2026-08-13):** the scan now runs as its own task (`_run_intraday_scan`, spawned via `asyncio.create_task`) instead of being awaited inline, so the loop keeps hitting every 15-min mark (and its profit-take/loss-exit checks) regardless of how long a previous scan is still taking; an overrun now correctly logs/notifies "previous scan still running" on the next mark instead of vanishing | Self-recovers — this is expected for the first cycle or two after a restart while `scan_state` warms up; later cycles narrow back to the materiality-gated subset and finish well under 15 minutes. On an unpatched build, no action self-corrects the missing cycle — the next mark after the slow scan finishes will just resume normally |
| A scan-thread message "⏱ Intraday step cancelled · …" or "⏱ Intraday step overdue · …" | One step of the intraday cycle ran past `scheduler.intraday_step_timeout_minutes` (default 12). *Cancelled* means a read-only step (hedge quote capture, fill reconciliation, position audit, data-farm probe) never got an answer from the Gateway and was stopped so the rest of the cycle could run (a cancelled probe skips that cycle's scan). *Overdue* means a step that may have an order in flight (profit-take, loss exit, breaker check, capital release, hedge, HP, LES) is still working: it is not cancelled and the cycle waits for it. Either one points at the Gateway not answering: check `logs/approval.log` around the time and the Gateway's connectivity; if an *overdue* step never finishes, `./ibkr restart` (audit 2026-12-15, ruling R-5). |
| The EOD Telegram summary is very late or never arrives, and `logs/eod.log` shows a long run of `reqHistoricalData: Timeout` + `Error 162 … Historical Market Data Service … query cancelled`, one symbol per minute | IBKR's **historical-data farm (HMDS)** was down for the EOD session — the account read succeeds but every `OPTION_IMPLIED_VOLATILITY` request in `_append_daily_iv` times out. Left unguarded, ib_async's 60s default × the full universe delayed the (IV-independent) P&L summary and Telegram send by ~1 hour. **Fixed (2026-06-24):** each request is bounded to 8s (`_IV_REQUEST_TIMEOUT_S`) and a run of 5 consecutive failures (`_IV_MAX_CONSECUTIVE_FAILURES`) triggers a check | On a patched build the report self-recovers (logs `aborting IV append after N consecutive failures` only when the farm is confirmed down), sends the summary, and lets `iv_history` age one day — it back-fills on the next healthy EOD run or via `scripts.backfill_iv`. On an unpatched build, kill the hung `scripts.run_eod` and re-run it once TWS shows the HMDS farm connected |
| `iv_rank` looks stuck/stale for most of the universe for days or weeks (checks ribbon shows the same IV-rank-driven rejects every scan; `iv_history` rows for most symbols stop advancing) while a couple of symbols keep getting fresh rows | **Root cause found 2026-09-11:** the consecutive-failure check above used to assume 5-in-a-row meant the whole HMDS farm was down and `break`, unconditionally aborting every symbol later in the alphabetically-sorted universe — for a month, only AAPL/AMZN (first in sort order) kept updating while a chronic failure in one or a few other symbols (alphabetically between AMZN and ARKK) silently froze the rest. Since `iv_rank` is a hard gate (`min_iv_rank: 30`) and the largest single scoring weight (0.30), this made good-premium candidates for the frozen symbols fail `iv_rank_below_minimum`/`score_below_minimum` for reasons that had nothing to do with their actual vol. **Fixed:** the failure run now calls `probe_market_data_health` before bailing — a confirmed-unhealthy probe still aborts fast (old behaviour), but a healthy probe means the failures are isolated to a few bad symbols, which now get skipped (logged at WARNING with the symbol name) while every symbol after them still gets attempted | On a patched build this self-heals within a day or two once the fix ships (the previously-skipped symbols resume getting fresh `iv_history` rows every EOD run). To backfill the gap immediately: `python -m scripts.backfill_iv`. Check `logs/eod.log` for `EOD IV append failed for <SYMBOL>` (now WARNING, not silent DEBUG) to see which symbol was chronically failing and why |
| EOD summary is missing entirely (no Telegram message, no new `JournalRow`) and `logs/system-launcher.log` (the launcher, not `logs/eod.log`) shows `EOD exceeded 60 min — killed` | **Task 4b (2026-09-29) fix working as intended**, not a bug: the run hung — most likely the account-summary fetch looping through IBKR's 1100/1102 nightly-reset connectivity flap (Error 322, "Maximum number of account summary requests exceeded") — and `scripts.start`'s supervisor killed it (SIGTERM, then SIGKILL after `STOP_GRACE_SECONDS`) after `scheduler.eod_timeout_minutes` (default 60) rather than letting it block every later EOD run forever, as it used to (2026-09-29 evidence: one run was still alive >11h after starting). The 60 minutes are wall-clock since 2026-12-03, so a run that straddled a Mac sleep is killed on wake | Check `logs/eod.log` for what it was stuck on at the time of the kill. If it's the account-summary fetch, the connection now also carries the same 1102 guard (`suppress_account_summary_on_reconnect`) the approval service's exec connection has, and bounds the fetch to 120s with a fallback to the last `portfolio_snapshots` row (`_fetch_account_snapshot`) — so a genuine account-summary hang should now resolve on its own well under the 60-min ceiling; a kill after the fix ships points at a different stuck step. The launcher retries the run once the same ET day (20 minutes or more after the kill; a second kill is not retried), and the next completed run back-fills the missed session's IV bars and decision episodes (§7); otherwise re-run by hand with `python -m scripts.run_eod`; raise `eod_timeout_minutes` in `config/settings.yaml` if a slow-but-healthy run (e.g. a large IV backfill) is a false positive |
| The Mac sleeps or runs on battery mid-session and the EOD or a Mastermind run never finishes (no EOD message; that day's canary, mandate and P7 rows missing) | The Mac slept. `caffeinate -s` (the launchd supervisor's wrapper) holds only on AC power: on 2026-11-30 a lid close on battery mid-session lost that day's EOD, canary, mandate and P7 rows; on 12-02/03 the lid was closed on AC from 00:13 and the EOD and the brief ran | Keep the Mac on AC power for the whole session (an open lid is safest). Since 2026-12-03 the EOD's and the Mastermind's kill deadlines are wall-clock, so a run that slept through its window is killed on wake; a killed EOD is run once more the same ET day (20 minutes or more after it failed) and the next completed EOD back-fills that session's IV bars and episodes (§7), and a killed brief is run once more before the 08:45 check (§23); the day's canary, mandate and P7 rows are not rebuilt |
| Re-running `python -m scripts.run_eod` for a day that already has a journal entry | Expected — the EOD run is idempotent | `_write_journal` upserts by `entry_date`: the existing `JournalRow` is replaced with the new run's numbers (every field but `created_at`), not skipped or duplicated. This also means a repeat run still reaches the reconciler, assignment auto-detection, and tomorrow's position-snapshot baseline — before the 2026-09-09 fix, a same-day re-run raised `IntegrityError` on the first (insert-only) journal write and silently skipped all three. |
| IBKR error 10091 floods the log and zero CC/CSP candidates are generated for a symbol | `market_data_type: 1` (live) set but no real-time subscription for that symbol — IBKR sends no bid/ask, so `strict_mid = None` on every quote | Set `config/settings.yaml → ibkr.market_data_type: 3` (delayed). Delayed data provides bid/ask for all symbols; delta is supplied by the Yahoo Finance fallback. Only switch to `1` if you have verified full subscriptions. |
| IBKR error 354 floods the log and candidates have `greeks_source=black_scholes` | No live model-greeks subscription — the system fell back to Black-Scholes via Yahoo Finance | Acceptable for paper trading with `market_data_type: 3`. For live trading, subscribe to the **US Equity and Options Add-On Streaming Bundle** and set `market_data_type: 1` so IBKR model greeks flow through (required by the live-greeks gate). |
| IBKR error 10197 "No market data during competing live session" — or an approved order ends `rejected` with detail "Execution exception" and the log shows `No live ask received for <id> within 10.0s` | Another login on the same IBKR username (IBKR Mobile, a second TWS/Gateway, Client Portal) holds the market-data entitlement, so the send-time quote never arrives and the order is refused before it is placed. **The running Gateway stays stuck even after that session logs out** — only a fresh Gateway login brings the data back (2026-10-02) | Close the competing session. With Gateway under IBC (`./ibkr install --with-gateway`), the intraday loop then **restarts Gateway automatically** on the next blocked cycle (`gateway_recovery` in `settings.yaml`: 30-min cooldown, 3/day; the 🛑 *Scan blocked* message says what it did). With a hand-started Gateway, restart it yourself. For a permanent fix, register a second username for your phone/web logins. Nothing is placed on a quote timeout; the next scan re-queues the candidate if it still qualifies. |
| IBKR error 300 "Can't find EId with tickerId" floods the log | Benign cleanup: ib_async tries to cancel a market data subscription that already timed out | Safe to ignore — these fire after each option chain batch and do not affect scan results. |
| "Unknown contract" warnings for half-dollar strikes (e.g. JPM 292.5) | IBKR doesn't list those non-standard strikes for that expiry | Normal — the strike grid for some underlyings uses $5 or $10 increments; half-dollar strikes are skipped automatically. |
| `claude: command not found` | Claude Code CLI not installed or not on PATH | Run `claude --version`; install if missing |
| `RuntimeError: There is no current event loop` or `socket.socketpair()` crash on healthcheck | Windows + Python 3.14: `ProactorEventLoop` fails on startup | Fixed automatically in `connection.py` (switches to `WindowsSelectorEventLoopPolicy`). If you still see it, ensure you are running the installed version and not an older cached `.pyc`. |
| `ollama: request to http://localhost:11434/api/generate failed: ... Connection refused` | `claude.backend` is `"ollama"`/`"cli_then_ollama"` but `ollama serve` isn't running | Run `ollama serve` (or `brew services start ollama`); verify with `curl http://localhost:11434` |
| `ollama: output parsed to empty list` / `ollama roll: unparseable output` | The local model's JSON didn't match the `ClaudeReview`/`RollReview` schema — often a context-window overflow on a large full scan, which truncates the prompt or the JSON output | Fails soft (same as a `claude -p` failure) — the pipeline proceeds with the deterministic list. If it happens mainly on full `/scan` (not single-ticker), raise `ollama_num_ctx`; otherwise try a larger/different `ollama_model`. |
| Web API returns 403 on `/research/search` | `SEC_CONTACT_EMAIL` missing in `.env` — SEC EDGAR rejects requests without a contact in the User-Agent | Set `SEC_CONTACT_EMAIL=you@example.com` in `.env` and restart `python -m scripts.run_research_worker` (the worker makes the EDGAR calls, not the API) |
| Web API returns 401 on every request | `WEB_API_TOKEN` in `.env` doesn't match `API_TOKEN` in `web/.env.local` (or the proxy's `Authorization: Bearer <token>` header is missing) | Generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`, set it in both `.env` files, and restart both the API and `npm run dev` |
| The console says "This console only answers on the computer it runs on" (403), or a phone or another computer cannot open it | Since 2026-12-15 the console listens on `127.0.0.1` only and its proxy refuses any other `Host` | Open it at `http://localhost:3000` on the Mac. To reach it under another name (a Tailscale name), serve it with `tailscale serve` and list that name in `CONSOLE_ALLOWED_HOSTS` in `web/.env.local`, then restart the console |
| Search returns "No match" for everything in the web console (but works via `curl` against :8787) | An old build of the token proxy dropped the query string — `?q=…` never reached the backend | Rebuild the frontend (`cd web && npm run build && npm start`, or restart `npm run dev`); fixed 2026-09-08 |
| A watchlist remove or live-mode confirm shows "the command could not be created" while the backend actually succeeded | An old proxy turned upstream 204s into 500s (a 204 must carry a null body) | Same fix — rebuild/restart the frontend; fixed 2026-09-08 |
| Ticker page price chart is empty | **Fixed 2026-09-11:** `GET /research/{symbol}/bars` now does a one-time on-demand backfill the first time a symbol has zero `daily_bars` rows, instead of only ever being populated by the nightly warm-tier cron — a first-ever view of any symbol should now show a real chart immediately. If it's still empty: the on-demand fetch itself failed (check `logs/api.log` for "On-demand daily-bar backfill failed for \<SYMBOL\>", usually a yfinance outage) | Check `GET /health → worker_heartbeat` for the worker's own health; retry the page (the backfill is best-effort and re-attempts on every view with zero rows), or run one warm refresh manually: `python -c "from src.research.ingest.quotes import refresh_warm_tier; refresh_warm_tier()"` |
| Web search returns no results for any ticker | The research worker hasn't run yet — `data/research.db` has no `symbols` rows | Run `python -m scripts.run_research_worker` once on first start; it pulls the SEC symbol directory (~10k tickers). Search works after the first successful job |
| The research worker (`scripts.run_research_worker`) goes quiet for hours/days with nothing in its log — no errors, no warnings, just silence — until the process is manually restarted | The Mac went to sleep (lid closed, no `caffeinate`, no launchd `KeepAlive`) and froze every thread in the process for as long as it was asleep. **Fixed 2026-09-11:** the scheduler no longer drops a job it discovers late (`misfire_grace_time=None` in `build_scheduler()`) — it runs the moment the process next gets CPU time instead of silently skipping forever, so a restart is no longer required after a sleep/wake cycle | This is a *recovery* fix, not sleep prevention — the worker still does nothing while the Mac is actually asleep, it just resumes correctly once it wakes (lid open, scheduled wake) instead of needing a manual kill + restart. To stop the Mac sleeping at all while the worker should be running, run the whole stack under `./ibkr install` (§6c) — its `com.ibkr.supervisor` agent already wraps `scripts.start` in `caffeinate -i -s` with `KeepAlive`, which is exactly this fix |
| Ticker page's AI summary panel says "unavailable" and the Generate button does nothing | `research.summary.backend` is set to `anthropic`/`openai` but `ANTHROPIC_API_KEY`/`OPENAI_API_KEY` is missing in `.env`, or `claude_cli` is set but `claude` isn't on PATH and `claude.enabled` is false | Set the matching `.env` key, or switch `research.summary.backend` to `ollama` (requires `ollama serve` running) — a failed generation fails soft to `pending`, never an error |
| A ticker page (or `/options`) is missing data/fields you know were just fixed in code — price, day change, checks, IV all blank, or an approval card's timestamp is empty | `scripts.run_api`/`scripts.run_research_worker` run under plain `uvicorn.run()`/APScheduler with **no hot-reload** — a process started before your latest pull or edit keeps serving the old code indefinitely, however new the files on disk are. `next dev` (the frontend) does hot-reload on its own, so this only ever looks like a frontend bug | Check how long the process has been up (`ps -o pid,lstart,command -p $(pgrep -f scripts.run_api)`) against your last commit/edit time; if the process predates it, kill and restart both `python -m scripts.run_api` and `python -m scripts.run_research_worker` |
| Watchlist/ticker-page "Day" change is blank right after a symbol's first-ever view, or reads like a meaningless small number that drifts every 15 minutes | **Fixed 2026-09-14:** `change_pct` used to be the delta between two consecutive 15-min quote polls (`refresh_quotes`) — `None` until a second poll ever ran, and never a real day-over-day figure even once it was set. It's now `_day_change_pct()` in `ingest/quotes.py`: the change versus the most recent completed session's close in `daily_bars`, available from the very first poll. A first-ever view also no longer waits for that poll at all — `materialize()`'s `_quote()` seeds a quote on demand (`refresh_quote_for`) the moment a symbol with no `QuoteRow` is viewed | If it's still blank: the on-demand fetch itself failed (check the API log for "On-demand quote fetch failed for \<SYMBOL\>") or the symbol has no `daily_bars` history yet and the backfill also failed — retry the page, or run `python -c "from src.research.ingest.quotes import refresh_quotes; refresh_quotes()"` during market hours |
| `./ibkr restart` prints `start com.ibkr.supervisor: FAILED — Bootstrap failed: 5: Input/output error` and the stack stays stopped | `launchctl bootout` returned before launchd had finished removing the old supervisor job, so `start`'s `bootstrap` raced it (fixed 2026-09-30: `stop` now waits up to 30s for the label to unload) | Run `./ibkr start`. If `./ibkr stop` itself reports `still loaded after 30s`, check `./ibkr status` and `logs/launchd-supervisor.log`, then `./ibkr start` once it shows not loaded |
| `./ibkr restart` closes IB Gateway and leaves it closed — a second `./ibkr restart` brings it back; `logs/launchd-gateway.log` shows `IBC/Gateway is already running … not starting a duplicate` just before the old instance's `IBC terminated by SIGTERM` | `stop`'s `launchctl bootout` returned while the old Gateway JVM was still exiting, so `start`'s relaunch hit `start_gateway.sh`'s duplicate-instance guard and exited (fixed 2026-10-09: `stop` now stops the gateway job's whole process group and waits for it before `bootout`, and `start` waits for the API port after relaunching) | Run `./ibkr start`. If `./ibkr stop` reports `unloaded, but process group … still alive after SIGKILL`, find the leftover process (`pgrep -fl java.*ibc`), quit it, then `./ibkr start`. If `start` reports the gateway `FAILED — … wasn't accepting connections`, check the Gateway window and `~/Applications/ibc/logs` |
| The watchdog alerts `eod: last eod_completed … so the … session's report never completed` (it no longer clears at midnight ET) | The named session's EOD never ran to its end (a kill, a sleep, a restart): the check stays failing until a later EOD completes. The next completed EOD back-fills the missed session's IV bars and decision episodes (§7); its mandate, canary and gate rows are not rebuilt | `python -m scripts.run_eod` by hand clears the alert at once (idempotent) |
| The watchdog alerts `restarts: the launcher restarted <service> N× in the last hour` | A crash loop: the launcher restarts a service that keeps exiting (`data/launcher_restarts.json`) | `./ibkr logs <service>` for the traceback; the alert clears when an hour passes with fewer than `watchdog.restart_alert_count` restarts |
| The watchdog alerts `spreads: last heartbeat N min ago` or `api_port: 127.0.0.1:8787 unreachable` | The spreads service (or the web API) is down or hung | `./ibkr status`, then `./ibkr logs spreads` / `./ibkr logs api`; the spreads check applies only in RTH while `spreads.enabled` and not live |
| The watchdog alerts `mastermind_brief: no plan for <day>` | The post-close brief for that session was killed or ended `missing` and its one retry (§23) did not give a plan | `./ibkr logs mastermind`; `mm_runs` shows the run. The reviewer runs without a plan for that session; nothing is sized by it (`plan_cap` is at R0) |
| The watchdog alerts `eod: …` after a day on which the supervisor restarted (crash + `KeepAlive` respawn, `./ibkr restart`, a reboot) around 16:15 ET | A supervisor restart while `scripts.run_eod` was running kills that EOD child with it; the relaunched supervisor only catches up an EOD that *never started* that day, so the interrupted run is lost and `eod_completed` is never written for today | Run it by hand once the stack is back: `python -m scripts.run_eod` (idempotent — safe to re-run). The watchdog's `eod` check clears on its next cycle after it finishes |
| `python -m scripts.ledger_import <file>.csv` (or the `ledger_import` command) fails `account_mismatch` | The statement's account doesn't match the one the ledger is already locked to (its first-ever CSV/Flex import, or an explicit `ledger.account` in `config/settings.yaml`) — most often a paper-account statement imported after the real account was already locked in, or vice versa | Confirm which account the ledger is tracking: `GET /ledger/imports` or the `ledger_account` row in `system_settings`. Import the matching account's statement instead, or clear/change `ledger.account` before the first import if you genuinely meant to switch accounts (there is no "re-lock" command — it is a deliberate one-way guard, R8) |
| `python -m scripts.ledger_flex_pull` (or the EOD step 7b) fails with `Flex error 1012: ...` | The Flex Web Service token expired or was revoked | Regenerate the token in Client Portal → Settings → Flex Web Service and update `IBKR_FLEX_TOKEN` in `.env` |
| The Google Sheet isn't updating | The mirror is unconfigured, erroring, or just hasn't hit its sync interval yet | Check `GET /ledger/imports` → `sheets: {configured, last_run, last_error}` (the same status the dashboard's `/ledger/import` page shows as "Google Sheet mirror: failing: …"). `configured: false` means `GOOGLE_SHEETS_CREDENTIALS_PATH`/`LEDGER_SHEET_ID` aren't both set; a non-null `last_error` is redacted (never contains the sheet id or credentials path) but still names the failure type. Confirm `LEDGER_SHEET_ID` is the spreadsheet id (the long string between `/d/` and `/edit`), not a tab gid, that every gid in `ledger.sheets_tabs` exists in that spreadsheet, and that the spreadsheet is shared with the service account's email as Editor, and that `ledger.sheets_min_interval_seconds` (default 60s) has actually elapsed since the last ledger change |
| A value approve, reject or analyse tap on the web stays Queued and says **Not checking** ("The value process last checked for taps ..." or "has not checked for taps yet") | The **value process** is not draining its commands: it is stopped, wedged in a long step, or was started before web overhaul Part 4 (it writes the drain heartbeat only on the new code, so until it restarts the web reads "never run" even if it is draining). The banner is about the value process, not the trading service | `./ibkr status` (the watchdog's checks include the value process), `./ibkr logs value` (`logs/value.log`), then `./ibkr restart`. A busy process can read "Not checking" for a minute (healthy is a drain within `max(2 x value.telegram.commands_poll_seconds, 300 s)`); the time shown is when it last checked. The tap itself is not lost: it waits in the queue and is applied when the process next drains |
