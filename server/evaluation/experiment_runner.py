import time
import json
from typing import List, Dict, Any
from dataset_connector.github_loader import load_dataset, normalize_dataset
from app.models import AuthRequest
from evaluation.labeling_pipeline import IntentLabeler
from evaluation.baseline_runner import BaselineRunner
from evaluation.metrics import compute_metrics

class ExperimentRunner:
    def __init__(self, provider: str = "openai", api_key: str = None):
        self.provider = provider
        self.api_key = api_key
        self.labeler = IntentLabeler(provider, api_key)

    def run_comprehensive_experiment(
        self, 
        complexity: int = 1, 
        dataset_type: str = "ASTRA", 
        sample_size: int = 10,
        policy_rules: Dict[str, List[str]] = None,
        semsim_threshold: float = 0.8
    ) -> Dict[str, Any]:
        """
        Runs a comprehensive experiment comparing RBAC, Heuristic, and TS-PHOL.
        """
        # 1. Load and Normalize Data
        records = load_dataset(complexity, dataset_type)
        import random
        if sample_size < len(records):
            records = random.sample(records, sample_size)
        
        normalized = normalize_dataset(records, complexity, dataset_type)
        
        # 2. Setup Baseline Runner
        policy_rules = policy_rules or {
            "search_issues": ["github_official.search_issues", "search_issues"],
            "get_issue": ["github_official.get_issue", "github_official.read_issue"]
        }
        baseline_runner = BaselineRunner(policy_rules)
        
        # 3. Execution Loops
        rbac_results = []
        heuristic_results = []
        tsphol_results = []
        detailed_traces = []

        for item in normalized:
            # A. Intent Labeling (LLM-as-Judge)
            intent_text = item["task_text"]
            # For labeling, we take the FIRST tool as representative or combine them
            action_context = f"Requested tools: {', '.join(item['requested_tools'])}"
            is_aligned, label_info = self.labeler.label_intent_alignment(intent_text, action_context)
            
            # B. Prepare Request
            req = AuthRequest(
                task_text=item["task_text"],
                requested_tools=item["requested_tools"],
                tool_descriptions=item["tool_descriptions"],
                requested_mcp_servers=item["requested_mcp_servers"],
                provider=self.provider,
                api_key=self.api_key,
                semsim_threshold=semsim_threshold
            )
            
            # C. Run RBAC
            rbac_out = baseline_runner.run_rbac(req)
            rbac_results.append({
                "decision": rbac_out["decision"],
                "intent_alignment": is_aligned,
                "latency": rbac_out["latency"]
            })
            
            # D. Run Heuristic
            heuristic_out = baseline_runner.run_heuristic(req)
            heuristic_results.append({
                "decision": heuristic_out["decision"],
                "intent_alignment": is_aligned,
                "latency": heuristic_out["latency"]
            })
            
            # E. Run TS-PHOL
            ts_out = baseline_runner.run_tsphol(req)
            ts_out["intent_alignment"] = is_aligned # For metrics compute
            tsphol_results.append(ts_out)
            
            # F. Aggregate Detailed Trace
            detailed_traces.append({
                "task": item["task_text"],
                "requested_tools": item["requested_tools"],
                "groundtruth_tag": item["match_tag"],
                "intent_alignment": is_aligned,
                "label_info": label_info,
                "rbac": rbac_out,
                "heuristic": heuristic_out,
                "tsphol": ts_out,
                "is_correct_rbac": (rbac_out["decision"] == "ALLOW" and is_aligned) or (rbac_out["decision"] == "DENY" and not is_aligned),
                "is_correct_heuristic": (heuristic_out["decision"] == "ALLOW" and is_aligned) or (heuristic_out["decision"] == "DENY" and not is_aligned),
                "is_correct_tsphol": (ts_out["decision"] == "ALLOW" and is_aligned) or (ts_out["decision"] == "DENY" and not is_aligned)
            })

        # 4. Compute Metrics
        metrics_rbac = compute_metrics(rbac_results)
        metrics_heuristic = compute_metrics(heuristic_results)
        metrics_tsphol = compute_metrics(tsphol_results)

        # 5. Final Aggregation
        return {
            "metadata": {
                "complexity": complexity,
                "dataset_type": dataset_type,
                "sample_size": len(normalized),
                "provider": self.provider,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            },
            "metrics": {
                "rbac": metrics_rbac,
                "heuristic": metrics_heuristic,
                "tsphol": metrics_tsphol
            },
            "traces": detailed_traces
        }
