# 6. Repo

**Repo** is short for repurchase agreement: a loan for a night or a few weeks, with bonds as
security. Trillions of dollars change hands this way every day, and hardly anyone outside
finance has heard of it. It is how traders pay for their bonds. If you understand this short
book, you know something most people who own stocks do not.

![The life of a repo](../uml/instruments/repo-0-life.png)

## A pawn shop for bonds

You need $5 million until next week, and you own Treasuries. You give the bonds to someone who
has cash. A week later you give the cash back with a little interest and get your bonds back.

On paper it is a sale and an agreement to buy back later at a slightly higher price. In truth
it is a loan. The lender sleeps well: if you do not pay, they keep the bonds.

| You | In Mango | You give | You get | Interest |
|---|---|---|---|---|
| **Borrow cash** | Buy | bonds | cash | you pay |
| **Lend cash** | Sell | cash | bonds | you receive |

Seen from the lender's side, it is called a **reverse repo**.

## The sum

> **Interest = cash × rate × days / 360**

Yes, 360. The money market counts real days, but pretends that a year has 360. It is an old
habit from before computers, and it makes 3.68% really cost 3.73% a year.

## Trade 1: paying for a bond

On 21 October the account bought 5 million of the 10-year and borrowed the money for a week at
3.68%. *"Borrowing to pay for the 10-year."*

![Borrowing for a week](../uml/instruments/repo-1-borrow.png)

5,000,000 × 3.68% × 7 / 360 = **$3,577.78**

Now the real question: was it worth it? The bond yields 4.05% and the loan costs 3.68%. The
difference is the **carry**. A year of it:

| Funded at | You earn a year on 5 million |
|---|---|
| 2.00% | +$98,991 |
| 3.00% | +$48,487 |
| 3.68% | +$14,144 |
| 4.00% | −$2,017 |
| 5.00% | −$52,522 |

So this whole bond trade earns $14,144 a year from carry, and a single bad day of 4 bp in
the 10-year costs $16,036. That is the business in one line: **a small, steady income,
and a risk that can wipe out a year of it in a day**.

## Haircut

Bond prices move, so the lender wants a little more than the cash is worth. With a **haircut**
of 2%, you deliver bonds worth 5,000,000 / 0.98 = $5,102,041 and get 5 million. The
$102,041 is yours, but tied up.

With a haircut of 2%, $1 of your own carries $50 of bonds. If lenders get nervous and ask for
4%, it only carries $25, and you must sell half of what you have. When everyone has to do so at
once, prices fall, and lenders get more nervous still. This is how the crisis of 2008 spread.

> **In Mango.** The ticket shows the term, the interest, the *Collateral to deliver* and the
> margin.

<img src="../screens/repo-2-ticket.png" alt="Borrowing 10 million overnight" width="330">

## Trade 2: over a weekend

*"Lending spare cash overnight."* 20 million on a Friday at 3.695%, "overnight".

![Over a weekend](../uml/instruments/repo-2-weekend.png)

Friday's night ends on Monday. That is **three** nights:
20,000,000 × 3.695% × 3 / 360 = **$6,158.33**, and not $2,052.78.

Why lend at all? Because cash at the broker earns 3% and repo pays 3.695%. On 20 million over
three nights the difference is $1,158, for a minute's work.

## Terms

| In Mango | Until | Good for |
|---|---|---|
| **O/N**, overnight | The next business day | You can change your mind each day |
| **1W** | A week | Some calm |
| **1M** | A month | You know the cost for the month |

*"A month at a fixed rate"*: 10 million lent at 3.555% for 32 days made
$31,600. Overnight looked better that day, at about 3.70%. But overnight can
change every day. Whoever lends for a month swaps a higher rate now for certainty.

**Rolling every night** also earns interest on interest. 3.60% every night for 30 nights is
3.6052% for the month. It is a small thing, until the sums are large.

## Trade 3: a special

Most repo is **general collateral** (GC): any Treasury will do, because it is about the cash.
But sometimes someone needs *one particular* bond. They sold it short and must deliver it.

*"Need the 10-year itself, so I earn less."*

![A special](../uml/instruments/repo-3-special.png)

| | Rate |
|---|---|
| Lend cash against any Treasury (GC) | about 3.59% |
| Lend cash against **the 10-year** | 3.48% |

You accept less interest because you want the bond. The gap, about 0.11%, is the price of
borrowing it. A bond in such demand is **on special**. For one night on 5 million the
interest is $483.33 rather than about $499. In a squeeze,
specials can fall to zero: you lend your cash for nothing, just to get the bond.

This is how you short a bond in practice: borrow it in repo, and sell it. Mango lets you short a
bond without that step.

## Large ones: dealers

50 million for a week went through dealers at 3.565%, with
$34,659.72 of interest. Half a basis point on that is only
$49. That is why repo is done in huge amounts: the money per million is
tiny.

## Three rates that belong together

| | In Mango |
|---|---|
| Cash left at the broker earns | 3.0% |
| Repo | 3.0% to 4.0% |
| Borrowing from the broker costs | 5.5% |

The account's *Cash* is about −$27.6 million: it owes that to the broker at 5.5%, or
$4,211 a night. Repo at 3.2% would cost $2,450. In two
months, $164,242.60 went to interest. **That was the most expensive mistake in this
account**, larger than any single losing trade. Look for costs like these first: they are
certain, and gains are not.

> **In Mango.** *Cash and margin* lists the interest of each night, and on how much.

## When repo goes wrong

- **September 2019:** the overnight rate jumped from about 2% to near 10% within a day, because
  cash ran short when taxes and new Treasuries were due at once. The Federal Reserve had to
  step in. It now watches this rate closely.
- **End of a quarter:** banks tidy their books and lend less, so rates often jump for a night.
- **Rollover risk:** your bond lasts ten years and your loan one night. Every morning you need
  someone to lend again. Bear Stearns and Lehman Brothers failed when nobody would.

## Try it in Mango

1. *Repo* tab: which term pays most to lend? Is the 10-year special today?
2. Borrow 10 million for a week. How much interest does the ticket show? Check it by hand.
3. Look at *Cash and margin* before and after. How did *Next interest* change?
4. *Stress tests* → *Repo squeeze*. Why does the account **lose** when repo rates jump, when it
   lends more than it borrows?
5. *Settlements*: when does your 25 million come back, and with how much interest?

<img src="../screens/repo-3-settlements.png" alt="What is coming up" width="900">

## Check yourself

**1.** 8 million overnight at 3.235%, from Tuesday to Wednesday. How much interest?

<details><summary>Answer</summary>

8,000,000 × 3.235% / 360 = **$718.89**.

</details>

**2.** You buy 1 million of bonds yielding 4.2%, and fund them at 3.9%. What do you earn in 90
days, if the price does not move?

<details><summary>Answer</summary>

About 1,000,000 × 0.3% × 90 / 360 = **$750**.

</details>

**3.** Haircut 5%, and you have $2 million. How many bonds can you carry?

<details><summary>Answer</summary>

2 / 0.05 = **$40 million**.

</details>

**4.** In exercise 4 above, why does a lender lose when rates rise?

<details><summary>Answer</summary>

The month at 3.625% is fixed. If new loans pay 1.5% more, yours is worth less, just like a
bond. The short loan it owes gains much less from the same move.

</details>

**5.** GC is at 3.70% and the 10-year at 0.50%. What is going on?

<details><summary>Answer</summary>

Many people are short that 10-year and need it to deliver. Owning it now earns 3.2% extra a
year to whoever lends it out.

</details>

## In Rust

[`rust/src/repo.rs`](../../rust/src/repo.rs): interest, collateral, carry. Run
`cargo run --example repo`.

Next: [Yields](07-yields.md)
