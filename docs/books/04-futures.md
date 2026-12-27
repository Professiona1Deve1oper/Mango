# 4. Futures

A **future** is an agreement to buy or sell something on a later day, at a price fixed now.
Nobody pays for it up front. You only put down a deposit, and every evening the day's gain or
loss moves in cash. That makes futures the simplest way to be long or short a whole market, and
the easiest way to lose more than you have. The account made **+$48,580** with them.

![The life of a future](../uml/instruments/futures-0-life.png)

## Where they come from

A farmer will have wheat in autumn. A baker will need it. Today both fear the price. They agree
on one now, and both can plan. That is what a future is for: moving a risk to someone who wants
it less than you do, or does not mind.

Exchanges made it practical. Every contract is the same (size, day, quality), the exchange
stands between both sides so you need not trust a stranger, and you can get out at any time by
doing the opposite trade.

## Three contracts in Mango

| | ES | CL | ZN |
|---|---|---|---|
| Of what | The S&P 500 index | Crude oil | 10-year US Treasury notes |
| One contract | 50 × the index | 1,000 barrels | 1,000 × the price ($100,000 of notes) |
| Smallest step | 0.25 = $12.50 | 0.01 = $10 | 1/64 = $15.625 |
| Price at 11:30 | 6,148.875 | 67.015 | 112.227 |
| **Full value** | **$307,444** | **$67,015** | **$112,227** |
| Deposit | 8% = $24,596 | 10% = $6,702 | 2% = $2,245 |

> **Profit = contracts × (price now − price then) × size of one contract**

Names say what and when. **ESH7** is ES, H for March, 7 for 2027.

| F | G | H | J | K | M | N | Q | U | V | X | Z |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |

<img src="../screens/futures-2-ticket.png" alt="One ES contract" width="330">

Look at *Order value* before you press anything. The quantity says 1 and the value says
$307,506. "Just one" is a lot here.

## Trade 1: in and out

*"Long the S&P with little cash."* 3 ES at 6,021.00, sold nine days later at 6,100.75.

![Three ES, bought and sold](../uml/instruments/futures-1-long.png)

3 × 79.75 × 50 = **+$11,962.50**, less $13.50 in fees.

The index rose 1.32%. The deposit was 3 × 6,021 × 50 × 8% =
$72,252, so the gain on the deposit was 16.6%.
A fall of the same size would have cost as much.

## Cash every evening

A share gives you a paper gain. A future pays in cash, each day. This is **daily settlement**
or marking to market. With made-up evenings in between, it could have gone like this:

| Evening | Close | Cash that day | Total |
|---|---|---|---|
| 1 | 6,034.50 | +$2,025.00 | +$2,025.00 |
| 2 | 6,012.00 | −$3,375.00 | −$1,350.00 |
| 3 | 5,978.25 | −$5,062.50 | −$6,412.50 |
| 4 | 6,041.75 | +$9,525.00 | +$3,112.50 |
| 5 | 6,077.00 | +$5,287.50 | +$8,400.00 |
| 6 | 6,100.75 | +$3,562.50 | **+$11,962.50** |

Being right in the end is not enough. On evening 3 you had to have $6,412 to stay in.
Many good trades die on such an evening.

(In Mango, gains stay part of the position until you close it, and equity counts them at once.
The effect on what you can use is the same.)

## Trade 2: held to the end

*"Crude looks heavy. Holding to expiry."* Short 4 CL at 69.61. On the last day it **settled**
at 67.435.

![Crude, held to expiry](../uml/instruments/futures-2-to-expiry.png)

−4 × (67.435 − 69.61) × 1,000 = **+$8,700**

In Mango, all futures end in cash. In real life ES does, but **real crude is delivered**:
whoever is long on the last day gets barrels, in Cushing, Oklahoma. In April 2020 storage
there was full. Traders who could not take delivery paid others to take their contracts, and
the price closed at **−$37.63**. It is worth knowing which kind you hold.

## Trade 3: rolling

A future ends, but your reason for holding it may not. So you **roll**: close the old contract
and open the next. The account had sold 4 ES as a *"hedge for the stocks"*:

![A hedge, rolled to the next contract](../uml/instruments/futures-3-roll.png)

| | |
|---|---|
| 12 Nov | Sell 4 ESZ6 at 6,213.00 |
| 9 Dec | Buy 4 ESZ6 at 5,971.00: −4 × (5,971 − 6,213) × 50 = **+$48,400** |
| 9 Dec | Sell 3 ESH7 at 6,015.25 |

The new contract was 44.25 higher. Did the account gain that? No. It is a different day in the
future, with a different fair price.

> **In Mango.** *Positions* → *Roll…* on ESH7. It does both halves at once.

<img src="../screens/futures-4-roll.png" alt="The roll form" width="900">

## Why the later one costs more

To own the S&P in three months, you can buy a future, or buy the shares now with borrowed
money. Both must cost the same:

> **Fair price = price now + interest until then − dividends until then**

With SPY at 610.50 (the index is ten times that), interest of 4% and dividends of 1.3% a year,
three months later is 6,105 × (1 + 2.7% × 0.25) = 6,146.21.

If the future were much higher, people would buy shares, sell the future and keep the difference
with no risk. That is **arbitrage**, and it keeps the two together.

- Later contracts higher: **contango**. Normal for indexes, and for oil when there is plenty.
  A long position that keeps rolling slowly loses the difference.
- Later contracts lower: **backwardation**. Common in oil when it is scarce now.

## Hedging: the real use

The account's stocks and options act like $935,000 of stocks, *after* it is already short
3 ES. Suppose you fear January and do not want to sell. One ES is worth about $307,444:

935,000 / 307,444 = 3.04, so **sell 3 more**.

If stocks fall 5%, your holdings lose about $46,750 and the 3 contracts make about
$46,117. If they rise 5%, it is the other way round. You have given up the market's
move, and kept only how your stocks do *compared to* it.

A hedge is never perfect. Your Tesla does not move like the index. What is left over is **basis
risk**.

> **In Mango.** *Positions*, first line: *Hedge stock delta: Sell 3 ESH7…*. It fills in the
> ticket and does not send it.

## Trade 4: the one that hurt

*"Crude again, long, with a stop."* 5 CL at 68.66, stop at 65.91.

5 × (65.75 − 68.66) × 1,000 = **−$14,550**, on a deposit of
$34,330: 42% of it gone, from a 4.2%
move in oil. The stop did its job. The size was too large for the distance: to lose no more than
$5,000 at that stop, it should have been 5,000 / (2.75 × 1,000) = 1.8, so 1
contract.

## Try it in Mango

1. Compare ESH7 and ESM7. How much higher is the later one, and what does that make in % a year?
2. Buy 1 CL at the market. Watch *Unrealized*. How much is one cent?
3. Press *Hedge stock delta*, send the order, and look at *Stock delta* at the top. Then
   look at *Stock sell-off* under *Stress tests*, and compare with what it said before.
4. Put a trailing stop on ESH7 with *Protect…*.
5. *Stress tests*: what would *Oil down 30%* do, and why is it good for this account?

## Check yourself

**1.** Long 2 ZN at 111.00, now 111.50. What is your gain?

<details><summary>Answer</summary>

2 × 0.5 × 1,000 = **$1,000**.

</details>

**2.** You have $30,000. How many ES can you open, and what fall of the index takes it all?

<details><summary>Answer</summary>

The deposit is about $24,600, so **1**. A fall of 30,000 / 50 = **600 points**, or
9.8%. You get a margin call long before that.

</details>

**3.** What does CLH7 mean?

<details><summary>Answer</summary>

Crude oil, March 2027.

</details>

**4.** An airline burns 500,000 barrels a month. Should it buy or sell CL, and how many?

<details><summary>Answer</summary>

**Buy 500.** If oil rises, the future gains what the fuel costs more.

</details>

**5.** Short 3 ESH7 from 6,015.25, now 6,148.875. What is the result?

<details><summary>Answer</summary>

−3 × 133.625 × 50 = **−$20,043.75**. The hedge lost, because the stocks it protects
went up.

</details>

## In Rust

[`rust/src/future.rs`](../../rust/src/future.rs): contracts, ticks, daily cash and hedge size.
Run `cargo run --example futures`.

Next: [Bonds](05-bonds.md)
