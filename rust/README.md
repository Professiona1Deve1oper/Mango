# The sums behind Mango, in Rust

Mango itself is written in Python and TypeScript. This folder works out the same things in
Rust, one small file for each instrument, so that you can learn both at once. The
[Rust book](../docs/books/10-rust.md) goes through it from the first line.

[Install Rust](https://rustup.rs), then in this folder:

```bash
cargo run --example options
```

| Program | Shows |
|---|---|
| `stocks` | Average price, realized and paper gains, order size from risk |
| `options` | Prices and Greeks, and what an iron condor pays |
| `futures` | Contract sizes, daily cash, hedging |
| `bonds` | Yield, accrued interest, DV01, convexity |
| `repo` | Interest, haircut, the carry on a bond |
| `yields` | Yield futures, a steepener, the curve |
| `forex` | Pips, profit in dollars, crosses and forwards |
| `risk` | Value at risk from made-up days |
| `exchange` | How orders meet, best price first |

Your own numbers: `cargo run --example options -- 250 240 30 25` (stock, strike, days,
volatility %).

```bash
cargo test
```

checks the results against trades in the study account.
