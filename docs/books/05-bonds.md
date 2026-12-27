# 5. Bonds

A **bond** is a loan you can sell. You lend money to a government or a company, it pays you
interest twice a year, and gives you the money back at the end. The bond market is larger than
the stock market, and decides what your mortgage costs. The account made **+$288,212** here,
more than in everything else together.

Mango has US Treasuries only: loans to the US government, taken as the safest there are. So
there is one thing to think about: **interest rates**.

![The life of a bond](../uml/instruments/bonds-0-life.png)

## The cash of a bond

![Pay 100, receive interest, get 100 back](charts/bonds-cash.png)

> **UST 10Y Aug36**, 4% coupon, at 99.625

- **Face value:** what you get back at the end. You say how much of it you buy: 5,000,000.
- **Coupon:** 4% of the face a year, paid in halves. 5,000,000 × 4% / 2 = $100,000 every
  15 February and 15 August.
- **Maturity:** August 2036, when the loan ends.
- **Price:** for each 100 of face. 99.625 means 5 million of face costs
  $4,981,250.

## Yield: the number that matters

Two bonds with different coupons and prices are hard to compare. The **yield** turns price,
coupon and time into one number: what you earn a year if you hold it to the end.

The key fact of this book:

> **When yields rise, bond prices fall. When yields fall, bond prices rise.**

Why? You own a bond that pays 4%. Tomorrow new ones pay 5%. Nobody will pay 100 for yours. The
price has to fall until a buyer earns 5% on it too.

![Price against yield](charts/bonds-price-yield.png)

Three things to see:

1. At a yield equal to the coupon, the price is 100 (**par**).
2. The 30-year line is much steeper. Its payments are further away, so they change more in
   value.
3. The lines bend. Prices rise more for a fall in yield than they fall for the same rise.
   That is **convexity**, and it is on your side.

## The price is just adding up

A payment in the future is worth less than one today, because money today can earn interest
until then. At 4% a year, paid in halves, 100 in a year is worth 100 / 1.02² =
96.12 today.

A bond is a list of payments. Bring each to today's value and add them up. For a 2-year bond
with a 4% coupon, at a yield of 5%:

| In | Payment | Divided by | Worth today |
|---|---|---|---|
| ½ year | 2 | 1.025 | 1.9512 |
| 1 year | 2 | 1.025² | 1.9036 |
| 1½ years | 2 | 1.025³ | 1.8572 |
| 2 years | 102 | 1.025⁴ | 92.4070 |
| | | | **98.1190** |

Going from price to yield has no formula. The computer guesses a yield, sees whether the price
is too high or low, and corrects the guess. Our bond at 99.625 yields **4.0461%**.

## Accrued interest

The coupon belongs to whoever holds the bond, for the days they held it. If you buy between
two dates, you pay the seller for the days they had. That is **accrued interest**, and it comes
on top of the price.

Bought on 21 October and settled the next day: 68 days since 15 August, out of 184 until
February. 2 × 68 / 184 = 0.7391 for each 100.

| | |
|---|---|
| 5,000,000 × 99.625% | $4,981,250.00 |
| Accrued interest | $36,956.52 |
| **You pay** | **$5,018,206.52** |

![Buying the 10-year](../uml/instruments/bonds-1-buy.png)

You get it back with the next coupon. The price without it is the **clean** price, with it the
**dirty** price. Everyone quotes clean, so that a chart does not jump at each coupon.

> **In Mango.** Under *Positions*, the bond's gain has two parts: *Unrealized* is the price,
> *Interest* is what accrued since you bought it.

## DV01: the size of a bond position

Asking "how many millions" says little. 10 million of 2-year bonds is a quiet position, 10
million of 30-year is not. What counts is:

> **DV01 = the dollars you gain if yields fall by one basis point (0.01%)**

| On $1 million | DV01 |
|---|---|
| 2-year | $182 |
| 5-year | $446 |
| 10-year | $812 |
| 30-year | $1,697 |

> **Gain ≈ DV01 × basis points that yields fell**

The account's 5 million has a DV01 of $4,009. It was bought at 99.625 and stood at
100.164. The price gain of $26,953 divided by 4,009 says that its yield fell about
6.7 bp. That is how bond people think: not "up 0.54", but "up 7 basis points".

**Duration** is the same idea in percent: DV01 × 10,000 / value. Here
8.0. A rise in yields of 1% costs about 8% of the price.

> **In Mango.** *Net DV01* at the top is your whole account in one number: $6,961 when
> yields fall 1 bp. *Stress tests* shows by which years:

<img src="../screens/bonds-4-rate-risk.png" alt="Rate risk by maturity" width="800">

## Trade 1: asking dealers

Big bond trades do not happen on a screen where everyone looks. You ask a few **dealers** (banks)
for a price, and take the best. This is a **request for quote** (RFQ).

*"Too big for the screen, so asked dealers."* 10 million of the 5-year.

![Trading with a dealer](../uml/instruments/bonds-2-dealers.png)

| | |
|---|---|
| Price gain | 10,000,000 × (100.203125 − 99.25)% = $95,312.50 |
| Interest earned | 100,475.54 − 71,908.97 = $28,566.57 |
| **Together** | **+$123,879.07** |

<img src="../screens/bonds-3-dealer-quotes.png" alt="Five dealers answer" width="330">

> **In Mango.** Execution → *Ask dealers for quotes (RFQ)*. Answers come within three seconds
> and hold for ten. The best is marked. In the picture, taking dealer C rather than E saves
> 0.01953 on 10 million, or $1,953.

Why not ask twenty dealers? Because each of them then knows you want to buy, and the price
moves before you do.

## Trade 2: a limit by yield

*"Only if it yields at least this."* 2 million of the 30-year, with the order entered as a yield
instead of a price. It was bought at 100.484375 and sold at 103.234375 as the yield fell from
4.59% to 4.43%:

2,000,000 × 2.75% + $4,273.09 interest = **+$59,273.09** in 17
days.

17 bp made 2.7%. In a 2-year bond it would have made about 0.3%. Long
bonds are not "safe". They are safe from *not being paid*, not from falling.

## Trade 3: a steepener

What if you have no idea whether yields go up or down, but think that long ones will rise
*compared to* short ones? Then you trade the difference:

*"Steepener: long the 2-year… short the 30-year, for the same DV01."*

![A steepener](../uml/instruments/bonds-3-steepener.png)

| | Face | DV01 |
|---|---|---|
| Long the 2-year | 10,000,000 | about +1,820 |
| Short the 30-year | −1,000,000 | about −1,697 |
| Together | | +123 |

Ten times as much of one as of the other, because the 2-year moves so much less. If all yields
move together, the two almost cancel. If the 30-year alone rises 10 bp, you make about $17,000.

So far it lost: the 2-year fell in price by $20,117, and the 30-year rose, which cost
$19,297. The gap between the two yields got smaller, the opposite of the idea. Interest
gave back about $19,299.

## Reading US prices

Traders quote Treasuries in **32nds**. 99-20 is 99 and 20/32 = 99.625. Mango shows decimals.
A step in the 10-year is 1/64 = 0.015625, or $156.25 for each million.

## What moves yields

- **The central bank**, for short ones. It sets the overnight rate. A 2-year yield is mostly a
  guess about that rate over two years.
- **Inflation**, for long ones. 4% a year is worth nothing if prices rise 4%.
- **Fear.** When stocks crash, people run to Treasuries. Yields fall and bonds rise. That is why
  many people hold both, but it does not always work: in 2022 both fell.
- **How much the government borrows.**

## Try it in Mango

1. Which bond has the highest yield? Which has the highest DV01 per $1M? Are they the same?
2. On the ticket for the 10-year, set the order type to *Limit* and switch from *Price* to
   *Yield*. Type a yield 5 bp higher than now. Which price does it make?
3. Ask dealers for 10 million of the 5-year, then again for 1 million. Are the quotes closer
   to the mid?
4. *Stress tests*: read *Yields up 1%*. Divide it by the net DV01 × 100. Why are they not
   exactly the same?
5. Under *Settlements*, find your next coupon. When is it, and how much?

## Check yourself

**1.** 3 million of face, 3.625% coupon. How much is one payment?

<details><summary>Answer</summary>

3,000,000 × 3.625% / 2 = **$54,375**.

</details>

**2.** A bond is at 103.7 with a coupon of 4.625%. Is its yield above or below 4.625%?

<details><summary>Answer</summary>

**Below** (4.40%). You pay more than you get back, and that takes away from the coupon.

</details>

**3.** DV01 of $4,009. Yields rise 12 bp. What do you lose?

<details><summary>Answer</summary>

About 4,009 × 12 = **$48,108**.

</details>

**4.** You want the same risk as 10 million of the 10-year, but in 2-year bonds. How many?

<details><summary>Answer</summary>

10 million × 812 / 182 = about **44.6 million**.

</details>

**5.** Yields fell 100 bp and your 30-year bond gained more than DV01 × 100. Why?

<details><summary>Answer</summary>

Convexity. The DV01 grows as yields fall, so each further step gains more.

</details>

## In Rust

[`rust/src/bond.rs`](../../rust/src/bond.rs) prices a bond and finds its yield with the
solver in [`solve.rs`](../../rust/src/solve.rs). Run `cargo run --example bonds`.

Next: [Repo](06-repo.md)
