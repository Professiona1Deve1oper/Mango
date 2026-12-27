# 9. How Mango works

The other books explain the numbers. This one explains the program that makes them: what
happens between your click and the new row under *Positions*, and where in the code to look. You
need not know how to program for the first half. For the second half it helps, and the
exercises have you change Mango yourself.

Keep the code open next to you. Paths are from the project's folder.

# Part one: the tour

## Three parts

![The parts of Mango](../uml/01-parts.png)

1. **The screen** runs in your browser. It is written in **TypeScript** with **React** and lives
   in `frontend/src`. It shows things and collects clicks. It decides nothing about money.
2. **The server** is a **Python** program on your own computer, in `backend/ems`. It makes the
   prices, checks orders, and keeps the books.
3. **The file** `data/mango.db` remembers everything. It is an **SQLite** database, a whole
   database in one file.

They are apart for a reason. You can close the browser, and your stops still work, because the
server watches them. Open it on two screens, and both show the same.

## The heartbeat

Twice a second the server does one round. It is worth learning by heart, as everything else
hangs on it:

1. **Make new prices** for everything (`market_data.py`).
2. **Hand them to the engine**, which passes them to the simulated exchange. Waiting limit orders
   may fill now.
3. **Let the algorithms act:** is it time for the next TWAP part? Was a stop hit?
4. **Check the alerts.**
5. **Collect answers from dealers**, if you asked.
6. **Send a snapshot** of everything to the screen.

You find it as `tick` in `backend/ems/app.py`.

### Where do prices come from?

They are made up, but not at random. A few drivers take small random steps: each stock, crude,
the currencies, the yield curve and the repo rates. **Everything else follows from them.** An
option gets its price from its stock through Black-Scholes. A bond gets it from the curve. The
S&P future is ten times SPY plus interest.

That is why the lessons in these books work in Mango: when yields rise, all bonds, the note
future and the yield future move together, as they should.

A step for a stock is 0.7 × something shared by all stocks + 0.7 × something of its own. That
is the 0.5 correlation you see when you compare two of them (0.7² ≈ 0.5).

## One click, step by step

You press **Buy 1,000 AAPL**.

![From your click to a fill](../uml/04-order-sequence.png)

1. The screen makes up an id for this order and sends it to `/api/orders`.
2. `app.py` receives it and calls `engine.submit`.
3. The engine puts it **on record** as `PENDING_NEW`. Even an order that is refused stays in the
   list, with the reason.
4. The checks run.
5. It is **saved to the file before it leaves**.
6. It goes to the **venue**, the place that fills orders. Here it is a simulated exchange.
7. The venue reports back: accepted, then filled.
8. The engine turns the fill into a new position, average price and cash.
9. The next snapshot shows it to you. All of this took a few thousandths of a second.

**Why the id in step 1?** Suppose the network drops the answer, and the screen sends the order
again. Same id, so the engine sees it already has it, and answers with the first one. Without
that, a bad connection could buy twice.

**Why save before sending?** Suppose the power goes out between 6 and 7. If the order had not been
saved, there would be an order out in the world that Mango knows nothing about.

Almost every rule in trading software answers a question like that: *what if it stops right
here?*

## The life of an order

![The states of an order](../uml/05-order-states.png)

An order is always in exactly one state. A picture like this is called a **state machine**, and
it settles arguments. Can a filled order be cancelled? There is no arrow, so no.

The odd one is `PENDING_CANCEL`. When you press *Cancel* you only *ask*. The order may be
filled in the same moment, and then the fill counts. In Mango's simulated market that hardly
happens. With a real broker it happens every day.

> **In Mango.** Click an order's number under *Orders*. You see its history, with times.

## What is checked

![The checks](../uml/06-checks.png)

The checks go from cheap to costly, and stop at the first that fails. They use the **worst
case**: not what you hold now, but what you would hold if all your open orders filled. Two
orders that are fine alone may be too much together.

One rule runs through all of them: **getting out is always allowed.** A limit that kept you
from closing a losing position would be worse than no limit.

## Remembering

![After a restart](../uml/09-restart.png)

Here is the best idea in the program. Mango does **not** save your positions. It saves every
**event** (a fill, a coupon, a deposit) in a list called the **ledger**, that is only ever added
to. When it starts, it plays them all again from the first, and gets the positions as a result.

Bookkeepers have done this for 500 years. You never rub out a line, and the balance is always the
sum of the lines. So a position can never disagree with the trades behind it. Programmers call it
**event sourcing**.

![The database](../uml/11-database.png)

## A new day

![A new day](../uml/08-new-day.png)

At the first round of a new trading day, things fall due: options are exercised, futures
settle, coupons are paid, repos end, and interest is charged on cash. They all go into the
ledger as entries, like trades do. Then the new day's instruments are listed.

If Mango was off for a week, the same code runs for everything that fell due meanwhile.

# Part two: into the code

## The map

| You want to change… | Look in |
|---|---|
| What can be traded | `backend/ems/instruments.py` |
| How prices move | `backend/ems/market_data.py` |
| Limits, and what is refused | `backend/ems/risk.py` |
| Deposits | `backend/ems/margin.py` |
| Bond and option formulas | `backend/ems/pricing.py` |
| Profit and average price | `backend/ems/positions.py` |
| What happens to an order | `backend/ems/engine.py` |
| TWAP, stops, waiting orders | `backend/ems/algos.py` |
| Dealers | `backend/ems/rfq.py` |
| The web addresses | `backend/ems/app.py` |
| The order ticket | `frontend/src/Ticket.tsx` |
| The top bar | `frontend/src/App.tsx` |
| The tables at the bottom | `frontend/src/Blotter.tsx` |

## The things it keeps

![The classes](../uml/02-classes.png)

Read it like this: one `Instrument` has many `Order`s. One `Order` has many `Fill`s. Fills change
a `Position`. A **class** is a kind of thing, with its data and what it can do.

One field does a lot of work: `multiplier`, what a price move of 1.00 is worth in dollars for
one unit.

| | multiplier |
|---|---|
| Share | 1 |
| Option | 100 |
| S&P future | 50 |
| Crude, note and yield futures | 1,000 |
| Bond | 0.01, as prices are for 100 of face |

Thanks to it, one line works out the profit of nearly every product:

```python
return (mark - self.average_price) * self.quantity * multiplier
```

If you find yourself writing "if it is a bond … else if it is an option …" everywhere, look for
a number like this instead.

## Read this one first: a position

`backend/ems/positions.py` is short, and holds the rule from book 1. A fill comes in:

```python
def apply(self, fill: Fill) -> None:
    change = fill.quantity * fill.side.sign
    self.commission += fill.commission
    self.interest -= (fill.accrued_interest or ZERO) * fill.side.sign

    if self.quantity * change >= 0:  # opening or adding
        total = abs(self.quantity) + fill.quantity
        cost = self.average_price * abs(self.quantity) + fill.price * fill.quantity
        self.average_price = cost / total
        self.quantity += change
        return
```

- `fill.side.sign` is +1 for a buy and −1 for a sell. So `change` is −400 if you sold 400.
- `self.quantity * change >= 0` is a trick: the product is positive only if both go the same
  way. So it asks "are we adding?" for long and short alike.
- After that comes the part for closing, which books the gain as realized.

Rust has the same thing in [`position.rs`](../../rust/src/position.rs), and book 10 takes it
apart line by line.

### Why `Decimal`?

In most languages, 0.1 + 0.2 is 0.30000000000000004. Computers count in halves, quarters and
eighths, and a tenth has no exact form there. For money that is not acceptable, so Mango uses
`Decimal`, which counts in tenths like you do. Statistics like volatility use ordinary numbers,
because a guess does not need exact cents.

## The engine

![The engine](../uml/03-engine.png)

`engine.py` is the longest file. Do not read it from the top. Start at `submit`, and follow the
calls: `_enter` → `_check` → `_route`, then `on_report` → `_on_fill`. That is the whole path of
an order, on about four pages.

Look at `Venue` in the picture. It says what a place that fills orders must be able to do:
`submit`, `cancel`, `amend`, `restore`. The simulated exchange does it, and so do the dealers
and Alpaca. The engine does not know which one it is talking to. This is an **interface**, and
it is how you make a large program that can still be changed.

![With a real paper account](../uml/10-alpaca.png)

And this is the difference between a simulated broker and a real one. The real one is far away,
so an answer can get lost. Then the only safe thing is to *ask*, and never to send again blindly.

## The screen

The whole screen is one function of one thing: **screen = f(snapshot)**. Every half second a new
snapshot arrives, and React works out what changed and redraws only that. No code says "add a
row to the table". It says "here is a row for each position", and the rest follows.

`App.tsx` starts everything. `api.ts` holds the connection, and says exactly what shape every
piece of data has. If the server changes a name and the screen does not, `npm run build` fails.
That is what TypeScript is for.

Snapshots come over a **WebSocket**, a line that stays open so that the server can speak first.
Ordinary web requests only go the other way, from the screen to the server. Orders use those.

## Talk to it yourself

Everything the screen can do, you can do from a program. With study mode running, open
http://127.0.0.1:8000/docs for the list. Then save this as `try.py`, anywhere:

```python
import json
import urllib.request
import uuid

SERVER = "http://127.0.0.1:8000"


def get(path):
    return json.load(urllib.request.urlopen(SERVER + path))


def post(path, body):
    request = urllib.request.Request(
        SERVER + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    return json.load(urllib.request.urlopen(request))


for position in get("/api/snapshot")["positions"]:
    if float(position["quantity"]):
        print(position["symbol"], position["quantity"], position["unrealized"])

order = post("/api/orders", {
    "client_order_id": str(uuid.uuid4()),
    "symbol": "AAPL",
    "side": "BUY",
    "type": "MARKET",
    "quantity": "10",
})
print(order["status"], order["average_price"], order["reason"])
```

Run it with `python3 try.py`, and watch the screen. The order appears there at once. You have
just written a trading program.

## Look into the file

Stop Mango first (Ctrl+C). While it runs, it keeps the file locked, so that two copies cannot
write to it at once.

```bash
cd backend && .venv/bin/python -c "
import sqlite3
file = sqlite3.connect('../data/study.db')
for row in file.execute('SELECT seq, kind, body FROM ledger LIMIT 5'):
    print(row)
"
```

The first line is the deposit, the next ones the first trades. This is all Mango knows. The
rest is arithmetic.

## Why there are so many tests

`backend/tests` has 4,600 lines, for a program of 7,300. Each test says one thing that must stay
true:

```bash
cd backend && .venv/bin/pytest -q
```

The most interesting one is `test_random.py`. It throws random orders at the
engine, one after the other, and checks along the way that the books still balance. It finds what nobody thought of.

# Part three: change it

Work on a branch, so that you can throw it away: `git switch -c try`. When you are done,
`git switch main`.

**1. Add a stock.** In `instruments.py`, add a line to `STOCKS`: `"KO": ("Coca-Cola", 62.0),`.
In `market_data.py`, give it a step size in `STEP_VOL`: `"KO": 1e-4,`. Start in study mode.
It is in the list, it moves, and you can buy it. What happens to it if you leave the second line out?
(All other prices change too, because they take their random steps in turn. So the account no longer
matches the books until you undo it.)

<details><summary>Answer</summary>

It appears, but its price never moves. `tick` only moves what is in `STEP_VOL`.

</details>

**2. A number at the top.** In `App.tsx`, find `const stats`. Add
`["Margin to hold", money(funds.maintenance)],` as the last line of the list. Run `npm run build`
in `frontend`, and load the page again.

**3. Break it on purpose.** In `positions.py`, change `cost / total` to `cost / fill.quantity`.
Run the tests. How many fail? Read the first message. Then undo it with
`git checkout backend/ems/positions.py`.

**4. A friendlier refusal.** In `risk.py`, find `is over the`. Make the message also say how much
would have been allowed. Try it with 200,000 AAPL.

**5. Harder: a new order check.** Refuse any stock order for more than 10% of equity. Where does
it belong, what does it need to know, and what should happen when someone wants to *close* a
large position?

<details><summary>Answer</summary>

Next to `_check_margin` in `engine.py`, because `self.funds().equity` is there. Compare
`before` and `after` as the others do, so that closing is always allowed. And write the test
first.

</details>

## Check yourself

**1.** You close the browser with a stop in place. Does it still work? And if you stop the
server?

<details><summary>Answer</summary>

Closing the browser changes nothing. Without the server **nobody watches the stop**. It
carries on when you start it again, at the price of that moment.

</details>

**2.** Why are positions not saved?

<details><summary>Answer</summary>

They are the result of the fills. If both were saved, they could disagree, and nobody could
say which is right.

</details>

**3.** Why does the order get its id from the screen and not from the server?

<details><summary>Answer</summary>

If the first answer gets lost, the screen must be able to say "the same one again". Only the
sender can know that.

</details>

**4.** Two orders for $600,000 of the same stock wait at a limit. The largest position is
$1 million. Why is the second one refused, although you hold nothing yet?

<details><summary>Answer</summary>

Both could fill. The checks use the worst case.

</details>

Next: [the Rust book](10-rust.md)
