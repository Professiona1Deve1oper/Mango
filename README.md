# Mango

A multi-asset execution management system (EMS): enter orders, check them against
risk limits, route them to a venue, and track fills, positions and P&L.

**It trades against a built-in simulated market.** Prices are made up, no real
orders are sent, and no accounts or API keys are needed.

| Product | What is specific to it |
|---|---|
| Stocks | Per-share fees |
| Options | Chains by strike and expiry, priced from the underlying stock, with implied volatility and Greeks |
| Futures | Contract multipliers and expiries (S&P 500, crude oil, 10-year note) |
| Bonds | US Treasuries, ordered by price or by yield, or by asking dealers for quotes, with accrued interest and DV01 |
| Repo | Borrow or lend cash by rate and term, with interest, collateral and haircut |
| Yields | Live Treasury yield curve, and 10-year yield futures |
| Forex | Spot pairs, with P&L converted to USD |

## Run it

Needs Python 3.12+ and Node 22+.

```bash
cd frontend && npm install && npm run build
```

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
```

```bash
cd backend && .venv/bin/python -m ems
```

Then open http://127.0.0.1:8000. On Windows, use `.venv\Scripts\` in place of
`.venv/bin/`. The API reference is at http://127.0.0.1:8000/docs.

To work on the frontend, leave the backend running, run `npm run dev` in
`frontend`, and open the address it prints. To run the tests:

```bash
cd backend && .venv/bin/pytest
```

Orders, fills and positions are saved in `data/mango.db` and are still there after a
restart. To start afresh, stop the server and delete that file. Set `MANGO_DB` to keep
it somewhere else.

## How it works

```
screen ── HTTP / WebSocket ── app.py ── engine.py ── venues/ ── simulated market
                                          │
                       risk.py · positions.py · analytics.py · pricing.py
```

- `engine.py` owns the order lifecycle. Venues report back to it, and it copes with
  duplicate fills and with fills that cross a cancel.
- Press `/` to find an instrument, then type a quantity and press Enter to send. `b` and `s`
  switch the ticket between buy and sell.
- The Basket tab takes many orders at once, typed or pasted from a spreadsheet, and checks
  them all before you send.
- `algos.py` works large orders in pieces: TWAP spreads an order evenly over a period,
  and an iceberg shows only part of its size at a time. A restart stops them, rather
  than have them rush to catch up. An exit closes a position at a target, a stop or a
  trailing stop, and carries on after a restart. Stops are watched by Mango, not by the
  venue, so they only work while the server is running.
- `rfq.py` asks simulated dealers for quotes in bonds and repo. Quotes are firm for a few
  seconds, and the trade still goes through the risk checks.
- `risk.py` runs before every order: order value, position, gross exposure, DV01,
  how far a limit is through the market, and stale prices. Limits are changed
  on the Risk limits tab; the starting values are in `RiskLimits`. "Stop all trading" cancels everything and blocks new orders.
- `stress.py` reprices every position under market shocks, such as a stock sell-off or a
  rise in yields.
- `instruments.py` lists what can be traded. Expiries and maturities are worked out
  from today's date.
- At the start of each trading day the engine pays coupons, ends repos, and expires or
  exercises contracts, then lists the new day's contracts.
- `store.py` saves to SQLite. Positions are rebuilt from the fills at startup, so the
  two always agree.
- `venues/__init__.py` defines what a real broker or exchange connection must implement.

Conventions worth knowing:

- Repo is quoted as a rate. Buying borrows cash and pays the rate; selling lends cash
  and receives it.
- Bond prices exclude accrued interest. Bond and repo interest is shown on its own, and
  counts towards P&L day by day.
- Stock delta is how much stock a position behaves like: buying 50 shares hedges an option
  with a delta of −0.50 on 100 shares. The Positions tab suggests the S&P and Treasury
  futures trades that best offset the book's stock delta and DV01, to the nearest contract.
- An order's cost compares its fills with the mid price when it was entered. An
  algorithm's cost is measured from when it started.
- DV01 is the USD gain when yields fall by 0.01%.
- Option positions count towards risk limits at the full value of the underlying
  shares, not the premium.

## Current limits

- There is no login. The server only listens on your own machine, and refuses requests
  from other websites.
- US holidays are skipped, but trading hours and early closes are not modelled.
- Margin is not modelled, and every future settles in cash at its last price.
- Options use Black-Scholes with European exercise and no dividends.
