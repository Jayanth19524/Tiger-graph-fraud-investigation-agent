import pytest
from demo.scenarios import pick_scenario, personalise, SCENARIOS


def test_scenarios_not_empty():
    assert len(SCENARIOS) == 5


def test_pick_crypto_high_amount_returns_burst():
    s = pick_scenario("Crypto Exchange", 1000.0)
    assert s.id == "burst"


def test_pick_crypto_low_amount_returns_device_ring():
    s = pick_scenario("Crypto Exchange", 100.0)
    assert s.id == "device_ring"


def test_pick_wire_returns_identity_theft():
    s = pick_scenario("Wire Transfer", 500.0)
    assert s.id == "identity_theft"


def test_pick_atm_returns_money_mule():
    s = pick_scenario("ATM Withdrawal", 50.0)
    assert s.id == "money_mule"


def test_pick_high_amount_non_crypto_returns_burst():
    s = pick_scenario("Amazon", 600.0)
    assert s.id == "burst"


def test_pick_normal_purchase_returns_legitimate():
    s = pick_scenario("Gas Station", 42.0)
    assert s.id == "legitimate"


def test_personalise_returns_required_keys():
    s = pick_scenario("Crypto Exchange", 1000.0)
    result = personalise(s, "Alice", 1000.0, "4242")
    required = {"scenario_id", "display_name", "amount_usd", "card_display",
                "pattern", "verdict", "exposure_usd", "description",
                "graph_nodes", "recommended_action", "headline"}
    assert required.issubset(result.keys())


def test_personalise_embeds_name_in_headline():
    s = pick_scenario("Wire Transfer", 200.0)
    result = personalise(s, "Bob", 200.0, "1234")
    assert "Bob" in result["headline"]


def test_personalise_masks_card():
    s = pick_scenario("Gas Station", 10.0)
    result = personalise(s, "Charlie", 10.0, "9999")
    assert result["card_display"] == "****-****-****-9999"


def test_all_scenarios_have_graph_nodes():
    for s in SCENARIOS:
        assert len(s.graph_nodes) > 0


def test_fraud_scenarios_have_nonzero_exposure():
    for s in SCENARIOS:
        if s.verdict == "fraud":
            assert s.exposure_usd > 0
