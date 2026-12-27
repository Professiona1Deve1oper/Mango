# How Mango is built, in pictures

These are UML diagrams: a common way to draw how software fits together. If they are new to
you, read them in this order. The book [How Mango works](../books/09-how-mango-works.md) walks
through each one.

| | |
|---|---|
| [Parts](01-parts.png) | What runs where, and who talks to whom |
| [Classes](02-classes.png) | The things Mango keeps: instruments, orders, fills, positions |
| [Engine](03-engine.png) | The centre of the program and its helpers |
| [An order](04-order-sequence.png) | Every step from your click to a fill |
| [Order states](05-order-states.png) | What an order can be, and how it changes |
| [Checks](06-checks.png) | What can stop an order |
| [Asking dealers](07-rfq-sequence.png) | How large bond and repo trades are done |
| [A new day](08-new-day.png) | Expiry, coupons, interest |
| [Restart](09-restart.png) | How it remembers everything |
| [Alpaca](10-alpaca.png) | What would happen with a real paper account |
| [Database](11-database.png) | The tables in the file |

## For each kind of instrument

How it lives, then trades from the study account with their real numbers. Yellow is the
instrument, blue the order and its fills, green what happened at the end, and orange what
is left of it.

| | Life | Examples |
|---|---|---|
| Stocks | [life](instruments/stocks-0-life.png) | [selling part](instruments/stocks-1-partial-sale.png), [a short](instruments/stocks-2-short.png), [a trailing stop](instruments/stocks-3-trailing-stop.png) |
| Options | [life](instruments/options-0-life.png) | [covered call](instruments/options-1-covered-call.png), [call spread](instruments/options-2-call-spread.png), [iron condor](instruments/options-3-iron-condor.png), [exercised call](instruments/options-4-exercised-call.png) |
| Futures | [life](instruments/futures-0-life.png) | [in and out](instruments/futures-1-long.png), [to expiry](instruments/futures-2-to-expiry.png), [a roll](instruments/futures-3-roll.png) |
| Bonds | [life](instruments/bonds-0-life.png) | [buying](instruments/bonds-1-buy.png), [through dealers](instruments/bonds-2-dealers.png), [a steepener](instruments/bonds-3-steepener.png) |
| Repo | [life](instruments/repo-0-life.png) | [borrowing](instruments/repo-1-borrow.png), [over a weekend](instruments/repo-2-weekend.png), [a special](instruments/repo-3-special.png) |
| Yields | [life](instruments/yields-0-life.png) | [yields up](instruments/yields-1-long.png), [to expiry](instruments/yields-2-to-expiry.png), [a target](instruments/yields-3-target.png) |
| Forex | [life](instruments/forex-0-life.png) | [two sales](instruments/forex-1-two-sales.png), [yen](instruments/forex-2-yen.png), [a stop](instruments/forex-3-stop.png) |

How to read them: a solid arrow is "calls" or "uses", a dashed arrow in a sequence is an
answer, a filled diamond is "is made of", and a hollow triangle is "is a kind of".

The sources are in `src`. To draw them again after a change, get
[PlantUML](https://plantuml.com/download) and Graphviz, and run this in `docs/uml`:

```bash
java -jar plantuml.jar -tpng -o .. src/*.puml
```

```bash
java -jar plantuml.jar -tpng -o ../../instruments src/instruments/*.puml
```
