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

How to read them: a solid arrow is "calls" or "uses", a dashed arrow in a sequence is an
answer, a filled diamond is "is made of", and a hollow triangle is "is a kind of".

The sources are in `src`. To draw them again after a change, get
[PlantUML](https://plantuml.com/download) and Graphviz, and run this in `docs/uml`:

```bash
java -jar plantuml.jar -tpng -o .. src/*.puml
```
