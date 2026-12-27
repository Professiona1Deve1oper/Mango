# The Mango books

Learn how markets work, how this app works, and Rust, all from one account with real numbers in
it. They start from zero. Each book has worked trades, pictures, things to try in Mango, and
questions with answers.

| | Book | You learn | PDF |
|---|---|---|---|
| 1 | [The basics](01-basics.md) | Bid and ask, long and short, profit, order types, margin | [PDF](pdf/01-basics.pdf) |
| 2 | [Stocks](02-stocks.md) | How much to buy, shorts, stops, large orders | [PDF](pdf/02-stocks.pdf) |
| 3 | [Options](03-options.md) | Calls and puts, time, the Greeks, spreads | [PDF](pdf/03-options.pdf) |
| 4 | [Futures](04-futures.md) | Contract sizes, daily cash, rolling, hedging | [PDF](pdf/04-futures.pdf) |
| 5 | [Bonds](05-bonds.md) | Price and yield, DV01, dealers, the steepener | [PDF](pdf/05-bonds.pdf) |
| 6 | [Repo](06-repo.md) | Borrowing against bonds, carry, haircuts, specials | [PDF](pdf/06-repo.pdf) |
| 7 | [Yields](07-yields.md) | The curve, and trading a yield itself | [PDF](pdf/07-yields.pdf) |
| 8 | [Forex](08-forex.md) | Pairs, pips, the carry trade, one expensive mistake | [PDF](pdf/08-forex.pdf) |
| 9 | [How Mango works](09-how-mango-works.md) | From your click to a fill, through the code | [PDF](pdf/09-how-mango-works.pdf) |
| 10 | [Rust](10-rust.md) | The language, up to building an exchange | [PDF](pdf/10-rust.pdf) |
| 11 | [Risk and margin](11-risk.md) | Value at risk, stress tests, how much to bet | [PDF](pdf/11-risk.pdf) |

Also here: [diagrams](../uml/README.md) of every part of the app and of 22 trades,
[screenshots](../screens/README.md), and the [Rust programs](../../rust/README.md).

## How to study

**Keep Mango open, in study mode.** It is the account the books are about, at the same moment:

```bash
cd backend && .venv/bin/python -m ems --study
```

On Windows, use `.venv\Scripts\python` in place of `.venv/bin/python`. How to install it is in the
[README](../../README.md#run-it).

**Guess first.** Before you open an answer or press Buy, write down what you expect. Being wrong
teaches you more than reading.

**One book a day is plenty.** A good order:

| Day | Read | Then do |
|---|---|---|
| 1 | Basics | Buy and sell 100 AAPL, and explain your result to the cent |
| 2 | Stocks | Size three trades by risk |
| 3, 4 | Options | Build an iron condor, and say where it breaks even |
| 5 | Futures | Hedge the account with ES |
| 6 | Bonds | Predict what a 10 bp move does, then check |
| 7 | Repo, Yields | Draw the curve by hand, and mark 2s10s |
| 8 | Forex | Find the account's real currency bet |
| 9 | Risk | Halve the account's largest risk with one order |
| 10 | How Mango works | Follow one order through the code |
| 11 on | Rust | A chapter a day, with the playground open |

Only here for the code? Read 1, 2, 9, 10. Only for finance? Skip 9 and 10.

## Please note

Prices, trades and the account are **made up**. Terms of the contracts follow the real
products but are simplified. These books teach how things work. They are not advice on what to
buy, and good results in a simulation say little about real ones.
