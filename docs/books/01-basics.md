# 1. The basics

Read this one first. It needs no knowledge of finance. By the end you can read every number
at the top of Mango, place an order on purpose, and say what you made or lost and why.

**Start Mango in study mode** and keep it open next to you:

```bash
cd backend && .venv/bin/python -m ems --study
```

It opens an account with two months of made-up trades, stopped at 11:30 on 23 December 2026.
Every number in these books comes from there. Prices start moving at once, so yours will be a
little different after a few seconds. Nothing you do can break anything: it is made fresh
each time you start it.

## A market is a list of offers

A market is a place where people say at what price they would buy, and others say at what
price they would sell. The highest price anyone will pay is the **bid**. The lowest price
anyone will accept is the **ask**. In between is a small gap, the **spread**.

| | Apple, at 11:30 |
|---|---|
| Bid: you can sell here | 243.63 |
| Ask: you can buy here | 243.64 |
| Spread | 0.01 |

You always get the worse side: buy at the ask, sell at the bid. If you bought 1,000 shares and
sold them again in the same second you would lose $10.00. That is the price of
being able to trade right now, and it goes to whoever was waiting.

Halfway between them is the **mid**, 243.635. Mango uses the mid to say what a thing is worth,
because it favours neither side.

Next to the prices are **sizes**: 444 × 281 means 444 shares wanted at the bid and 281 offered
at the ask. Want more than 281? The rest comes at a worse price. That is called **slippage**.

> **In Mango.** Top left, the *Stocks* tab. Click a bid to get a sell ticket, or an ask to get
> a buy ticket. The ticket on the right always shows both prices.

## Buying and selling: long and short

If you own something, you are **long**: you gain when it rises. You can also sell something you
do not have, by borrowing it first. Then you are **short**: you gain when it falls, because you
buy it back cheaper. Mango shows a short as a negative quantity.

| | It rises 1 | It falls 1 |
|---|---|---|
| Long 100 | +100 | −100 |
| Short 100 | −100 | +100 |

One formula covers both, and nearly every product in these books:

> **Profit = quantity × (price now − price paid)**, with a negative quantity if you are short.

Two real ones from the account:

- Long 2,000 Exxon from 111.285405 to 113.85059: 2,000 × 2.565185 =
  **+$5,130.37**
- Short 500 Tesla from 372.28 to 390.00764: −500 × 17.72764 =
  **−$8,863.82**

## Realized and unrealized

While you hold something, its gain is only on paper: **unrealized**. It changes with every
price. Once you sell, it is **realized** and stays.

**P&L** is short for profit and loss. In Mango:

> **P&L = unrealized + realized + interest − fees**

When you buy the same thing twice at different prices, Mango keeps one **average price**. Buy
100 at 10 and 100 at 12 and your average is 11. Selling does not change the average of what is
left; it only turns part of the paper gain into a real one.

> **In Mango.** The *Positions* tab: Average, Mark (the price now), Unrealized, Realized. Try
> it on Exxon (XOM): the quantity is 0, so nothing is unrealized, and the realized gain stays.

## Order types: how to ask

| Type | What it says | Good | Bad |
|---|---|---|---|
| **Market** | Now, at whatever price | It fills | You do not choose the price |
| **Limit** | At this price or better | You choose the price | It may never fill |
| **Stop** | If it gets this bad, get me out | Limits a loss | Fills at the next price, which can be far worse |

**Time in force** says how long an order lives: until you cancel it, for today only, or right
now. *Immediate or cancel* takes what is there and drops the rest. *Fill or kill* takes
everything or nothing.

A stop is not a promise. The account shows why. A crude oil trade had its stop at 65.91. The
market was closed overnight and opened lower, so it was sold at **65.75**. That is a **gap**.
On 5 contracts of 1,000 barrels the gap cost $800 extra.

## The numbers along the top

<img src="../screens/stocks-1-screen.png" alt="The whole screen of Mango" width="900">

| Number | Means |
|---|---|
| **Today** | What you made or lost since the last trading day ended |
| **Total P&L** | The same, since the account began |
| **Equity** | What you would have if you closed everything at the mid |
| **Available** | Equity that is not tied up as margin, so what you can still use |
| **Gross exposure** | Everything you hold, long and short, added up without signs |
| **Stock delta** | How many dollars of stocks your account behaves like |
| **Net DV01** | What you gain if all interest rates fall by 0.01% |

Equity has a simple check: paid in, plus everything made.
$11,500,000 + about $204,000 = about $11,704,000.

The last two sum up a lot in one number, and you get to them in books 3 and 5.

## Leverage: more than you have

Look again. Equity is $11.7 million, but gross exposure is $33.2 million. The account holds
2.8 times what it owns. That is **leverage**. It multiplies gains, and
losses by just as much.

It works because the broker does not ask for the full price, only for a deposit called
**margin**. Two kinds matter:

- **Margin to open** (initial): needed to start a position.
- **Margin to hold** (maintenance): needed to keep it. If your equity falls below it, you get
  a **margin call**: add money or close something.

| | Margin to open in Mango | So $1,000 can carry |
|---|---|---|
| Stocks | 50% | $2,000 |
| Crude oil future | 10% | $10,000 |
| S&P 500 future | 8% | $12,500 |
| Currencies | 3% | $33,333 |
| 10-year note future | 2% | $50,000 |

At 50 times, a move of 2% against you takes all of your deposit. This, more than bad ideas, is
how traders go broke.

## Basis points

Interest rates move in small steps, so people count in hundredths of a percent. One **basis
point** (bp) is 0.01%. From 4.00% to 4.25% is 25 bp. You need this in books 5, 6 and 7.

## Compounding, in one minute

$100 growing 7% a year is $196.72 after 10 years, not $170, because the gains earn
gains. To see how long doubling takes, divide 72 by the rate: 72 / 7 is about 10 years. The
same force works against you on borrowed money. At 5.5%, a debt doubles in
13 years.

## Try it in Mango

1. Click the ask of AAPL. Set the quantity to 100. Before you press Buy, write down what you
   expect the average price and the fee to be. Then buy, and look at *Fills*.
2. Buy 5,000 AAPL at the market. Is the price worse than the ask you saw? By how much?
3. Place a limit order to buy 100 AAPL one dollar below the price. Find it in *Orders*. Click
   *Amend*, and raise it to the ask. What happens?
4. Try to buy 200,000 AAPL. Read why it is refused.
5. Press `?` and learn three keys.

## Check yourself

**1.** You buy 300 at 50.00 and 100 at 54.00. What is your average?

<details><summary>Answer</summary>

(300 × 50 + 100 × 54) / 400 = **$51.00**.

</details>

**2.** You then sell 200 at 55. What is realized, and what is the average of the rest?

<details><summary>Answer</summary>

200 × (55 − 51) = **$800** realized. The average of the other 200 is still **$51**.

</details>

**3.** You are short 50 at 120 and it is at 110. Are you up or down?

<details><summary>Answer</summary>

−50 × (110 − 120) = **+$500**. You sold high and can buy back lower.

</details>

**4.** You put $10,000 down on a position worth $200,000. It falls 3%. What is left of your
$10,000?

<details><summary>Answer</summary>

3% of 200,000 is $6,000, so **$4,000** is left. A small move took 60% of your money.

</details>

**5.** Why is a limit order to buy *above* the ask filled at once?

<details><summary>Answer</summary>

It says "this price or better", and the ask is better. You pay the ask, not your limit.

</details>

## Words

**Bid / ask** best price to sell at / to buy at. **Spread** the gap between them. **Mid**
halfway. **Long / short** you gain when it rises / falls. **Fill** a trade that happened.
**Slippage** a worse price because of your size or the time it took. **Margin** the deposit.
**Leverage** holding more than you own. **Equity** what is really yours. **bp** 0.01%.

Next: [Stocks](02-stocks.md)
