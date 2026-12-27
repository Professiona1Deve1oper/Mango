# 3. Options

An **option** is a right you can buy: to buy or sell something at a fixed price, up to a fixed
day. Options let you say things you cannot say with shares: "it will rise, but not above 155",
"something big will happen, I do not know which way", or "I want insurance". This is the
longest book in the set, because options are the richest product. Take it in three sittings.

![The life of an option](../uml/instruments/options-0-life.png)

# Part one: what an option is

## Four words

> **AAPL 270115 235C** at 11.93

- **Underlying:** Apple shares.
- **Expiry:** 15 January 2027. After that day it is gone.
- **Strike:** 235, the fixed price.
- **C for call:** the right to *buy*. P for **put** is the right to *sell*.
- **Premium:** 11.93, what the right costs, for each share.

One contract covers **100 shares**. So it costs $1,193, and controls shares worth about
$24,338.

## What it is worth on the last day

On the last day it is simple. The right to buy at 235 is worth:

- **15**, if the stock is at 250, because you buy at 235 what sells for 250.
- **0**, if the stock is at 220. Nobody uses a right to pay too much.

> **Call at expiry = stock − strike, but never below 0**
>
> **Put at expiry = strike − stock, but never below 0**

If you bought it, your worst case is losing the premium. If you sold it, you *received* the
premium, and carry the other side.

![The four basic positions](charts/options-four.png)

In the pictures the strike is 100 and the premium 5. Look at the bottom row. The seller can
make 5 at most, and can lose far more. Selling options wins often and small, and loses seldom
and big. Anyone who shows you a 90% win rate with options is probably selling them.

**Breaks even:** a call at strike + premium, a put at strike − premium. The AAPL call needs
246.93 on the last day for you to get your money back.

## In, at and out of the money

- **In the money:** using it now would pay. A 235 call with the stock at 243.
- **At the money:** strike and price are about the same.
- **Out of the money:** using it now would not pay. A 250 call with the stock at 243.

The part you would get by using it now is **intrinsic value**. All the rest is **time value**:
what people pay because things can still change. For our call: 243.38 − 235 = 8.38 intrinsic,
and 11.905 − 8.38 = 3.52 time value.

> **In Mango.** The *Options* tab is an **option chain**: calls on the left, strikes down the
> middle, puts on the right. The shaded half is in the money.

<img src="../screens/options-1-chain.png" alt="The option chain for Apple" width="900">

## On expiry day

Mango does what a broker does. An option in the money is **exercised**: you get the shares at
the strike. If you sold it, you are **assigned**: you must deliver. Out of the money, it
expires worthless.

The account bought 4 calls on QQQ with strike 540 for 20.52, *"in the money call instead of 400
shares"*. On 18 December they were in the money:

![A call that was exercised](../uml/instruments/options-4-exercised-call.png)

It got 400 QQQ at 540. With the premium they cost 560.52 each. At 553.785 that is
−$2,694.00 so far, although the option ended "in the money". **In the money is
not the same as in profit.**

# Part two: what moves the price before expiry

## Time and movement

Before expiry, a call is worth more than its intrinsic value, by an amount that depends on:

1. **Time left.** More time, more can happen.
2. **How much the stock moves.** This is **volatility**, as % a year.

![Value before expiry, and time running out](charts/options-time.png)

The left picture shows the price of a 100 call bending down to the final shape as days pass.
The right one shows time value melting, slowly at first and then fast. With a constant stock,
it falls with the square root of the time left. Four times the time is worth about twice as
much, not four times.

**Volatility to daily moves:** divide by 16. Apple at 27% moves by about
1.7% on a normal day. (There are about 252 trading days in a year, and √252 ≈ 16.)

**Implied volatility** is the volatility that makes the formula give today's price. It is the
market's guess about movement. High means options are expensive. In Mango it is constant for
each stock (Apple 27%, Tesla 55%). In real markets it moves all the time, jumps before company
results, falls right after, and is usually higher for low strikes.

## The formula

Mango uses **Black-Scholes** from 1973. You need not know it by heart, but it is less scary
than its name:

```
call = stock × N(d1) − strike × e^(−rate × years) × N(d2)
```

N(d2) is roughly the chance that the option ends in the money, so the second part is what you
expect to pay, in today's money. The first part is what you expect to get. The value is the
difference.

For our call: stock 243.52, strike 235, 23 days, 27%, 4% interest.

| | Price | Delta | Gamma | Vega | Theta |
|---|---|---|---|---|---|
| 235 call | 12.01 | 0.72 | 0.020 | 0.20 | −0.14 |
| 235 put | 2.90 | −0.28 | 0.020 | 0.20 | −0.11 |

## The Greeks

They answer: *what happens to my option if one thing changes?*

| Greek | If… | This call | Say it as |
|---|---|---|---|
| **Delta** | the stock rises $1 | gains 0.72 | "Moves like 72 shares" |
| **Gamma** | the stock rises $1 | delta grows by 0.020 | "Gets more like shares as it rises" |
| **Vega** | volatility rises one point | gains 0.20 | "Likes nervous markets" |
| **Theta** | a day passes | loses 0.14 | "Costs $14 a day to hold" |

Check delta yourself: with the stock at 244.52 the formula gives
12.75, up from 12.01.

**There is no free lunch between gamma and theta.** If you buy options you gain from movement
(gamma) and pay for it every day (theta). If you sell them, the reverse. Options are a bet on
whether the stock moves *more or less than the price assumes*, not only on direction.

> **In Mango.** *Positions*, at the bottom: *Shares and options together* adds it all up for
> each stock.

<img src="../screens/options-4-by-stock.png" alt="Shares and options on each stock together" width="900">

Read the first line. The account has 100 Apple shares and is short one 235 call. The shares
move like 100, the sold call takes away 72, so together they **move like 28**. It makes $13.79
from each day that passes, and loses $20.43 if volatility rises a point.

## Put and call are tied together

Buying a call and selling a put, both with strike 235, always leaves you buying at 235. So:

> **Call − put = stock − strike in today's money**

12.01 − 2.90 = 9.11, and 243.52 −
234.41 = 9.11. If this did not
hold, someone could make money without risk, and would, until it did. It is called **put-call
parity**.

# Part three: putting them together

![Three shapes from the account](charts/options-spreads.png)

## Covered call: paid to wait

*"Covered call: paid to wait."* The account owned 1,000 Apple from 229.92 and sold 5 calls
(500 shares) with strike 235 for 5.19.

![A covered call that was assigned](../uml/instruments/options-1-covered-call.png)

- Received: 500 × 5.19 = **$2,595.00**.
- Apple ended near 248, so the 500 shares had to be sold at 235.
- Gain on them: 500 × (235 − 229.91526) = $2,542.37.
- Together $5,137.37. Without the call, selling at 248 would have made
  about $9,042.

Was it a mistake? No. It was a price for certainty. If Apple had stood still, the call would
have made the difference. You give up the top, and are paid for it.

## Call spread: cheaper, with a cap

*"Bull call spread: cheaper than the call alone, with a cap."* Ten times: buy the NVDA 145 call
at 5.69, sell the 155 call at 2.43.

![A call spread](../uml/instruments/options-2-call-spread.png)

| | |
|---|---|
| Cost | (5.69 − 2.43) × 1,000 = $3,260 |
| Most it can lose | the same $3,260 |
| Most it can be worth | (155 − 145) × 1,000 = $10,000 |
| Most it can make | $6,740 |
| Breaks even at | 145 + 3.26 = 148.26 |

Nvidia ended above 155. The account bought 1,000 at 145 and sold 1,000 at 155:
**+$6,740** before fees, the best option trade in the book.

## Iron condor: paid if nothing happens

*"Paid if SPY stays in its range."* Four options, five of each: sell the 600 put and the 620
call, and buy the 590 put and the 630 call as protection.

![An iron condor](../uml/instruments/options-3-iron-condor.png)

- Received: (3.06 + 4.80 − 1.21 − 2.19) × 500 = **$2,230**.
- Most it can lose: (10 − 4.46) × 500 = $2,770.
- Breaks even at 600 − 4.46 = 595.54 and 620 + 4.46 = 624.46.

SPY stayed inside. All four expired worthless, and the account kept it all. But look at the
odds you need: risking 2,770 to make 2,230 only pays if you win more than
55% of the time.

<img src="../screens/options-2-iron-condor.png" alt="Building an iron condor" width="900">

> **In Mango.** *Options* → *Trade a spread…*. Choose a kind and strikes. You see what you pay
> or receive, the most you can make and lose, where it breaks even, and the chart. All parts
> are sent together, so you are never left with half of it.

## Straddle: something will happen

*"Something will happen, not sure which way."* Buy the Tesla 370 call at 20.76 **and** the 370
put at 19.14. You pay 39.90, so Tesla must end below 330.1 or above
409.9.

Tesla did rise, by about 23 dollars in 11 days. Sold for 29.82 + 5.46 = 35.28:
300 × (35.28 − 39.90) = **−$1,386**. The direction did not matter, the size
of the move did, and it was too small for the price. That is theta at work.

## Insurance: a protective put

*"Insurance for the 800 SPY."* Eight 590 puts at 4.07 cost $3,256. SPY did not fall and
they expired worthless. That is what insurance does in a good year. If SPY had fallen to 540,
each put would have paid 50, or $40,000.

## Selling a put: paid to maybe buy

*"Paid to maybe buy NVDA lower."* Three 160 puts sold at 5.86. Nvidia fell well below 160 and
the account had to buy 300 at 160. With the premium, its real price is 160 − 5.86 = 154.14. At
144.165 that is −$2,992.50 so far. Selling puts feels like free money, until
the day it buys you a falling stock.

## Which one, when?

| You think | Movement is cheap | Movement is expensive |
|---|---|---|
| It rises | Buy a call | Call spread, or sell a put |
| It falls | Buy a put | Put spread |
| It moves a lot | Straddle | Butterfly turned around |
| It stands still | | Iron condor, covered call |

## Margin for sold options

A bought option is paid in full and needs no margin. A sold one can lose a lot, so it needs 20%
of the stock's value, less what it is out of the money, and at least 10%. If something you hold
limits the loss, such as shares or another option, you need less. That is why the spread is
cheaper to hold than its sold half alone.

## Try it in Mango

1. Find an at-the-money AAPL call for each of the two expiries. How much more does the later one
   cost? Compare with the square root rule.
2. *Trade a spread…*, SPY, *Call spread*. Move the higher strike one step up. What happens to the
   cost, the most you can make, and where it breaks even?
3. *Positions* → *What if…* on TSLA. Move the date to today and then to expiry. Raise volatility by 10
   points. Which of your options causes the difference?
4. Press *Roll…* on the short AAPL call. What would you receive for moving it a month later?
5. *Settlements* → *Coming up*. Which options would be exercised on 15 January at today's
   prices, and how many shares would you get or lose?

<img src="../screens/options-5-what-if.png" alt="What if Tesla moved" width="700">

## Check yourself

**1.** You buy a 600 put at 10.65. SPY ends at 580. What did one contract make?

<details><summary>Answer</summary>

(600 − 580 − 10.65) × 100 = **+$935**.

</details>

**2.** An option has delta 0.30. You own 5 contracts. How many shares does it move like?

<details><summary>Answer</summary>

0.30 × 500 = **150 shares**.

</details>

**3.** You sold a call for 4 and the stock did nothing for a week. It is now at 3.20. Did you
gain?

<details><summary>Answer</summary>

Yes, 0.80 × 100 = **$80** for each contract. Time value melted, and you are the seller.

</details>

**4.** The TSLA butterfly in the account: buy 370 at 30.83 and 390 at 20.50, sell two 380 at
25.25. What does it cost for each set, and what is the most it can be worth?

<details><summary>Answer</summary>

30.83 + 20.50 − 50.50 = **0.83**, so $83. At 380 on the last day it is worth 10, so
$1,000. Cheap, because it only pays close to 380.

</details>

**5.** Why might a call *lose* money on a day the stock rises?

<details><summary>Answer</summary>

Because time passed or implied volatility fell by more than delta gained. It happens most
often the day after company results.

</details>

## In Rust

[`rust/src/option.rs`](../../rust/src/option.rs) has the formula, all the Greeks and the
break-evens of any combination. Try your own numbers, as stock, strike, days and volatility:

```bash
cargo run --example options -- 250 240 30 25
```

Next: [Futures](04-futures.md)
