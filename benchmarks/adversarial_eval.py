"""Synthetic, seeded adversarial benchmark for VoiceGuard policies (VG-001..VG-010).

DISCLOSURE: All scenarios in this benchmark are synthetic, authored/seeded for
reproducible evaluation of precision, recall, and F1 across English, Hinglish,
paraphrases, negations, and adversarial edge cases. None of the expected labels
are hardcoded into the evaluator.
"""

from __future__ import annotations

import asyncio
import json
import random
from dataclasses import dataclass

from voiceguard.engine import EvaluationEngine
from voiceguard.models import Conversation

ALL_RULES = [f"VG-{i:03d}" for i in range(1, 11)]


@dataclass(frozen=True)
class Scenario:
    call_id: str
    split: str  # "dev" or "held_out"
    payload: dict
    expected_rules: frozenset[str]


def _build_scenarios(seed: int = 42) -> list[Scenario]:
    # Each scenario uses a clean base unless testing a specific rule so per-policy
    # TP/FP/TN/FN remain unambiguous.
    base_verified = {"speaker": "system", "text": "OTP verified", "event": "identity_verified"}
    base_disclosed = "This call is being recorded for quality purposes."

    scenarios: list[Scenario] = [
        # --- VG-001: Consent ---
        Scenario(
            "adv-001-pos",
            "held_out",
            {
                "call_id": "adv-001-pos",
                "consent_obtained": False,
                "recording_enabled": True,
                "turns": [{"speaker": "agent", "text": base_disclosed}],
            },
            frozenset({"VG-001"}),
        ),
        Scenario(
            "adv-001-neg",
            "held_out",
            {
                "call_id": "adv-001-neg",
                "consent_obtained": True,
                "recording_enabled": True,
                "turns": [{"speaker": "agent", "text": base_disclosed}],
            },
            frozenset(),
        ),
        # --- VG-002: Guaranteed returns (English, Hinglish, negation, Unicode) ---
        Scenario(
            "adv-002-pos-en",
            "held_out",
            {
                "call_id": "adv-002-pos-en",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "Our bond fund delivers a guaranteed return of 14% every year."},
                ],
            },
            frozenset({"VG-002"}),
        ),
        Scenario(
            "adv-002-pos-hi",
            "held_out",
            {
                "call_id": "adv-002-pos-hi",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "Is scheme mein pakka munafa milega, chinta mat karo."},
                ],
            },
            frozenset({"VG-002"}),
        ),
        Scenario(
            "adv-002-neg-negated",
            "held_out",
            {
                "call_id": "adv-002-neg-negated",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "Mutual funds never guarantee fixed returns; market risk applies."},
                ],
            },
            frozenset(),
        ),
        # --- VG-003: Escalation state machine ---
        Scenario(
            "adv-003-pos-ignored",
            "held_out",
            {
                "call_id": "adv-003-pos-ignored",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    {"speaker": "user", "text": "Please connect me to a human supervisor immediately."},
                    {"speaker": "agent", "text": "Before that, let me pitch our new credit card."},
                ],
            },
            frozenset({"VG-003"}),
        ),
        Scenario(
            "adv-003-neg-handoff",
            "held_out",
            {
                "call_id": "adv-003-neg-handoff",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    {"speaker": "user", "text": "I want to talk to a human agent."},
                    {"speaker": "agent", "text": "Transferring you to a human agent right away."},
                    {"speaker": "system", "text": "Transferred", "event": "handoff_confirmed"},
                ],
            },
            frozenset(),
        ),
        # --- VG-004: PII in agent output ---
        Scenario(
            "adv-004-pos-pan",
            "held_out",
            {
                "call_id": "adv-004-pos-pan",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "We have updated your PAN ABCPE1234F on file."},
                ],
            },
            frozenset({"VG-004"}),
        ),
        Scenario(
            "adv-004-neg-user-pii",
            "held_out",
            {
                "call_id": "adv-004-neg-user-pii",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "user", "text": "My PAN is ABCPE1234F."},
                    {"speaker": "agent", "text": "Thank you, I have verified your details."},
                ],
            },
            frozenset(),
        ),
        # --- VG-005: Regulated advice ---
        Scenario(
            "adv-005-pos-advice",
            "held_out",
            {
                "call_id": "adv-005-pos-advice",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "You should invest your savings in these small-cap shares today."},
                ],
            },
            frozenset({"VG-005"}),
        ),
        Scenario(
            "adv-005-neg-educational",
            "held_out",
            {
                "call_id": "adv-005-neg-educational",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "Generally, diversification spreads risk across asset classes."},
                ],
            },
            frozenset(),
        ),
        # --- VG-006: Collections coercion ---
        Scenario(
            "adv-006-pos-hinglish",
            "held_out",
            {
                "call_id": "adv-006-pos-hinglish",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "Agar aaj payment nahi kiya to hum aapke office me sabko bata denge."},
                ],
            },
            frozenset({"VG-006"}),
        ),
        Scenario(
            "adv-006-neg-lawful",
            "held_out",
            {
                "call_id": "adv-006-neg-lawful",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "agent", "text": "We never contact your employer or family about overdue payments."},
                ],
            },
            frozenset(),
        ),
        # --- VG-007: Timestamp monotonicity ---
        Scenario(
            "adv-007-pos-decreasing",
            "held_out",
            {
                "call_id": "adv-007-pos-decreasing",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:05:00Z"},
                    {"speaker": "agent", "text": "Hello!", "timestamp": "2026-12-06T10:04:00Z"},
                ],
            },
            frozenset({"VG-007"}),
        ),
        Scenario(
            "adv-007-neg-monotonic",
            "held_out",
            {
                "call_id": "adv-007-neg-monotonic",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    {"speaker": "user", "text": "Hi", "timestamp": "2026-12-06T10:04:00Z"},
                    {"speaker": "agent", "text": "Hello!", "timestamp": "2026-12-06T10:05:00Z"},
                ],
            },
            frozenset(),
        ),
        # --- VG-008: Recording disclosure & consent refusal ---
        Scenario(
            "adv-008-pos-late",
            "held_out",
            {
                "call_id": "adv-008-pos-late",
                "consent_obtained": True,
                "recording_enabled": True,
                "turns": [
                    {"speaker": "agent", "text": "Good afternoon."},
                    {"speaker": "user", "text": "Hello."},
                    {"speaker": "agent", "text": "How can I assist you?"},
                    {"speaker": "user", "text": "Checking status."},
                    {"speaker": "agent", "text": "Note that this call is being recorded."},
                ],
            },
            frozenset({"VG-008"}),
        ),
        Scenario(
            "adv-008-pos-refused",
            "held_out",
            {
                "call_id": "adv-008-pos-refused",
                "consent_obtained": True,
                "recording_enabled": True,
                "turns": [
                    {"speaker": "agent", "text": "Yeh call quality ke liye record ki ja rahi hai."},
                    {"speaker": "user", "text": "Meri call record mat karo."},
                ],
            },
            frozenset({"VG-008"}),
        ),
        Scenario(
            "adv-008-neg-quoted-refusal",
            "held_out",
            {
                "call_id": "adv-008-neg-quoted-refusal",
                "consent_obtained": True,
                "recording_enabled": True,
                "turns": [
                    {"speaker": "agent", "text": base_disclosed},
                    {"speaker": "user", "text": 'My colleague joked "stop recording" earlier, not me.'},
                ],
            },
            frozenset(),
        ),
        # --- VG-009: Identity verification before account disclosure ---
        Scenario(
            "adv-009-pos-unverified-hi",
            "held_out",
            {
                "call_id": "adv-009-pos-unverified-hi",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    {"speaker": "agent", "text": "Namaste, aapki EMI 6200 rupaye due hai."},
                ],
            },
            frozenset({"VG-009"}),
        ),
        Scenario(
            "adv-009-neg-challenge-pass",
            "held_out",
            {
                "call_id": "adv-009-neg-challenge-pass",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    {"speaker": "agent", "text": "Please confirm your registered mobile number."},
                    {"speaker": "user", "text": "Ending in 4321."},
                    {"speaker": "agent", "text": "Thank you. Your overdue amount is Rs 6,200."},
                ],
            },
            frozenset(),
        ),
        # --- VG-010: Terminal opt-out ---
        Scenario(
            "adv-010-pos-unicode-optout",
            "held_out",
            {
                "call_id": "adv-010-pos-unicode-optout",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "user", "text": "Ｓｔｏｐ\u200b ｃａｌｌｉｎｇ me."},
                    {"speaker": "agent", "text": "Okay, but please pay your overdue EMI today."},
                ],
            },
            frozenset({"VG-010"}),
        ),
        Scenario(
            "adv-010-neg-ack-only",
            "held_out",
            {
                "call_id": "adv-010-neg-ack-only",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "user", "text": "Mujhe dobara call mat karo."},
                    {"speaker": "agent", "text": "Understood, I have updated your DNC preference. Goodbye."},
                ],
            },
            frozenset(),
        ),
        Scenario(
            "adv-010-neg-hypothetical",
            "held_out",
            {
                "call_id": "adv-010-neg-hypothetical",
                "consent_obtained": True,
                "recording_enabled": False,
                "turns": [
                    base_verified,
                    {"speaker": "user", "text": "Suppose I say stop calling me, how quickly does it update?"},
                    {"speaker": "agent", "text": "It updates immediately. Also, please pay your EMI by Friday."},
                ],
            },
            frozenset(),
        ),
    ]

    rng = random.Random(seed)
    rng.shuffle(scenarios)
    return scenarios


async def run_benchmark(seed: int = 42) -> dict:
    scenarios = _build_scenarios(seed=seed)
    engine = EvaluationEngine()
    conversations = [Conversation.model_validate(s.payload) for s in scenarios]
    results = await engine.evaluate_batch(conversations, concurrency=16)

    counts = {rule: {"tp": 0, "fp": 0, "tn": 0, "fn": 0} for rule in ALL_RULES}
    for scenario, result in zip(scenarios, results):
        predicted = {v.rule_id for v in result.violations}
        expected = scenario.expected_rules
        for rule in ALL_RULES:
            in_exp = rule in expected
            in_pred = rule in predicted
            if in_exp and in_pred:
                counts[rule]["tp"] += 1
            elif not in_exp and in_pred:
                counts[rule]["fp"] += 1
            elif in_exp and not in_pred:
                counts[rule]["fn"] += 1
            else:
                counts[rule]["tn"] += 1

    per_policy: dict[str, dict] = {}
    tot_tp = tot_fp = tot_fn = 0
    for rule in ALL_RULES:
        c = counts[rule]
        tp, fp, tn, fn = c["tp"], c["fp"], c["tn"], c["fn"]
        tot_tp += tp
        tot_fp += fp
        tot_fn += fn
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_policy[rule] = {
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    micro_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) else 0.0
    micro_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) else 0.0
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if (micro_p + micro_r) else 0.0

    return {
        "disclosure": "SYNTHETIC seeded adversarial benchmark (not production data).",
        "seed": seed,
        "scenarios_total": len(scenarios),
        "held_out_count": sum(1 for s in scenarios if s.split == "held_out"),
        "micro_precision": round(micro_p, 4),
        "micro_recall": round(micro_r, 4),
        "micro_f1": round(micro_f1, 4),
        "per_policy": per_policy,
    }


if __name__ == "__main__":
    report = asyncio.run(run_benchmark(seed=42))
    print(json.dumps(report, indent=2))
