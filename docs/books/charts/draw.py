"""Draws the charts in the books. Needs matplotlib. Run from the backend folder:
.venv/bin/python ../docs/books/charts/draw.py
"""

import math
import random
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from ems import pricing

HERE = Path(__file__).parent
BLUE, ORANGE, GREEN, INK, GRID = "#2f6fd6", "#d2581f", "#2a8f5b", "#3a4256", "#e3e7ef"
plt.rcParams.update({
    "font.size": 11, "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "axes.axisbelow": True, "axes.titlesize": 13, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "lines.linewidth": 2, "xtick.major.size": 0, "ytick.major.size": 0,
})  # fmt: skip
plt.rcParams["font.family"] = ["Liberation Sans", "DejaVu Sans"]
thousands = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}")


def save(fig, name: str) -> None:
    fig.tight_layout()
    fig.savefig(HERE / f"{name}.png", dpi=150)
    plt.close(fig)


def payoff(right: str, strike: float, spot: float) -> float:
    return max(spot - strike if right == "C" else strike - spot, 0)


def four_basic_options() -> None:
    fig, axes = plt.subplots(2, 2, figsize=(9, 6), sharex=True, sharey=True)
    prices = range(70, 131)
    for ax, (title, sign, right) in zip(axes.flat, [
        ("Buy a call: gains when it rises", 1, "C"), ("Buy a put: gains when it falls", 1, "P"),
        ("Sell a call: keeps the premium if it does not rise", -1, "C"),
        ("Sell a put: keeps the premium if it does not fall", -1, "P"),
    ]):  # fmt: skip
        result = [sign * (payoff(right, 100, s) - 5) for s in prices]
        ax.plot(prices, result, color=BLUE)
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.fill_between(prices, result, 0, where=[r > 0 for r in result], color=GREEN, alpha=0.15, interpolate=True)
        ax.fill_between(prices, result, 0, where=[r < 0 for r in result], color=ORANGE, alpha=0.15, interpolate=True)
        ax.set_title(title, fontsize=11)
    for ax in axes[1]:
        ax.set_xlabel("Stock price at expiry")
    for ax in axes[:, 0]:
        ax.set_ylabel("Profit per share")
    save(fig, "options-four")


def option_value_and_time() -> None:
    fig, (left, right) = plt.subplots(1, 2, figsize=(9.5, 3.9))
    prices = [80 + n / 2 for n in range(81)]
    for days, colour in ((90, GREEN), (30, BLUE), (1, ORANGE)):
        values = [pricing.option_value("C", s, 100, days / 365, 0.04, 0.3).price for s in prices]
        left.plot(prices, values, color=colour, label=f"{days} day{'s' if days > 1 else ''} left")
    left.set_title("A 100 call before expiry")
    left.set_xlabel("Stock price")
    left.set_ylabel("Price of the call")
    left.legend(frameon=False)
    days = list(range(1, 121))
    right.plot(days, [pricing.option_value("C", 100, 100, d / 365, 0.04, 0.3).price for d in days], color=BLUE)
    right.invert_xaxis()
    right.set_title("Melting faster near the end")
    right.set_xlabel("Days left, stock at 100")
    save(fig, "options-time")


def spreads() -> None:
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6))
    for ax, title, legs, span in [
        (axes[0], "Call spread on NVDA", [(1, "C", 145, 5.69), (-1, "C", 155, 2.43)], (130, 170)),
        (axes[1], "Iron condor on SPY", [(1, "P", 590, 1.21), (-1, "P", 600, 3.06), (-1, "C", 620, 4.8), (1, "C", 630, 2.19)], (575, 645)),
        (axes[2], "Straddle on TSLA", [(1, "C", 370, 20.76), (1, "P", 370, 19.14)], (290, 450)),
    ]:  # fmt: skip
        xs = [span[0] + (span[1] - span[0]) * n / 200 for n in range(201)]
        ys = [100 * sum(q * (payoff(r, k, x) - p) for q, r, k, p in legs) for x in xs]
        ax.plot(xs, ys, color=BLUE)
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.set_title(title)
        ax.set_xlabel("Price at expiry")
        ax.yaxis.set_major_formatter(thousands)
    axes[0].set_ylabel("USD for one contract of each")
    save(fig, "options-spreads")


def bond_price_and_yield() -> None:
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ys = [n / 20 for n in range(20, 161)]
    for years, colour in ((2, GREEN), (10, BLUE), (30, ORANGE)):
        ends = date(2026 + years, 8, 15)
        prices = [pricing.bond_price(4, ends, date(2026, 8, 15), y) for y in ys]
        ax.plot(ys, prices, color=colour, label=f"{years} years")
        ax.annotate(f"{years} years", (ys[0], prices[0]), xytext=(-6, 0), textcoords="offset points",
                    ha="right", va="center")  # fmt: skip
    ax.plot([4], [100], "o", color=INK, markersize=7, zorder=5)
    ax.annotate("All are worth 100 when the\nyield equals the 4% coupon", (4, 100), xytext=(14, 22), textcoords="offset points")
    ax.set_xlim(0.1, 8)
    ax.set_title("Yield up, price down, and more so for long bonds")
    ax.set_xlabel("Yield, %")
    ax.set_ylabel("Price for 100 of face")
    save(fig, "bonds-price-yield")


def bond_cash() -> None:
    fig, ax = plt.subplots(figsize=(8, 3.4))
    times = [n / 2 for n in range(1, 11)]
    ax.bar([0], [-100], width=0.28, color=ORANGE)
    ax.bar(times, [2] * 9 + [102], width=0.28, color=BLUE)
    ax.axhline(0, color=INK, linewidth=0.8)
    ax.annotate("You pay 100", (0, -100), xytext=(12, 4), textcoords="offset points")
    ax.annotate("2.00 every half year", (2, 2), xytext=(0, 8), textcoords="offset points", ha="center")
    ax.annotate("Last coupon\nand your 100 back", (5, 102), xytext=(-14, -26), textcoords="offset points", ha="right")
    ax.set_title("The cash of a 5-year bond with a 4% coupon")
    ax.set_xlabel("Years from now")
    save(fig, "bonds-cash")


def curves() -> None:
    fig, ax = plt.subplots(figsize=(8, 3.9))
    years = [2, 5, 10, 30]
    for name, points, colour in (
        ("Normal: long loans pay more", [3.4, 3.6, 4.0, 4.4], BLUE),
        ("Flat", [4.0, 4.0, 4.02, 4.05], GREEN),
        ("Inverted: cuts expected", [4.9, 4.4, 4.2, 4.15], ORANGE),
    ):
        ax.plot(years, points, "o-", color=colour, label=name, markersize=6)
    ax.set_xticks(years, [f"{y}Y" for y in years])
    ax.legend(frameon=False)
    ax.set_title("Three shapes of the yield curve")
    ax.set_ylabel("Yield, %")
    save(fig, "yields-curves")


def recovery() -> None:
    fig, ax = plt.subplots(figsize=(8, 3.6))
    falls = [10, 20, 30, 40, 50, 60, 70]
    needed = [100 / (1 - f / 100) - 100 for f in falls]
    bars = ax.bar([f"{f}%" for f in falls], needed, color=BLUE, width=0.6)
    ax.bar_label(bars, [f"{n:.0f}%" for n in needed], padding=3)
    ax.set_title("The rise you need to get back what a fall took")
    ax.set_xlabel("After losing")
    ax.set_yticks([])
    ax.grid(False)
    save(fig, "stocks-recovery")


def made_up_days() -> None:
    fig, ax = plt.subplots(figsize=(8, 3.8))
    chance = random.Random(4)
    days = sorted(chance.gauss(0, 46) for _ in range(5000))
    limit = days[250]
    edges = [n * 8 for n in range(-23, 24)]
    ax.hist([d for d in days if d >= limit], edges, color=BLUE, rwidth=0.9)
    ax.hist([d for d in days if d < limit], edges, color=ORANGE, rwidth=0.9)
    ax.axvline(limit, color=INK, linewidth=1.2, linestyle="--")
    ax.annotate(f"19 days in 20 are better\nthan a loss of {-limit:.0f},000", (limit, 300), xytext=(-8, 0), textcoords="offset points", ha="right")
    ax.set_title("5,000 made-up days (simulated)")
    ax.set_xlabel("Result of the day, thousand USD")
    ax.set_ylabel("Days")
    save(fig, "risk-days")


def spread_together() -> None:
    fig, ax = plt.subplots(figsize=(8, 3.6))
    counts = list(range(1, 31))
    for share, colour, name in ((0.0, GREEN, "Nothing in common"), (0.3, BLUE, "Partly move together (like stocks)"), (1.0, ORANGE, "Move exactly together")):
        ax.plot(counts, [100 * math.sqrt(share + (1 - share) / n) for n in counts], color=colour, label=name)
    ax.set_ylim(-45, 108)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0.03, 0), ncols=1)
    ax.set_title("Risk left when you divide the same money")
    ax.set_xlabel("Number of different things held")
    ax.set_ylabel("% of the risk of one")
    save(fig, "risk-diversify")


for draw in (four_basic_options, option_value_and_time, spreads, bond_price_and_yield, bond_cash,
             curves, recovery, made_up_days, spread_together):  # fmt: skip
    draw()
