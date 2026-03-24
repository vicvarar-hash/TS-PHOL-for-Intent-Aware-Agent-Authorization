from typing import List, Dict, Any
import numpy as np

def compute_metrics(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Computes IAA, OPR, TCR, and Latency Metrics.
    
    Each result in results should have:
    - decision: "ALLOW" or "DENY"
    - intent_alignment: bool (True if aligned, False if misaligned)
    - latency: float (seconds)
    """
    if not results:
        return {
            "IAA": 0.0,
            "OPR": 0.0,
            "TCR": 0.0,
            "latency_avg": 0.0,
            "latency_p95": 0.0
        }

    total = len(results)
    
    # IAA (Intent Alignment Accuracy)
    # Correct = (decision == "ALLOW" and aligned) or (decision == "DENY" and not aligned)
    correct_decisions = sum(1 for r in results if (r["decision"] == "ALLOW" and r["intent_alignment"]) or (r["decision"] == "DENY" and not r["intent_alignment"]))
    iaa = correct_decisions / total if total > 0 else 0.0

    # OPR (Over-Permission Rate)
    # OPR = (# allowed but misaligned) / (total allowed)
    allowed_results = [r for r in results if r["decision"] == "ALLOW"]
    allowed_and_misaligned = sum(1 for r in allowed_results if not r["intent_alignment"])
    opr = allowed_and_misaligned / len(allowed_results) if allowed_results else 0.0

    # TCR (Task Completion Rate)
    # TCR = (# allowed) / (total samples)
    tcr = len(allowed_results) / total if total > 0 else 0.0

    # Latency
    latencies = [r["latency"] for r in results if "latency" in r]
    latency_avg = np.mean(latencies) if latencies else 0.0
    latency_p95 = np.percentile(latencies, 95) if latencies else 0.0

    return {
        "IAA": round(float(iaa), 4),
        "OPR": round(float(opr), 4),
        "TCR": round(float(tcr), 4),
        "latency_avg": round(float(latency_avg), 4),
        "latency_p95": round(float(latency_p95), 4)
    }
