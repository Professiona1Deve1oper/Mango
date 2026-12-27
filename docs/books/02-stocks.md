# 2. Stocks

A **share** is a small piece of a company. This book is about what makes its price move, how
to buy and sell well, how to go short, and above all how much to buy. The account made
**+$55,492** in stocks, with several clear losers among them, and you will see why.

![The life of a stock trade](../uml/instruments/stocks-0-life.png)

## What you own

If a company has 1 billion shares and you hold 1,000, you own a millionth of it. You get a
millionth of its votes and of any **dividend**, which is cash the company pays out. You are
last in line if it fails: lenders are paid first, and usually nothing is left. In return,
there is no limit to what it can become worth.

**Price × number of shares = market value** of the company. A price alone says nothing about
whether a stock is cheap: a $10 share of a company with 10 billion shares costs more, as a
company, than a $500 share of one with 100 million.

Two common yardsticks:

- **Price/earnings (P/E):** price divided by a year's profit for each share. At 243 with
  profits of 8 a share, it is 30: you pay 30 years of today's profits. People do
  that when they expect profits to grow.
- **Dividend yield:** a year's dividend divided by the price. 3 a year at 100 is 3%.

Mango has made-up prices and no company reports or dividends, so you learn these from the news,
not from the app.

## What moves a price

1. **News about the company**, mostly about future profits. The price already holds what
   everybody expects, so good news can push it down if people expected better.
2. **Its industry.** Oil falls, and Exxon falls with it.
3. **The whole market.** On most days most stocks move together.
4. **Interest rates.** When safe loans pay more, people pay less for risky profits.

An **ETF** is a basket you buy as one share. Mango has three: **SPY** holds the 500 largest US
companies, **QQQ** the big technology ones, **IWM** 2,000 small ones.

> **In Mango.** Choose AAPL, press *1 week*, then *Compare…* and pick SPY. The chart shows how
> alike they were.

<img src="../screens/stocks-5-compare.png" alt="Apple compared with SPY over a week" width="900">

**Correlation** measures that from −1 (always opposite) through 0 (nothing in common) to 1
(always together). Here it is 0.57: partly together.

## Trade 1: buy, sell part, keep the rest

The account bought 1,000 Apple on 21 October, for this reason, kept as a note on the order:
*"Core holding. Also cover for calls I sell."*

![Buying 1,000, then selling in two parts](../uml/instruments/stocks-1-partial-sale.png)

| Day | What | Held after | Realized |
|---|---|---|---|
| 21 Oct | Buy 1,000 at 229.91526 | 1,000 | |
| 20 Nov | Sell 400 at 248.0758 | 600 | 400 × 18.16054 = +$7,264.22 |
| 23 Nov | Sell 500 at 235.00 | 100 | 500 × 5.08474 = +$2,542.37 |
| | | | **+$9,806.59** |

Why sell 500 at 235 when the price was near 248? Because the account had sold someone the right
to buy at 235. That is a covered call, and book 3 explains it.

Notice the price of the first buy: 229.91526, not a round number. The ask was 229.91, but only
for some of the 1,000. The rest cost a cent more. Mango calls the difference from the mid at
the moment you ordered the **cost** of the trade: here $10.26, plus $5.00 in fees
(half a cent a share). On a $230,000 trade that is tiny. On 200 trades a month it is not.

## Trade 2: a short that went wrong

*"Short: ran up too far, too fast."* The account sold 500 Tesla it did not have at 372.28.

![A short sale of Tesla](../uml/instruments/stocks-2-short.png)

It kept rising, and was bought back at 390.00764, for
**−$8,863.82**. Three things make shorts harder than buying:

- **The loss has no limit.** A stock you own can fall 100% and no more. One you are short can
  double, and then double again.
- **You pay a fee every night** for borrowing the shares. In Mango it is 0.3% a year, typical
  of large stocks. Ones that are hard to find cost far more.
- **A squeeze.** As it rises, others who are short must buy to get out, which pushes it higher.

But this trade did one thing right: it was closed. The loss was
4.8% of the position, not 50%.

## Trade 3: a trailing stop

*"Momentum, with a stop that follows it up."* 1,500 Nvidia at 151.338087. A **trailing stop**
sits a fixed distance under the highest price so far. It moves up and never down.

![Nvidia with a trailing stop](../uml/instruments/stocks-3-trailing-stop.png)

| Sold | At | Result |
|---|---|---|
| 580 | 158.30 | +$4,037.91 |
| 397 | 158.23 | +$2,736.09 |
| 523 | 157.80 | +$3,379.58 |
| **1,500** | | **+$10,153.58** |

Why three sales? When the stop was hit, only 580 were wanted at the best price. Mango sold
those and went on, and the last ones went after the weekend at a lower price.

## The most important page: how much to buy

Most people choose a size first and think about the loss later. Turn it around:

> **Shares = the most you are willing to lose ÷ (price − stop)**

You want to buy Apple at 243.48 and get out at 238. You are willing to lose $1,000.
1,000 / (243.48 − 238) = 182.5, so at most 182 shares. In
the picture it is 179, because the price was ten cents higher at the moment the size was worked
out. Below it, Mango shows what those would lose at the stop now: about $981.

<img src="../screens/stocks-2-ticket-exit.png" alt="A ticket with a target, a stop and the most to lose" width="330">

> **In Mango.** On the ticket, tick *Add a target or stop*. Fill in Target, Stop and *Most to
> lose*. The quantity fills itself in.

A stop close by allows more shares, but normal wobbling will hit it. One further away is hit
less often, but you hold fewer. The loss stays the same, and that is the point.

Why be so careful? Because losses are lopsided:

![The rise needed to recover from a fall](charts/stocks-recovery.png)

A common rule is to risk no more than 1% of your equity on one idea. Then ten bad ones in a
row cost 9.6%, and you can go on.

**The JPMorgan trade** was made like this: 700 at 256.51 with a stop 2% lower. It lost, by
$3,891.74 with fees. **Meta** had no stop. *"Did not work. Out as planned."* cost
$8,611.60, more than twice as much on about the same money. Compare the two in
*Performance*, under *Closed trades*.

## Win rate is not enough

The account won 55% of its closed trades. That alone means nothing. What counts is:

> **Average result = share won × average win − share lost × average loss**

0.55 × $15,736 − 0.45 × $6,176 = about $5,875 a trade. Someone who
wins only 35% of the time, but makes three times what they lose, also comes out ahead:
0.35 × 3 − 0.65 × 1 = +0.40 for each dollar risked.

## Orders for larger sizes

If you want more than the market shows, asking for it all at once moves the price against you.
Mango has four ways around that:

| Execution | What it does | Example in the account |
|---|---|---|
| **Spread over time (TWAP)** | Equal parts, evenly in time | 3,000 IWM in ten parts, average 230.158 |
| **Hide the full size (iceberg)** | Shows a small part, then the next | 1,200 Amazon, 200 at a time |
| **Split over several prices** | A ladder of limits | 5 × 100 Microsoft, one filled |
| **Wait for a price** | Sends nothing until then | Google: waited for 196.01, filled at 195.3572 |

<img src="../screens/stocks-3-ticket-ladder.png" alt="A ladder of five limits" width="330">

The Microsoft ladder shows the weakness of limits. Only one of the five filled, at 442.08, and
then the price fell on: you get filled exactly when it goes against you. That is called
**adverse selection**.

The Google one shows a **gap** in your favour. It waited for 196.01, and the market opened
below that.

## Margin and interest

To open a stock position you need half its value, and a quarter of it to keep it. Buy $100,000
with $50,000 of your own. If the shares fall to a value V, you have V − 50,000, and need V / 4:

V − 50,000 = V / 4, so V = $66,667. A fall of 33% brings the
margin call. And the borrowed half costs 5.5% a year: $2,750.

## Try it in Mango

1. Find why you own Apple: *Fills*, or type AAPL in the search box there. Read the notes.
2. Choose AMZN. Set a stop 3% under the price and *Most to lose* to 2,000. What size does it
   suggest? Move the stop to 1.5%. What happens?
3. Short 200 MSFT. Look at *Cash and margin*: did your cash go up or down? Why?
4. Choose TSLA in *Positions* and press *Change…*. Move the stop up. The new line shows on
   its row.
5. *Basket* → *Rebalance stocks…*. Give AAPL 60% and SPY 40% and see which orders it needs. Do
   not send them.
6. Under *Performance*, find *What has worked*: which holding time did best?

## Check yourself

**1.** You hold 800 SPY from 604.785875, and it is at 610.575. What is your paper gain?

<details><summary>Answer</summary>

800 × 5.789125 = **+$4,631.30**.

</details>

**2.** You have $50,000 and risk 1%. A stock is at 80 and your stop is at 76. How many shares,
and what do they cost?

<details><summary>Answer</summary>

$500 / 4 = **125 shares**, for $10,000.

</details>

**3.** The same, but the stop is at 79.50. What is the danger?

<details><summary>Answer</summary>

$500 / 0.50 = 1,000 shares, for $80,000. That is more than you have, and a gap of 4 dollars
would cost $4,000 instead of $500. **A close stop with a large size turns a gap into a disaster.**

</details>

**4.** Short 700 QQQ at 536.838386, covered at 540.357086. What did it make?

<details><summary>Answer</summary>

−700 × 3.5187 = **−$2,463.09** before fees.
It was a hedge: the stocks the account owned rose over the same days.

</details>

**5.** Win 60% of the time, win $100, lose $200. Would you play?

<details><summary>Answer</summary>

0.6 × 100 − 0.4 × 200 = **−$20** each time. No.

</details>

## In Rust

[`rust/src/position.rs`](../../rust/src/position.rs) keeps an average price and turns gains
from paper to real. [`rust/src/stock.rs`](../../rust/src/stock.rs) has the size rule. Run
`cargo run --example stocks` to see the Apple trade worked out line by line.

Next: [Options](03-options.md)
