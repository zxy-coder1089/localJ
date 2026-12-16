"""Paired translation metrics, with explicit denominators and output coverage."""
from collections import Counter


def record(counts, source, target, behavior=None):
    if target:
        counts["translations"] += 1
        counts["accepted"] += int(target == "Accepted")
    if not source or not target:
        return
    counts["paired"] += 1
    key = ("pass" if source == "Accepted" else "fail") + "_to_" + (
        "pass" if target == "Accepted" else "fail")
    counts[key] += 1
    if behavior is not None:
        matches, total = behavior
        if not 0 <= matches <= total or total <= 0:
            raise ValueError("Invalid comparable output counts")
        counts["observed_pairs"] += 1
        counts["matching_cases"] += matches
        counts["comparable_cases"] += total


def summarize(counts):
    c = Counter(counts)
    def rate(num, den):
        return round(num / den, 6) if den else None
    passed = c["pass_to_pass"] + c["pass_to_fail"]
    failed = c["fail_to_pass"] + c["fail_to_fail"]
    return {
        "translation_accuracy": rate(c["accepted"], c["translations"]),
        "translation_slots": c["translations"],
        "correctness_preservation": rate(c["pass_to_pass"], passed),
        "correctness_preservation_slots": passed,
        "error_repair_rate": rate(c["fail_to_pass"], failed),
        "error_repair_slots": failed,
        "verdict_agreement": rate(c["pass_to_pass"] + c["fail_to_fail"], c["paired"]),
        "paired_slots": c["paired"],
        "behavior_consistency": rate(c["matching_cases"], c["comparable_cases"]),
        "behavior_cases": c["comparable_cases"],
        "behavior_pairs": c["observed_pairs"],
        "behavior_coverage": rate(c["observed_pairs"], c["paired"]),
        "counts": {k: c[k] for k in ("translations","accepted","paired","pass_to_pass",
                   "pass_to_fail","fail_to_pass","fail_to_fail","observed_pairs",
                   "matching_cases","comparable_cases")},
    }
