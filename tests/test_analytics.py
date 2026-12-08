import pytest

from cloud.analytics import association_rules, recommend

BASKETS = [
    {"bread", "butter"},
    {"bread", "butter", "milk"},
    {"bread", "butter"},
    {"milk"},
    {"milk", "eggs"},
]


def find(rules, a, b):
    return next(r for r in rules if r["antecedent"] == a and r["consequent"] == b)


def test_support_confidence_lift_values():
    rules = association_rules(BASKETS, min_support=0.2, min_confidence=0.0)
    rule = find(rules, "bread", "butter")
    assert rule["support"] == pytest.approx(0.6)       # 3 of 5 baskets
    assert rule["confidence"] == pytest.approx(1.0)    # every bread basket has butter
    assert rule["lift"] == pytest.approx(1.0 / 0.6, rel=1e-3)


def test_filters_apply():
    rules = association_rules(BASKETS, min_support=0.5, min_confidence=0.9)
    assert {(r["antecedent"], r["consequent"]) for r in rules} == {("bread", "butter"), ("butter", "bread")}


def test_empty_input():
    assert association_rules([]) == []
    assert association_rules([set(), set()]) == []


def test_invalid_parameters():
    with pytest.raises(ValueError):
        association_rules(BASKETS, min_support=0)
    with pytest.raises(ValueError):
        association_rules(BASKETS, min_confidence=1.5)


def test_recommend_skips_items_already_in_cart():
    rules = association_rules(BASKETS, min_support=0.2, min_confidence=0.0)
    suggestions = recommend(rules, ["bread"], limit=3)
    assert suggestions[0]["item"] == "butter"
    assert all(s["item"] != "bread" for s in suggestions)
    full_cart = recommend(rules, ["bread", "butter", "milk"], limit=3)
    assert {r["item"] for r in full_cart} <= {"eggs"}
