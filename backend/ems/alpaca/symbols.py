"""Mango's symbols and Alpaca's. Stocks match; options use the industry's format."""

from decimal import Decimal


def is_option(symbol: str) -> bool:
    return " " in symbol


def to_alpaca(symbol: str) -> str:
    """"AAPL 261218 230C" is AAPL261218C00230000: the strike in tenths of a cent."""
    if not is_option(symbol):
        return symbol
    underlying, expiry, contract = symbol.split()
    strike, right = Decimal(contract[:-1]), contract[-1]
    return f"{underlying}{expiry}{right}{int(strike * 1000):08d}"
