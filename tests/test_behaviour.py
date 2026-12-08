from edge.behaviour import RuleBasedBehaviourClassifier
from edge.cart_tracker import CartEvent


def ev(kind, item="milk"):
    return CartEvent(kind, item, 1, 0.9)


def test_idle_when_nothing_happened():
    assert RuleBasedBehaviourClassifier().classify(now=100) == "idle"


def test_adding_then_idle_after_timeout():
    c = RuleBasedBehaviourClassifier(idle_after=10)
    c.observe(ev("item_added"), now=0)
    assert c.classify(now=5) == "adding"
    assert c.classify(now=11) == "idle"


def test_removing_an_old_item():
    c = RuleBasedBehaviourClassifier(hesitation_window=15)
    c.observe(ev("item_added", "bread"), now=0)
    c.observe(ev("item_removed", "bread"), now=100)
    assert c.classify(now=101) == "removing"


def test_hesitating_when_item_put_back_quickly():
    c = RuleBasedBehaviourClassifier(hesitation_window=15)
    c.observe(ev("item_added", "bread"), now=0)
    c.observe(ev("item_removed", "bread"), now=5)
    assert c.classify(now=6) == "hesitating"
