"""demo/scenarios.py — pre-crafted fraud scenarios for the live demo.

Each scenario is drawn from an existing HHG case. pick_scenario maps
the audience's merchant + amount to a deterministic scenario so the
demo always produces interesting results.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Scenario:
    id: str
    name: str
    pattern: str
    verdict: str            # "fraud" | "legitimate"
    exposure_usd: float
    case_source: str
    description: str
    graph_nodes: list[str]
    recommended_action: str  # "BLOCK" | "FILE_SAR" | "CLOSE_NO_FRAUD"


SCENARIOS: list[Scenario] = [
    Scenario(
        id="burst",
        name="Rapid Burst Fraud",
        pattern="undocumented_burst",
        verdict="fraud",
        exposure_usd=8_900.0,
        case_source="HHG-006",
        description="4 rapid high-value transactions across crypto and wire in 18 minutes. Classic burst pattern — velocity far exceeds this customer's historical baseline.",
        graph_nodes=["C05061-K1", "C05061-K2", "DEV-4421", "TX-3660108"],
        recommended_action="FILE_SAR",
    ),
    Scenario(
        id="device_ring",
        name="Anonymous Proxy Device Ring",
        pattern="device_takeover",
        verdict="fraud",
        exposure_usd=12_400.0,
        case_source="HHG-014",
        description="Multiple cards sharing an anonymous-proxy device profile. Coordinated ring: 3 customers, 5 cards, 1 device fingerprint.",
        graph_nodes=["C06220-K1", "C13487-K2", "DEV-7734", "DEV-7735", "TX-3660127"],
        recommended_action="FILE_SAR",
    ),
    Scenario(
        id="identity_theft",
        name="New Account Fraud",
        pattern="identity_theft",
        verdict="fraud",
        exposure_usd=3_200.0,
        case_source="HHG-003",
        description="First purchase on a newly opened account. Billing address mismatches identity record. Device seen on two other flagged accounts this month.",
        graph_nodes=["C02341-K1", "DEV-1102", "TX-2940012"],
        recommended_action="BLOCK",
    ),
    Scenario(
        id="money_mule",
        name="Money Mule Relay",
        pattern="money_mule",
        verdict="fraud",
        exposure_usd=1_800.0,
        case_source="HHG-008",
        description="Low-value ATM withdrawals repeated across 3 cards at the same terminal cluster over 6 hours. Classic relay pattern; funds moving upstream.",
        graph_nodes=["C08871-K1", "C08871-K2", "ATM-0043", "TX-2810045"],
        recommended_action="BLOCK",
    ),
    Scenario(
        id="legitimate",
        name="Normal Purchase",
        pattern="none",
        verdict="legitimate",
        exposure_usd=0.0,
        case_source="HHG-002",
        description="Transaction profile matches this customer's historical behaviour. Amount, merchant category, device, and location all within expected range. Risk score nominal.",
        graph_nodes=["C01234-K1", "TX-1200001"],
        recommended_action="CLOSE_NO_FRAUD",
    ),
]

_BY_ID: dict[str, Scenario] = {s.id: s for s in SCENARIOS}


def pick_scenario(merchant: str, amount_usd: float) -> Scenario:
    """Deterministically pick a scenario from merchant + amount.

    Rules (applied in order):
      'crypto' in merchant  -> burst (amount >= 500) or device_ring (amount < 500)
      'wire'   in merchant  -> identity_theft
      'atm'    in merchant  -> money_mule
      amount > 500          -> burst
      else                  -> legitimate
    """
    m = merchant.lower()
    if "crypto" in m:
        return _BY_ID["burst"] if amount_usd >= 500 else _BY_ID["device_ring"]
    if "wire" in m:
        return _BY_ID["identity_theft"]
    if "atm" in m:
        return _BY_ID["money_mule"]
    if amount_usd > 500:
        return _BY_ID["burst"]
    return _BY_ID["legitimate"]


def personalise(scenario: Scenario, name: str, amount: float, card_last4: str) -> dict:
    """Return display-ready dict with the audience member's details woven in."""
    return {
        "scenario_id": scenario.id,
        "display_name": name,
        "amount_usd": amount,
        "card_display": f"****-****-****-{card_last4}",
        "pattern": scenario.pattern,
        "verdict": scenario.verdict,
        "exposure_usd": scenario.exposure_usd,
        "description": scenario.description,
        "graph_nodes": scenario.graph_nodes,
        "recommended_action": scenario.recommended_action,
        "headline": f"{name}'s transaction on card ****{card_last4} — {scenario.name}",
    }
