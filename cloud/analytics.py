"""Market basket analysis: which items are bought together, and what to recommend."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Iterable


def association_rules(
    baskets: Iterable[Iterable[str]],
    min_support: float = 0.1,
    min_confidence: float = 0.3,
) -> list[dict]:
    """Pairwise association rules (A -> B).

    support     = share of all baskets containing both A and B
    confidence  = share of baskets containing A that also contain B
    lift        = confidence / (share of baskets containing B); above 1 means bought together
                  more often than chance
    """
    if not 0 < min_support <= 1:
        raise ValueError("min_support must be in the range (0, 1]")
    if not 0 <= min_confidence <= 1:
        raise ValueError("min_confidence must be in the range [0, 1]")

    sets = [frozenset(b) for b in baskets]
    sets = [b for b in sets if b]
    total = len(sets)
    if total == 0:
        return []

    item_counts: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    for basket in sets:
        item_counts.update(basket)
        pair_counts.update(combinations(sorted(basket), 2))

    rules = []
    for (a, b), both in pair_counts.items():
        support = both / total
        if support < min_support:
            continue
        for antecedent, consequent in ((a, b), (b, a)):
            confidence = both / item_counts[antecedent]
            if confidence < min_confidence:
                continue
            lift = confidence / (item_counts[consequent] / total)
            rules.append(
                {
                    "antecedent": antecedent,
                    "consequent": consequent,
                    "support": round(support, 4),
                    "confidence": round(confidence, 4),
                    "lift": round(lift, 4),
                }
            )
    rules.sort(key=lambda r: (-r["lift"], -r["confidence"], r["antecedent"], r["consequent"]))
    return rules


def recommend(rules: list[dict], cart_items: Iterable[str], limit: int = 3) -> list[dict]:
    """Suggest items to add, based on what is already in the cart."""
    in_cart = set(cart_items)
    best: dict[str, dict] = {}
    for rule in rules:
        if rule["antecedent"] in in_cart and rule["consequent"] not in in_cart:
            current = best.get(rule["consequent"])
            if current is None or rule["lift"] > current["lift"]:
                best[rule["consequent"]] = {
                    "item": rule["consequent"],
                    "because": rule["antecedent"],
                    "confidence": rule["confidence"],
                    "lift": rule["lift"],
                }
    return sorted(best.values(), key=lambda r: (-r["lift"], r["item"]))[:limit]
