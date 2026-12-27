# 11. Risk and margin

The books before this one were about making money. This one is about keeping it, which is what
separates people who trade for a month from people who trade for twenty years. It uses
everything from books 1 to 8, on one account.

## What the account really holds

There are 33 open positions. Nobody can keep that in their head. So you squeeze it into a few
numbers:

| Number | Now | Says |
|---|---|---|
| **Stock delta** | $934,705 | It moves like $935,000 of stocks |
| **Net DV01** | $6,961 | It gains that if all yields fall 1 bp |
| **Vega**, by stock | *Positions* | What a more nervous market does |
| **Currencies** | *Cash and margin* | −304 million yen is the big one |

What is the real bet? Compare one bad day of each: stocks down 1% costs
$9,347, yields up 10 bp costs $69,610. **This is a bond account with some stocks on
top.** The list of 33 positions does not tell you that. The numbers do.

## Value at risk

> **"19 days in 20, you lose less than $76,300."**

That is **value at risk** (VaR), at 95%, for one day. Mango makes up 5,000 days with typical
price swings, works out what each would do to every position, and sorts the results. The 250th
worst is the number.

![Made-up days, sorted](charts/risk-days.png)

<img src="../screens/account-4-stress.png" alt="Value at risk and stress tests" width="900">

Read it properly:

- 19 days in 20 are better. So **about one day a month is worse**. That is not a failure of the
  number, it is what it means.
- It does not say how *much* worse. The second number, 99%, is about $107,300, and the average
  of the worst one in a hundred is about $122,100. That average is called **expected
  shortfall**, and says more than VaR does.
- It assumes tomorrow is a typical day. In a crisis it is not.

**Check it.** From 21 October to 23 December, how many days lost more than $76,300? In
45 days you would expect two. *Performance* → *By day* shows exactly two: 3 November
(−$139,203) and 16 December (−$89,360). And see how far beyond the number the first one went.

## Holding different things

Alone, the parts would lose this much on their 1 in 20 day:

| Stocks | Options | Futures | Bonds | Repo | Yields | Forex | **Sum** | **Really** |
|---|---|---|---|---|---|---|---|---|
| 44,964 | 3,564 | 16,902 | 60,777 | 282 | 1,171 | 17,942 | 145,602 | **76,324** |

About $69,300 just disappears, because not everything goes
wrong on the same day. This is **diversification**, sometimes called the only free lunch in
finance.

![Risk left when you divide the money](charts/risk-diversify.png)

But read the middle line. Stocks partly move together, so after about 15 of them, more do not
help. Ten technology stocks are nearly one stock. And in a crash everything moves together, just
when you need it not to.

## Stress tests

VaR asks "what is a normal bad day?". A **stress test** asks "what if *this* happens?"

| | The account | Why |
|---|---|---|
| Stocks −10% | −$71,600 | Stocks lose 204,400, but the short futures and the puts bring back 132,800 |
| Yields +1% | **−$681,000** | The bonds. This is the one to fear |
| Oil −30% | +$40,200 | Short crude |
| Dollar +10% | +$185,900 | Long dollars against yen and euros |
| Crisis | +$726,900 | Yields fall in it, and bonds rise |

Look at the last two lines together with the second. The account makes money in a crisis *if
yields fall*, as they did in 2008. In 2022 stocks fell **and** yields rose. Try that: the saved
*Bad week* has stocks −7% and yields +0.30%, and costs $257,733.

> **A stress test is only as good as your imagination.** Ask what would hurt *this* account, not
> what is in the news.

## Limits

Mango checks every order before it goes out. These are the starting values, and you can change
them under *Risk limits*:

| Limit | Example | Protects from |
|---|---|---|
| Value of one order | $1 million for stocks | An extra zero |
| Position in one thing | $3 million for stocks | Too much of one idea |
| How far a limit may be from the market | 5% for stocks | A wrong price |
| Everything together | $100 million | Too much leverage |
| All DV01 | $75,000 | Too much rate risk |
| Loss in a day | $500,000 | Yourself, on a bad day |

The account once ordered 200,000 Apple instead of 200. It was refused: *over the $1,000,000
limit*. In 2012 Knight Capital had no such check on a faulty program and lost $440 million in 45
minutes.

The last limit is for people, not machines. After a big loss, people take larger risks to get
back to even. So at that point Mango only lets you close positions, until the next day.

<img src="../screens/account-3-risk.png" alt="Risk limits" width="900">

## Margin, step by step

| | | |
|---|---|---|
| Equity | $11,705,275 | What is really yours |
| Margin to open | $2,903,765 | The deposit for everything you hold |
| **Available** | **$8,801,510** | For new trades |
| Margin to hold | $2,068,826 | Below this: margin call |

So equity could fall by $9,636,449 before the margin call. With yields up 1% it
loses 681,000. The account is far from trouble, although it holds three times what it owns.
Leverage alone does not say how risky something is: $22,178,284 of mostly short bonds can
be calmer than $2 million of Tesla.

**The spiral.** Falling prices → less equity → margin call → you sell at a bad price → prices
fall further. You avoid it in one way only: hold less than you may.

## How much on one idea?

Three rules that work together:

1. **Risk 1% or less** of your equity on one idea, measured at the stop.
2. **Ideas that move together count as one.** Long Apple, Nvidia, QQQ and Google is *one* idea.
3. **After a loss, get smaller.** 1% of less is less. It happens by itself if you calculate each
   time.

Suppose you win half of your trades, 1.5 times what you risk, for 100 trades in a row. By
arithmetic you should end up well ahead. Look at what the size does:

| Risk per trade | $100 becomes | After 10 losses in a row |
|---|---|---|
| 1% | $127 | −10% |
| 5% | $286 | −40% |
| 17% | $769 | −84% |
| 30% | $211 | −97% |
| 40% | $13 | −99% |

Same trades, same luck. Up to a point more is more, and then **more risk makes less money**. The
top, near 17%, is called the **Kelly** size. In real life you never know your true odds, so
people stay far below it.

## Your own record

<img src="../screens/account-2-performance.png" alt="Performance" width="900">

- **Winners 55%** alone says nothing (book 2).
- **Won per $1 lost: $3.11.** All gains divided by all losses. Above 1 you make money.
- **Largest fall: −$209,433.** From the highest point to the lowest after it. Ask yourself
  honestly: would you have kept going?
- **40 trades are few.** Toss a coin 40 times, and 22 heads (55%) is nothing special. Two months of
  gains prove very little, about this account or about anyone's.

Write down *why* you make each trade, as this account does. After three months, read the notes
of the losing ones. It is the cheapest teacher there is.

## Try it in Mango

1. *Yields up 1%* costs $681,000. Cut that by more than half with **one** order. Which one? (The
   button *Hedge DV01* shows another way, but by your limits it takes three orders.)
2. *Stress tests*: build the worst week you can imagine and save it with a name.
3. Under *Risk limits*, set the largest stock order to 10,000. Now buy 100 AAPL. What does Mango
   say? Set it back.
4. Set an alert on yourself: *Alerts*, *Today's result*, −50,000.
5. *Close all…* and read the list before you confirm. In study mode, do it: how much did getting
   out cost?

## Check yourself

**1.** VaR 95% is $10,000. You lost $14,000 today. Is the model broken?

<details><summary>Answer</summary>

No. It should happen about once a month. If it happens every week, it is broken.

</details>

**2.** Two trades with a VaR of $10,000 each. What is it together?

<details><summary>Answer</summary>

Between almost 0 (one hedges the other) and **$20,000** (the same bet). If they have nothing
in common, about 10,000 × √2 = $14,142.

</details>

**3.** Equity $100,000, margin to hold $60,000, stock delta $400,000. What fall in stocks brings
a margin call?

<details><summary>Answer</summary>

About 40,000 / 400,000 = **10%**. A bit less, as the margin itself falls with prices.

</details>

**4.** Which is riskier: 10 million of 2-year bonds, or 1 million of stocks?

<details><summary>Answer</summary>

The bond has a DV01 of about 1,820. A bad day of 10 bp is $18,200. Stocks down 2% is $20,000.
**About the same**, though one is ten times the size.

</details>

## In Rust

[`rust/src/risk.rs`](../../rust/src/risk.rs) makes up its own days, with its own random numbers,
and finds the 95% and 99% loss. Run `cargo run --example risk`.

Back to the [list of books](README.md)
