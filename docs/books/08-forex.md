# 8. Forex

**Forex** (FX, foreign exchange) is swapping one currency for another. It is the largest market
in the world, open day and night from Monday to Friday. The account **lost $50,971** here, so
this book is mostly about what went wrong.

![The life of a forex trade](../uml/instruments/forex-0-life.png)

## Always two at once

> **EUR/USD 1.0526** means: 1 euro costs 1.0526 dollars.

You cannot buy "a currency". You always swap one for another.

| You | You get | You give |
|---|---|---|
| Buy 100,000 EUR/USD | 100,000 euros | $105,260 |
| Sell 100,000 EUR/USD | $105,260 | 100,000 euros |

The first one is the **base**. The quantity is always in the base. The second is the **quote**
currency, and your profit is in it.

**USD/JPY 147.91**: 1 dollar costs 147.91 yen. If the number rises, the *dollar* rises and the
yen falls. Beginners get this the wrong way round all the time: if you think the yen will gain,
you **sell** USD/JPY.

**A pip** is the usual small step: 0.0001 for most, 0.01 for yen. From 1.0526 to 1.0536 is 10
pips. On 100,000 euros one pip is $10. Mango shows one more digit.

## The sum

> **Profit in the quote currency = quantity × (price now − price then)**

*"Long the euro."* 500,000 at 1.08144, sold in two parts.

![Two sales of euros](../uml/instruments/forex-1-two-sales.png)

| | | |
|---|---|---|
| Sold 300,000 at 1.07722 | 300,000 × −0.00422 | −$1,266.00 |
| Sold 200,000 at 1.07994 | 200,000 × −0.00150 | −$300.00 |
| | | **−$1,566.00** |

In EUR/USD the quote is the dollar, so that is already in dollars.

## Yen: one more step

*"Yen should recover."* So it **sold** 1 million USD/JPY at 150.253664, and closed at 150.399.

![The yen trade](../uml/instruments/forex-2-yen.png)

−1,000,000 × 0.145336 = −145,336 **yen**. In
dollars: / 147.91 = **−$982.57**.

The last step uses the rate *today*. So the result in dollars still changes a little after you
have closed the trade, until you swap the yen. Mango does the same, and that is why a closed
yen trade moves by a few cents.

## Trade 3: a stop

*"Sterling, with a stop."* 400,000 at 1.26342, stopped at 1.2553:

![Sterling, stopped](../uml/instruments/forex-3-stop.png)

400,000 × −0.00812 = **−$3,248**

It was 81.2 pips, or 0.64%. Fine. Now
compare with the next one.

## The trade that cost the most

*"Only on a dip."* It bought 2 million USD/JPY at 151.748, using a limit order. The dip came,
and went on: 147.91 now.

2,000,000 × (147.9145 − 151.748) / 147.9145 = **−$51,834**

That is the whole loss in forex, and a little more. What was different?

| | Sterling | Dollar/yen |
|---|---|---|
| Size | $505,000 | $2,000,000 |
| Stop | yes | **none** |
| Loss | 0.64% | 2.5% |
| | −$3,248 | −$51,834 |

Same account, same month. Not a worse idea: **a bigger size and no plan for being wrong.** If
you remember one thing from this book, take this table.

## Leverage in forex

Currencies move little: half a percent is a normal day. So brokers ask for little margin, 3%
in Mango, and many offer far more leverage. 2 million USD/JPY needed only $60,000. That
felt like a $60,000 trade. It was a $2 million trade.

Regulators in Europe make brokers publish how many private customers lose money at forex and
similar products. It is usually about **three out of four**.

## Why currencies move

1. **Interest rates.** Money goes where it earns more. If the US raises rates and Japan does
   not, the dollar tends to rise against the yen.
2. **Inflation.** Where prices rise fast, the currency loses value over the years.
3. **Trade.** Countries that sell more abroad than they buy have a currency in demand.
4. **Fear.** In a panic, people buy dollars, yen and Swiss francs.

The central bank's *next* decision is in the price already. Only a surprise moves it.

## Forwards and the carry trade

A dollar earns 4%, a yen 0.75%. Could you borrow yen, swap them for dollars and keep the
difference? You can. It is the **carry trade**, and it works until the yen jumps.

You cannot do it *without risk*, though. If you fix the price for swapping back today, you get
the **forward** rate:

> **Forward = price now × (1 + rate of the quote currency) / (1 + rate of the base)**

147.91 × 1.0075 / 1.04 = **143.29** in a year. The dollar is cheaper
later by just what it earned more. Arbitrage again, as with futures.

(Mango does not charge or pay this difference on open currency trades. Real brokers do, every
night. It is called **swap** or rollover.)

## Crosses

EUR/JPY is not in Mango, but you can work it out: 1.0526 × 147.91 = **155.69**
yen for a euro. To own it, buy EUR/USD and buy USD/JPY for the same amount of dollars.

## What do I really hold?

Three open trades hide something. The account is short 750,000 euros, long 600,000 pounds and
long 2 million dollars against yen. What does it hold?

<img src="../screens/forex-3-currencies.png" alt="What the account holds in each currency" width="900">

It owes about 304 million yen, which cost $20,532 for each 1% that the yen rises. The
pounds and euros almost cancel. So the account has one real bet: **against the yen.** Always
look at the sum, not at the list.

> **In Mango.** *Cash and margin* → *Other currencies*.

## Try it in Mango

1. Buy 100,000 EUR/USD. Work out what 10 pips are worth and wait until you see it in *Unrealized*.
2. *Protect…* the USD/JPY position with a stop 1 yen below the price. How much more could it
   lose?
3. Which trade makes the yen line under *Other currencies* zero? Try it. (It is one click in
   *Positions*.)
4. *Stress tests* → *Dollar up 10%*. Which of the three trades gains, and which loses?
5. Compare EUR/USD and GBP/USD over a week. Do they move together?

## Check yourself

**1.** GBP/USD rises from 1.2400 to 1.2475. How many pips, and how much on 600,000?

<details><summary>Answer</summary>

**75 pips**, and 600,000 × 0.0075 = **$4,500**.

</details>

**2.** You think the euro will fall against the dollar. Buy or sell EUR/USD?

<details><summary>Answer</summary>

**Sell.**

</details>

**3.** You are long 1 million USD/JPY at 148 and it goes to 149. What did you make in dollars?

<details><summary>Answer</summary>

1,000,000 yen / 149 = **$6,711**. Not a million!

</details>

**4.** A Japanese company will receive 10 million dollars in three months. What is its risk, and
what can it do?

<details><summary>Answer</summary>

That the dollar falls against the yen. It can **sell USD/JPY** forward for three months and
knows its yen today.

</details>

**5.** How large could the USD/JPY trade have been with a stop 1% away and at most $5,000 to
lose?

<details><summary>Answer</summary>

5,000 / 1% = **$500,000**. A quarter of what it was.

</details>

## In Rust

[`rust/src/forex.rs`](../../rust/src/forex.rs) reads "EUR/USD" safely, and tells you what is
wrong with "EURUSD". Run `cargo run --example forex`.

Next: [How Mango works](09-how-mango-works.md), or first [Risk](11-risk.md)
