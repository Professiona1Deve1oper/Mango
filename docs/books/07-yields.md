# 7. Yields

In book 5 you traded bonds, and their prices moved the opposite way to yields. In this book you
trade **the yield itself**. It is a short one, because you know most of it already. The new part
is the curve, and what it says about the future.

![The life of a yield future](../uml/instruments/yields-0-life.png)

## The yield curve

Ask the US government for a loan rate and it answers with a question: for how long? Draw the
yield for each length and you have the **yield curve**.

<img src="../screens/yields-2-curve.png" alt="The yield curve in Mango" width="900">

| 2 years | 5 years | 10 years | 30 years |
|---|---|---|---|
| 3.42% | 3.59% | 3.98% | 4.40% |

It usually rises. If you lock up money for 30 years, you want more, because more can go wrong.

![Three shapes](charts/yields-curves.png)

- **Normal**, rising: all as usual.
- **Flat**: people are unsure.
- **Inverted**, falling: short loans pay more than long ones. People expect the central bank to
  cut rates, which it mostly does when things go badly. Most US recessions since the 1960s
  came after an inverted curve. But it can take two years, and in 2022 it inverted without a
  recession soon after. It is a warning, not a clock.

**What the curve expects.** One year at 4% and the next year at an unknown rate must be worth
the same as two years at 3.5%. So the unknown one is about 2 × 3.5 − 4 = **3%**. That is a
**forward rate**. The curve says "3% in a year", without anybody saying it aloud.

## How curves move

| Move | What happens | Who gains |
|---|---|---|
| **Parallel** up / down | All together | Short / long bonds |
| **Steepening** | The gap between short and long grows | A steepener: long short bonds, short long ones |
| **Flattening** | The gap shrinks | The opposite, a flattener |

**2s10s** is the usual measure: the 10-year less the 2-year. Here 3.98 − 3.42 = **56 bp**.

> **In Mango.** *Stress tests* has *Long yields up, short down* and the opposite, and a field
> *10y over 2y yields bp* to try your own.

## The yield future

**10YZ6** is a future on the 10-year yield. At 3.974 the price *is* the yield, 3.974%.

> **Profit = contracts × basis points × $10**

That is all. No coupons, no accrued interest, no price that moves the other way. If you think
yields will rise, you **buy**. The quantity says it clearly: one contract is $10 a basis point.

<img src="../screens/yields-3-ticket.png" alt="The ticket: DV01 below zero" width="330">

Look at *DV01* on the ticket: −$100 for 10 contracts. DV01 is what you gain when yields
*fall*, and here you lose. Buying yields is like selling bonds.

## Four trades

| | | Entry | Exit | Basis points | Result |
|---|---|---|---|---|---|
| Yields up | 20 × 10YV6 | 4.106 | 4.120 | +1.4 | +$280 |
| Yields down, to expiry | −30 × 10YX6 | 4.205 | 4.0125 | −19.25 | +$5,775 |
| Yields up again | 15 × 10YZ6 | 4.009 | 4.028 | +1.9 | +$285 |
| With a target | 10 × 10YF7 | 3.937 | 4.187 | +25.0 | +$2,500 |

**The first** shows how thin small moves are. 1.4 bp made $280, and the fees were $20. If you
trade for a basis point, count the costs before anything else.

![Yields up](../uml/instruments/yields-1-long.png)

**The second** was held to the end. On the last day of the month the contract settles at the
yield itself, in cash.

![Yields down, to expiry](../uml/instruments/yields-2-to-expiry.png)

**The fourth** had a target at 4.173. The market opened above it one morning, so it was sold at
4.187. A gap in your favour, for once:

![With a target](../uml/instruments/yields-3-target.png)

## The same idea, two ways

You think the 10-year yield will fall by 10 bp. You can:

| | Bond | Yield future |
|---|---|---|
| Trade | Buy 1,000,000 of the 10-year | Sell 81 × 10YZ6 |
| DV01 | $812 | $810 |
| If it falls 10 bp | about +$8,120 | +$8,100 |
| Ties up | about $50,098 margin, and you pay for the bond | $32,234 margin |
| Also | Earns the coupon, costs funding | Nothing else |
| Ends | In 2036 | At the end of the month |

Which is better? For a view of a few weeks, the future. To earn interest, the bond.

## Hedging bonds with it

The 5 million 10-year in the account has a DV01 of $4,009. To protect it, **buy**
401 contracts: 401 × $10 = $4,010. If yields rise 20 bp, the bond loses about
$80,180 and the futures make $80,200.

But is a 30-year protected as well, with enough 10-year futures? Only if both yields move alike.
That is why Mango shows rate risk by maturity, and warns: *A total near zero can still lose
money when short and long yields move apart.*

## A steepener by the numbers

From book 5: long 10 million of the 2-year, with a DV01 of about $1,820.

| | 2-year | 30-year | Together |
|---|---|---|---|
| Both up 10 bp | −18,200 | +18,200 | 0 |
| 30-year up 10 bp | 0 | +18,200 | **+18,200** |
| 30-year down 10 bp | 0 | −18,200 | **−18,200** |

(With exactly equal DV01. The account's own 1 million of the 30-year is a little less.) You
have removed the question "up or down?" and kept only "wider or narrower?".

## Try it in Mango

1. Read the curve on the *Yields* tab. What is 2s10s now?
2. Sell 10 × 10YF7 with a stop 5 bp above and a target 10 bp below. How much do you lose at the
   stop, and how much do you make at the target?
3. In *Stress tests*, type 25 in *Yields bp*, and press *Run*. Then clear it and type 25 in
   *10y over 2y yields bp*. Which hurts more, and why?
4. In *Compare…*, put 10YZ6 next to UST 10Y Nov36. What do you see?

## Check yourself

**1.** Short 12 × 10YZ6 at 3.974, now 3.9815. What is the result?

<details><summary>Answer</summary>

−12 × 0.75 bp × $10 = **−$90.00**.

</details>

**2.** The 2-year is at 4.8% and the 10-year at 4.2%. What shape is it, and what does it hint at?

<details><summary>Answer</summary>

**Inverted**, by 60 bp. People expect lower rates later, often because they expect a weak
economy.

</details>

**3.** You own bonds with a net DV01 of $6,961. How many contracts make it zero?

<details><summary>Answer</summary>

Buy 6,961 / 10 = about **696**.

</details>

**4.** The 1-year is at 3%, the 2-year at 3.5%. What rate does the curve expect for the second
year?

<details><summary>Answer</summary>

2 × 3.5 − 3 = about **4%**.

</details>

## In Rust

[`rust/src/yields.rs`](../../rust/src/yields.rs) draws the curve and fills in the years between.
Run `cargo run --example yields`.

Next: [Forex](08-forex.md)
