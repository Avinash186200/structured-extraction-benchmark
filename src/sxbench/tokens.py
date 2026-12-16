"""A rough token counter and the price table.

`count_tokens` is a stand-in: about four characters per token, which is the usual rule of thumb for
English text with common tokenisers. It is wrong for any particular model, often by 10-30%, and it
is worse for numbers and non-Latin scripts. It is good enough to compare strategies with each other,
because every strategy is counted the same way. A real adapter reports the provider's own counts,
and those are used instead.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

CHARS_PER_TOKEN = 4


def count_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class Tier:
    name: str
    input_per_million: float
    output_per_million: float

    def cost(self, input_tokens: float, output_tokens: float) -> float:
        """US dollars for this many tokens."""
        return (input_tokens * self.input_per_million + output_tokens * self.output_per_million) / 1_000_000


def load_prices(path: Path | None = None) -> list[Tier]:
    """Read a price table. With no path, the example table shipped with the package."""
    if path is None:
        raw = resources.files("sxbench").joinpath("prices.toml").read_text(encoding="utf-8")
    else:
        raw = Path(path).read_text(encoding="utf-8")
    table = tomllib.loads(raw)
    tiers = []
    for name, row in table.get("tiers", {}).items():
        try:
            tiers.append(Tier(name, float(row["input_per_million"]), float(row["output_per_million"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"price tier {name!r} needs numeric input_per_million and output_per_million"
            ) from exc
    if not tiers:
        raise ValueError("the price table has no [tiers.<name>] sections")
    return tiers
