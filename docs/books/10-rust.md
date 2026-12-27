# 10. Rust, from trading

This book teaches you the programming language **Rust**, using what you learned in the others.
You need no Rust, but it helps if you have written a little code in some language. All of it is
in the [`rust`](../../rust) folder: one file per instrument, no outside packages.

## Why Rust?

Python is quick to write and slow to run. C++ runs fast, but one small mistake with memory can
corrupt data without a word. Rust is as fast as C++, and refuses to build a program that has
that kind of mistake. Exchanges and trading firms use it more and more, for the parts where
speed and correctness both matter.

The price is that the compiler argues with you. At first that feels like losing. In fact it
finds, in seconds, what you would otherwise find in production.

## Start

Install it from https://rustup.rs. Then:

```bash
cd rust && cargo run --example stocks
```

`cargo` is the tool for everything: `cargo run` runs, `cargo test` tests, `cargo doc --open`
shows the documentation, and `cargo clippy` tells you what could be written better.

For the small programs in this book, make a playground with `cargo new play`, put the code in
`play/src/main.rs`, and use `cargo run`. Or paste them at https://play.rust-lang.org.

# Chapter 1: values and functions

```rust
fn profit(quantity: f64, bought: f64, now: f64) -> f64 {
    (now - bought) * quantity
}

fn main() {
    let gain = profit(2000.0, 111.285405, 113.85059);
    println!("Exxon made {gain:.2}");

    let short = profit(-500.0, 372.28, 390.00764);
    println!("The Tesla short made {short:.2}");
}
```

```text
Exxon made 5130.37
The Tesla short made -8863.82
```

- `fn` starts a function. Each input has a type, and `-> f64` is the type of the result.
- `f64` is a number with a decimal point, in 64 bits. `u64` is a whole number from 0 up, `i64` one
  that can be negative.
- The last line has **no semicolon**: it is the result. There is `return` too, for leaving early.
- `println!` prints. `{gain:.2}` puts the value in, with two decimals. The `!` means that it is a
  **macro**, code that writes code. It checks your text while building.

Values do not change unless you ask:

```rust
fn main() {
    let price = 100.0;
    let mut cash = 1000.0;
    cash -= price * 3.0;
    println!("{cash} left");
}
```

```text
700 left
```

Without `mut`, the third line would be refused. You see at once what can change and what
cannot.

**Exercise.** Write `fn margin(value: f64, percent: f64) -> f64` and print the deposit for an S&P
future at 6,148.875 (× 50, 8%).

<details><summary>Answer</summary>

The body is `value * percent / 100.0`, and `margin(6148.875 * 50.0, 8.0)` gives 24595.5.

</details>

# Chapter 2: enums and match

From [`position.rs`](../../rust/src/position.rs). An order is a buy or a sell, and nothing else.
An **enum** says so:

```rust
pub enum Side {
    Buy,
    Sell,
}
```

And `match` handles every case:

```rust
    pub fn sign(self) -> f64 {
        match self {
            Side::Buy => 1.0,
            Side::Sell => -1.0,
        }
    }
```

Forget one, and it does not build: *non-exhaustive patterns*. If you add a third side next year,
the compiler lists every place where you have to think about it. In Python you would find them
one at a time, after they went wrong.

In many programs a side is a piece of text, `"BUY"`. Then `"buy"` or `"BYU"` is possible, and
the mistake shows up somewhere far away. Here it cannot be written down at all. **Make wrong
things impossible to say** is the best habit you can take from Rust to other languages.

# Chapter 3: structs and methods

A **struct** holds data that belongs together:

```rust
pub struct Position {
    pub quantity: f64, // below zero when short
    pub average_price: f64,
    pub realized: f64,
    pub fees: f64,
    multiplier: f64,
}
```

`pub` means others may use it. `multiplier` has no `pub`, so only this file can touch it, and
nobody can turn a share into a future by accident.

What a struct can do goes in an `impl` block. The first word in the brackets matters most:

| | Means |
|---|---|
| `&self` | I only look |
| `&mut self` | I change it |
| `self` | I take it, and you no longer have it |

```rust
    pub fn unrealized(&self, price: f64) -> f64 {
        (price - self.average_price) * self.quantity * self.multiplier
    }
```

You can see from the first line that asking for the paper gain cannot change the position. And
`trade(&mut self, …)` says that it does. Now read `trade` in the file, next to the Python in
[book 9](09-how-mango-works.md). It is the same.

```rust
use mango::position::{Position, Side};

fn main() {
    let mut aapl = Position::new(1.0);
    aapl.trade(Side::Buy, 1000.0, 229.91526, 5.0);
    aapl.trade(Side::Sell, 400.0, 248.0758, 2.0);
    println!("{} left at {:.2}", aapl.quantity, aapl.average_price);
    println!("realized {:.2}", aapl.realized);
}
```

```text
600 left at 229.92
realized 7264.22
```

`use mango::…` needs the `rust` folder. Save this as `rust/examples/mine.rs`, and run
`cargo run --example mine`.

# Chapter 4: ownership

This is the part that no other common language has. Three rules:

1. Every value has **one owner**.
2. Giving it away **moves** it. The old name is gone.
3. When the owner goes, the value is cleaned up.

This does not build:

```rust,wrong
fn send(note: String) {
    println!("sent: {note}");
}

fn main() {
    let note = String::from("Core holding");
    send(note);
    println!("{note}");
}
```

```text
error[E0382]: borrow of moved value: `note`
```

`send` took the note. After the call, `main` no longer has it. You can **lend** it instead, with `&`:

```rust
fn send(note: &str) {
    println!("sent: {note}");
}

fn main() {
    let note = String::from("Core holding");
    send(&note);
    println!("still mine: {note}");
}
```

```text
sent: Core holding
still mine: Core holding
```

You know this from repo! `&` is a loan: you give it for a while, and get it back. And there is a rule
about loans:

> **Many may look, or one may change. Never both at once.**

Imagine one part of a program going through a list of positions while another deletes from it.
In C++ that builds, and crashes some day. In Rust it does not build.

Small things like numbers are **copied** instead of moved, so `f64` never gives you this trouble.
`Side` is copied too, because its line says `#[derive(Clone, Copy)]`. `derive` has the compiler write
the obvious code for you.

# Chapter 5: when there may be no answer

Which price would you give for a bond that has been repaid? Many languages answer with "null", and
you find out when it crashes. Rust has `Option`: `Some(value)` or `None`. From
[`stock.rs`](../../rust/src/stock.rs):

```rust
pub fn average_price(fills: &[(f64, f64)]) -> Option<f64> {
    let shares: f64 = fills.iter().map(|(quantity, _)| quantity).sum();
    let paid: f64 = fills.iter().map(|(quantity, price)| quantity * price).sum();
    (shares > 0.0).then(|| paid / shares)
}
```

No fills, no average. You cannot forget it, because an `Option<f64>` is not a number. You have to
open it first:

```rust
use mango::stock::average_price;

fn main() {
    for fills in [vec![(300.0, 230.20), (100.0, 230.60)], vec![]] {
        match average_price(&fills) {
            Some(price) => println!("average {price:.2}"),
            None => println!("nothing filled yet"),
        }
    }
}
```

```text
average 230.30
nothing filled yet
```

Shorter ways:

- `x.unwrap_or(0.0)`: the value, or 0.
- `x?`: the value, or *leave this function with `None`*.
- `x.unwrap()`: the value, or crash. Good in tests, bad elsewhere.
- `let Some(v) = x else { return };`

The `?` makes this from [`bond.rs`](../../rust/src/bond.rs) short. If either price is missing, there
is no DV01:

```rust
    pub fn dv01(&self, settle: Date, yield_pct: f64) -> Option<f64> {
        Some(self.price(settle, yield_pct - 0.005)? - self.price(settle, yield_pct + 0.005)?)
    }
```

# Chapter 6: when something is wrong

`None` says there is nothing. `Result` also says *why*: `Ok(value)` or `Err(reason)`. In
[`forex.rs`](../../rust/src/forex.rs) the reasons are an enum:

```rust
pub enum BadPair {
    NoSlash,
    NotACurrency(String),
    SameTwice,
}
```

One of them carries the text that was wrong. Enums can hold data, which makes them far more
useful than a list of names.

```rust
use mango::forex::{BadPair, Pair};

fn main() {
    for text in ["EUR/USD", "EURUSD", "EUR/dollar"] {
        match text.parse::<Pair>() {
            Ok(pair) => println!("{} priced in {}", pair.base, pair.quote),
            Err(BadPair::NoSlash) => println!("{text}: write it like EUR/USD"),
            Err(BadPair::NotACurrency(code)) => println!("{code} is not a currency"),
            Err(BadPair::SameTwice) => println!("{text}: that is one currency"),
        }
    }
}
```

```text
EUR priced in USD
EURUSD: write it like EUR/USD
dollar is not a currency
```

There are no hidden exceptions. If something can fail, its type says so.

`text.parse()` works for our own `Pair` because it has the **trait** `FromStr`. That is chapter 8.

# Chapter 7: lists and closures

Going through lists with small steps is where Rust reads best. This is what an option spread pays
at expiry, from [`option.rs`](../../rust/src/option.rs):

```rust
pub fn profit_at_expiry(legs: &[Leg], spot: f64) -> f64 {
    legs.iter()
        .map(|l| l.contracts * 100.0 * (Contract::payoff(l.right, l.strike, spot) - l.price))
        .sum()
}
```

- `&[Leg]` is a **slice**: a loan of some legs, however many.
- `.iter()` goes through them, `.map(…)` turns each into its profit, `.sum()` adds them up.
- `|l| …` is a **closure**, a small function without a name. It can use what is around it. Here it
  uses `spot`.

Others you will meet all the time: `filter`, `enumerate`, `zip`, `take`, `fold`, and `collect`, which
puts the results in a new list. Nothing is computed until something asks for the result, and
the machine code is as fast as a hand-written loop.

```rust
fn main() {
    let results = [7264.22, 2542.37, -8863.82, 5110.38];
    let won: Vec<_> = results.iter().filter(|r| **r > 0.0).collect();
    let best = results.iter().copied().fold(f64::MIN, f64::max);
    println!("{} of {} won, the best made {best}", won.len(), results.len());
}
```

```text
3 of 4 won, the best made 7264.22
```

**Exercise.** From the same list, work out the sum of the losses only.

<details><summary>Answer</summary>

`results.iter().filter(|r| **r < 0.0).sum::<f64>()` is −8863.82.

</details>

# Chapter 8: traits

A **trait** is a promise about what a type can do. Mango's Python has one for venues. In Rust,
[`date.rs`](../../rust/src/date.rs) uses one from the standard library to let you subtract dates:

```rust
impl Sub for Date {
    type Output = i64;

    fn sub(self, earlier: Date) -> i64 {
        self.number() - earlier.number()
    }
}
```

Now `end - start` is a number of days. So repo interest reads like the formula. Here you write
your own trait, for anything that earns interest:

```rust
trait Interest {
    fn a_year(&self) -> f64;

    fn a_day(&self) -> f64 {
        self.a_year() / 365.0
    }
}

struct Bond {
    face: f64,
    coupon_pct: f64,
}

struct Savings {
    cash: f64,
}

impl Interest for Bond {
    fn a_year(&self) -> f64 {
        self.face * self.coupon_pct / 100.0
    }
}

impl Interest for Savings {
    fn a_year(&self) -> f64 {
        self.cash * 0.03
    }
}

fn main() {
    let all: Vec<Box<dyn Interest>> = vec![
        Box::new(Bond { face: 5e6, coupon_pct: 4.0 }),
        Box::new(Savings { cash: 1e6 }),
    ];
    let total: f64 = all.iter().map(|i| i.a_day()).sum();
    println!("{total:.2} a day");
}
```

```text
630.14 a day
```

Each type writes `a_year`, and gets `a_day` for free. `Box<dyn Interest>` means "something, I do
not care what, that has `Interest`". It is how different things fit in one list.

# Chapter 9: functions that take functions

There is no formula from a bond's price to its yield, nor from an option's price to its volatility. Both
need the same thing: try, look, narrow down. So write it once, for any function. From
[`solve.rs`](../../rust/src/solve.rs):

```rust
pub fn solve(f: impl Fn(f64) -> f64, target: f64, mut low: f64, mut high: f64) -> Option<f64> {
```

`impl Fn(f64) -> f64` means "any function from a number to a number". Then both uses are one line
each:

```rust
        solve(|y| self.price(settle, y).unwrap_or(f64::NAN), price, -10.0, 100.0)
```

```rust
        solve(|v| self.value(v).price, price, 0.01, 5.0)
```

It halves the range each time, like looking up a word in a dictionary. 40 steps shrink it a
million million times. This is **bisection**. It is slow compared with cleverer ways, and it
never fails.

```rust
use mango::solve::solve;

fn main() {
    // What yearly growth turns 100 into 200 in ten years?
    let rate = solve(|r| 100.0 * (1.0 + r).powi(10), 200.0, 0.0, 1.0);
    println!("{:.2}%", rate.unwrap() * 100.0);
}
```

```text
7.18%
```

# Chapter 10: build an exchange

Everything comes together in [`order_book.rs`](../../rust/src/order_book.rs), about 120 lines that do
what a real exchange does at its core.

**Two rules:** best price first, and at the same price, whoever came first.

**The data** follows from the rules:

```rust
pub struct OrderBook {
    bids: BTreeMap<Ticks, VecDeque<Waiting>>,
    asks: BTreeMap<Ticks, VecDeque<Waiting>>,
    last_id: u64,
}
```

- `BTreeMap` keeps its keys **sorted**. The keys are prices, so the best is always at one end.
- `VecDeque` is a queue: join at the back, leave at the front. That is "whoever came first".

Choose the right containers, and the rules look after themselves.

**Prices are whole numbers.** 243.50 is stored as 24350 ticks. `f64` cannot be a key here, and that
is for the best: 0.1 + 0.2 is not 0.3, and two orders at "the same" price could end up in
different lines.

**Trading** is a loop: look at the best line on the other side. Is the price good enough? Take
what is there, from the front. Empty lines go. Then the next price.

```rust
                let traded = left.min(first.quantity);
                trades.push(Trade { waiting_id: first.id, quantity: traded, price });
                first.quantity -= traded;
                left -= traded;
```

Run it:

```bash
cargo run --example exchange
```

Buying 1,000 when only 400 are offered at the best price gives 400 at 243.50 and 600 at 243.51.
You met this in book 1, as slippage. Now you have seen where it comes from.

**Exercise.** Add `fn depth(&self, side: Side, price: Ticks) -> u64` that says how much waits at
one price.

<details><summary>Answer</summary>

Choose the map with `match side`, then
`map.get(&price).map_or(0, |line| line.iter().map(|w| w.quantity).sum())`.

</details>

# Chapter 11: tests, and trust

Tests live in the same file as the code. This one holds the program to a real trade from the
account:

```rust
    fn a_short_gains_when_the_price_falls() {
        let mut p = Position::new(1.0);
        p.trade(Side::Sell, 100.0, 50.0, 0.0);
        assert_eq!(p.unrealized(45.0), 500.0);
        assert_eq!(p.unrealized(60.0), -1000.0);
    }
```

Never compare `f64` results with `==`, unless you know they are exact. Use a small tolerance, as
`close(a, b, within)` in `lib.rs` does.

The option tests compare with Python to nine decimals. Two programs, written apart, that agree
are better proof than one that agrees with itself.

And [`risk.rs`](../../rust/src/risk.rs) makes its own random numbers from a **seed**. The same seed
gives the same numbers, so even a simulation can be tested.

# Chapter 12: how fast is it?

```bash
cargo run --release --example risk
```

`--release` takes longer to build, and makes the program many times faster. Always use it when
you measure. Rust checks ownership while building, not while running, so all that safety costs
nothing at this point.

# Your own projects

From easy to hard:

1. **A tip calculator for risk.** Read equity, price and stop from the command line and print the
   shares for 1% risk. See `examples/options.rs` for how to read numbers.
2. **A mortgage table.** Monthly payment, interest and what is left. Use `solve` to find how much
   you can borrow for a given payment.
3. **A backtest.** Read prices from a CSV file. Buy when the 10-day average crosses above the
   30-day one, and sell when it goes below. Use `Position`. Then be honest about the costs.
4. **Icebergs in the order book.** An order that shows 200 of its 1,200. What happens to its place
   in the line each time?
5. **Your Mango on the command line.** Ask `http://127.0.0.1:8000/api/snapshot` and print your
   positions. For this one you will want your first packages: `ureq` and `serde_json`.

# When you are stuck

- Read the **whole** error. Rust often tells you the fix. `rustc --explain E0382` tells you more.
- If ownership drives you mad, `.clone()` makes a copy. It is fine while you are learning.
- *The Rust Programming Language* is free at https://doc.rust-lang.org/book. You now know about
  half of it.

## Rust and finance, side by side

| Finance | Rust | Where |
|---|---|---|
| Buy or sell | `enum`, `match` | `position.rs` |
| Average price | `struct`, `&mut self` | `position.rs` |
| No fills, no price | `Option` | `stock.rs` |
| "EURUSD" is not a pair | `Result`, `FromStr` | `forex.rs` |
| A spread of options | Iterators, closures | `option.rs` |
| Days between dates | Traits, `Sub` | `date.rs` |
| Yield from price | Functions as inputs | `solve.rs` |
| Price, then time | `BTreeMap`, `VecDeque` | `order_book.rs` |
| Value at risk | Your own random numbers | `risk.rs` |

Next: [Risk](11-risk.md)
