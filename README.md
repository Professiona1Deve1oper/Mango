# Mango

A multi-asset execution management system (EMS): enter orders, check them against
risk limits, route them to a venue, and track fills, positions and P&L.

**It trades against a built-in simulated market.** Prices are made up, no real
orders are sent, and no accounts or API keys are needed. Stocks and options can go to an
[Alpaca paper-trading account](#paper-trading-with-alpaca) instead, which has real prices and
simulated money.

| Product | What is specific to it |
|---|---|
| Stocks | Twelve large US stocks and ETFs, per-share fees |
| Options | Chains by strike and expiry, spreads, straddles, strangles, butterflies and iron condors with their break-evens and a chart of what they make at each price, priced from the underlying stock, with implied volatility and Greeks |
| Futures | Contract multipliers, with two expiries each (S&P 500, crude oil, 10-year note) |
| Bonds | US Treasuries, ordered by price or by yield, or by asking dealers for quotes, with accrued interest and DV01 |
| Repo | Borrow or lend cash by rate and term, with interest, collateral and haircut |
| Yields | Live Treasury yield curve, and 10-year yield futures |
| Forex | Spot pairs, with P&L converted to USD |

## What it does

- **Orders:** market, limit and stop orders, which can be amended or cancelled while working, and
  can last until cancelled or for today only.
  Give a quantity, or an amount in dollars and the ticket works out how many that buys.
- **Keyboard:** press `/` to find an instrument, type a quantity and press Enter to send. `?` lists the other keys.
  `b` and `s` switch between buy and sell.
- **Watchlist:** star anything, of any product, to keep it together in one tab.
- **Charts:** prices over the last hour, day or week, with your own trades and average cost marked, and an
  average line to show the direction. Any two instruments can be compared on one chart. Longer ones cover the time Mango was running.
- **Baskets:** type many orders, or paste them from a spreadsheet, and have them all checked
  before you send. Save the ones you use often under a name. Or give the share of your money each stock should have, and Mango works
  out the orders.
- **Execution:** have an order wait for a set time, or until this or another instrument reaches a price, with a
  target and stop ready for when it fills, split it over several prices, spread it
  over time (TWAP), hide its full size (iceberg), or ask
  dealers for quotes (RFQ, for bonds and repo). Each order shows what it cost against the
  price when it was entered.
- **Protection:** profit targets, stops and trailing stops, on a position or attached to a new
  order so that they start with its first fill. You can change them at any time. There are also alerts on prices, on
  the day's result, on equity and on what is available, which can show as desktop notifications while you do something else. Say how much you are willing
  to lose at the stop, and the ticket works out the size. The ticket can also close, halve or
  reverse what you hold, futures and options can be rolled into a later contract, and "Close all" closes every position at once.
- **Cash and margin:** a cash balance with deposits and withdrawals, starting at $10 million.
  Orders need enough margin, and a margin call is shown when equity runs too low. Cash earns
  interest, borrowing from the broker costs it, and so does borrowing shares to sell short.
  Forex trades are also shown as what you hold and owe in each currency.
- **Settlements:** expiries, exercises, coupons and repo repayments happen by themselves, and those
  still to come are listed with their dates and cash.
- **Risk:** limits checked before every order, a daily loss limit that then only lets you close
  positions, value at risk, stress tests (including short and long yields moving apart, and any you save yourself), rate risk by maturity, and suggested futures trades to
  hedge the book's stock delta and DV01. Shares and options on the same stock are also added
  up, to show what a move in the price, a move in volatility or a day passing would do, with a chart of the result at any price and date.
- **Results:** P&L by position, product and day, a chart of the total, a calendar of good and bad days, statistics on closed
  trades such as the share that won, which products, directions and holding times worked, what trading cost by kind of order and product, notes on why you made each trade, a statement for each day to print or
  save as PDF, a search through all orders and fills, with
  a button to repeat an order, and CSV downloads.

## Learn from it

[**The Mango books**](docs/books/README.md) teach the finance behind each product, how this
program works, and Rust, all with real numbers from one account. Eleven books, from zero, also
as PDFs. There are [UML diagrams](docs/uml/README.md) of the program and of 22 trades,
[screenshots](docs/screens/README.md) of every product, and the same sums
[in Rust](rust/README.md).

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

Then open http://127.0.0.1:8000. To look around in an account that already has two months of
made-up trades in every product, start it like this instead. It is kept apart from your own
account, and you can delete `data/example.db` to get a new one:

```bash
cd backend && .venv/bin/python -m ems --example
```

To follow [the books](docs/books/README.md), use `--study` instead. It opens the account the books are
about, at 11:30 on 23 December 2026, with every number as printed. It starts again from there
each time, so you can try anything.

On Windows, use `.venv\Scripts\` in place of
`.venv/bin/`. The API reference is at http://127.0.0.1:8000/docs.

To work on the frontend, leave the backend running, run `npm run dev` in
`frontend`, and open the address it prints. To run the tests:

```bash
cd backend && .venv/bin/pytest
```

Orders, fills and positions are saved in `data/mango.db` and are still there after a
restart. To start afresh, with as much cash as you like, use "Start over" on the Cash and
margin tab. It saves the old account to its own file in the same folder first. Set
`MANGO_DB` to a file's path to open an old account, or to keep yours somewhere else.

At the start of each trading day, Mango also copies everything to `data/backups` and keeps
the last 7 copies. To go back to one, stop Mango, move `data/mango.db` somewhere safe along with
any `mango.db-wal` and `mango.db-shm` next to it, copy the backup to `data/mango.db`, and start
Mango again.

## Paper trading with Alpaca

This is optional. With it, stocks and options use Alpaca's prices and trade in your Alpaca
paper account. Futures, bonds, repo, yields and forex stay simulated, because Alpaca does
not offer them in this form.

1. Open a free account at https://alpaca.markets and switch to its paper account.
2. Create API keys there. Keys for paper and real accounts are different; use the paper ones.
3. Set both keys in the terminal, then start Mango in the same terminal as usual.

On Mac or Linux:

```bash
export APCA_API_KEY_ID=your-key APCA_API_SECRET_KEY=your-secret
```

On Windows, in PowerShell:

```powershell
$env:APCA_API_KEY_ID="your-key"; $env:APCA_API_SECRET_KEY="your-secret"
```

Keep the keys out of the project's files. Mango reads them from the terminal and does not
save them. The Broker tab shows the connection, and any position on which Mango and Alpaca
disagree. Paper trades are saved apart from simulated ones, in `data/alpaca-paper.db`.

Good to know:

- **It has not been run against the real Alpaca yet**, only against a stand-in built from
  Alpaca's published specification (`tests/fake_alpaca.py`). Start with small orders.
- Mango only knows the address for paper trading, so it cannot send a real order.
- Prices are those that a free account gets: one exchange (IEX) for stocks, and approximate
  prices for options. They are checked about once a second.
- Orders sent while the stock market is closed wait for it to open.
- Alpaca checks orders against its own balance, which starts at $100,000. Mango's $10 million
  is separate, because it also covers the simulated products.
- Several fills within a second show as one fill at their average price.
- An amended order loses its place in the queue, because Mango cancels it and sends the rest
  as a new order.

## How it works

```
screen ── HTTP / WebSocket ── app.py ── engine.py ─┬─ venues/ ── simulated market
                                          │        └─ alpaca/ ── Alpaca paper account
                       risk.py · positions.py · analytics.py · pricing.py
```

- `engine.py` owns the order lifecycle. Venues report back to it, and it copes with
  duplicate fills and with fills that cross a cancel.
- `algos.py` works large orders in pieces: TWAP spreads an order evenly over a period,
  and an iceberg shows only part of its size at a time. A restart stops them, rather
  than have them rush to catch up. An exit closes a position at a target, a stop or a
  trailing stop, and carries on after a restart. Stops are watched by Mango, not by the
  venue, so they only work while the server is running. So does an order that waits.
- `rfq.py` asks simulated dealers for quotes in bonds and repo. Quotes are firm for a few
  seconds, and the trade still goes through the risk checks.
- `risk.py` runs before every order: order value, position, gross exposure, DV01,
  how far a limit is through the market, and stale prices. Limits are changed
  on the Risk limits tab; the starting values are in `RiskLimits`. "Stop all trading"
  cancels everything and blocks new orders.
- `alerts.py` watches prices. An alert goes off once, on the server, so one that went off
  while the page was closed is shown when it is next opened.
- `margin.py` works out what each position ties up. An order is rejected if equity cannot
  cover it, but closing a position is always allowed.
- `interest.py` adds interest every night on settled cash. The rates are at the top of the
  file: borrowing costs more than repo, and spare cash earns less than lending through repo.
- `stress.py` reprices every position under market shocks, such as a stock sell-off or a
  rise in yields.
- `instruments.py` lists what can be traded. Expiries and maturities are worked out
  from today's date.
- At the start of each trading day the engine pays coupons, ends repos, and expires or
  exercises contracts, then lists the new day's contracts.
- `store.py` saves to SQLite. Positions are rebuilt from the fills at startup, so the
  two always agree.
- `venues/__init__.py` defines what a broker or exchange connection must implement.
- `alpaca/` is such a connection. After a lost answer or a restart it asks Alpaca what
  happened to each order, so none is sent twice and no fill is missed.

Conventions worth knowing:

- Repo is quoted as a rate. Buying borrows cash and pays the rate; selling lends cash
  and receives it.
- Bond prices exclude accrued interest. Bond and repo interest is shown on its own, and
  counts towards P&L day by day.
- Stock delta is how much stock a position behaves like: buying 50 shares hedges an option
  with a delta of −0.50 on 100 shares.
- Cash is counted on the day of the trade. Interest on it starts when the trade settles. Gains and losses on futures
  and currencies go straight to cash. Cash plus the value of what is held always equals the
  money paid in plus P&L.
- An order's cost compares its fills with the mid price when it was entered. An
  algorithm's cost is measured from when it started.
- DV01 is the USD gain when yields fall by 0.01%.
- Option positions count towards risk limits at the full value of the underlying
  shares, not the premium.

## Current limits

- Value at risk uses typical price swings set in `value_at_risk.py`, not measured ones, even
  with real prices.
- The sides of an option spread fill together or not at all, so no more at once than
  all of them show. At Alpaca they are separate orders, where one can fill without the other.
- There is no login. The server only listens on your own machine, and refuses requests
  from other websites.
- US holidays are skipped, but trading hours and early closes are not modelled.
- Margin uses typical rates, not those of a particular broker. Bought options and shares lower
  it for the options they cover, but other hedges do not.
  In a margin call, Mango blocks new positions but does not close any for you.
- Interest rates on cash are fixed. They do not follow the simulated market. Borrowing
  shares to sell short costs the same for every stock, and there are always shares to borrow.
- Every future settles in cash at its last price.
- Options use Black-Scholes with European exercise and no dividends.
