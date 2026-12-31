# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the Gemini use would cost on the paid plan (class of 24 December 2026). The app is on the free plan, so nothing is paid.

The one place for the prices: US dollars for 1 million tokens on the paid plan, read on READ_ON at SOURCE. Output includes the
thinking tokens. A model that is not in the table has no price here, and the admin reads "price not known", never a guess.
When Google changes a price: change the table and READ_ON. Rupees: BUILD_SMART_PKR_PER_USD in .env, else the rate below.
"""
import math
import os

SOURCE = "https://aistudio.google.com/docs/pricing"
READ_ON = "25 December 2026"
PER_MILLION = {   # model: (input, output) in US dollars
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-embedding-001": (0.15, 0.0),   # the rulebook search: the question goes in, no text comes out
}
NOT_KNOWN = "price not known"
RUPEES = "BUILD_SMART_PKR_PER_USD"
DEFAULT_RUPEES, RUPEES_FROM = 276.0, "interbank, 23 December 2026"


def rupees_per_dollar() -> float:
    """The setting, or the rate of 23 December 2026. A value that is not a number above 0 is ignored."""
    try:
        rate = float(str(os.environ.get(RUPEES, "")).strip())
    except ValueError:
        return DEFAULT_RUPEES
    return rate if math.isfinite(rate) and rate > 0 else DEFAULT_RUPEES


def rate_words() -> str:
    """'1 USD = 276 PKR (interbank, 23 December 2026)'; another rate is the setting's, with no date we could vouch for."""
    rate = rupees_per_dollar()
    return f"1 USD = {rate:g} PKR (" + (RUPEES_FROM if rate == DEFAULT_RUPEES else f"the setting {RUPEES}") + ")"


def cost(model: str, tokens_in: float, tokens_out: float) -> float | None:
    """US dollars on the paid plan, or None when the price of this model is not known. tokens_out includes thinking."""
    if model not in PER_MILLION:
        return None
    price_in, price_out = PER_MILLION[model]
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def money(dollars: float) -> str:
    """'0.42 USD (116 PKR)'. A small amount keeps enough digits to say something: '0.0042 USD (1.2 PKR)'."""
    rupees = dollars * rupees_per_dollar()
    usd = "0" if dollars <= 0 else f"{dollars:,.2f}" if dollars >= 0.1 else f"{dollars:.3f}" if dollars >= 0.01 else (
        f"{dollars:.4f}" if dollars >= 0.00005 else "less than 0.0001")
    pkr = "0" if rupees <= 0 else f"{rupees:,.0f}" if rupees >= 10 else f"{rupees:.1f}" if rupees >= 0.05 else "less than 0.1"
    return f"{usd} USD ({pkr} PKR)"
