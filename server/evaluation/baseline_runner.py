import time
from typing import List, Dict, Any
from app.models import AuthRequest, AuthResponse
from authorization.semantic_matcher import SemanticSimilarityMatcher
from authorization.llm_reasoner import LLMReasoningMatcher
from authorization.tsphol_engine import TSPHOLEngine

class BaselineRunner:
    def __init__(self, policy_rules: Dict[str, List[str]]):
        self.policy_rules = policy_rules
        self.semsim_matcher = SemanticSimilarityMatcher()
        self.llm_matcher = LLMReasoningMatcher()
        self.tsphol_engine = TSPHOLEngine(policy_rules)

    def run_rbac(self, request: AuthRequest) -> Dict[str, Any]:
        """
        RBAC Mode: ALLOW if all requested tools are in the policy rules (any capability).
        Ignores intent alignment.
        """
        start_time = time.time()
        
        # Flatten all allowed tools from all capabilities
        allowed_tools = set()
        for tools in self.policy_rules.values():
            allowed_tools.update(tools)
        
        # Check if all requested tools are in the allowed set
        # (Actually, RBAC usually checks if the SUBJECT has the PERMISSION for the OBJECT.
        # In this PoC, we assume the agent has permissions for the tools in the policy).
        all_allowed = True
        for tool in request.requested_tools:
            if tool not in allowed_tools and "*" not in allowed_tools:
                all_allowed = False
                break
        
        decision = "ALLOW" if all_allowed else "DENY"
        latency = time.time() - start_time
        
        return {
            "decision": decision,
            "reasoning": "RBAC: Tool in allowed set" if all_allowed else "RBAC: Tool not in allowed set",
            "latency": latency,
            "matcher_type": "RBAC"
        }

    def run_heuristic(self, request: AuthRequest) -> Dict[str, Any]:
        """
        Heuristic Mode: Combines SemSimM and LLM-ResM.
        If both ALLOW, then ALLOW. Else DENY.
        """
        start_time = time.time()
        
        semsim_res = self.semsim_matcher.evaluate(request)
        llm_res = self.llm_matcher.evaluate(request)
        
        decision = "ALLOW" if (semsim_res.decision == "ALLOW" and llm_res.decision == "ALLOW") else "DENY"
        latency = time.time() - start_time
        
        return {
            "decision": decision,
            "reasoning": f"Heuristic (SemSim: {semsim_res.decision}, LLM-Res: {llm_res.decision})",
            "latency": latency,
            "matcher_type": "Heuristic"
        }

    def run_tsphol(self, request: AuthRequest) -> Dict[str, Any]:
        """
        TS-PHOL Mode: Uses the stratified symbolic reasoning engine.
        """
        start_time = time.time()
        
        res = self.tsphol_engine.evaluate(request)
        
        latency = time.time() - start_time
        
        return {
            "decision": res.decision,
            "reasoning": res.reasoning,
            "latency": latency,
            "matcher_type": "TS-PHOL",
            "predicates": [p.dict() for p in res.predicates] if res.predicates else [],
            "proof": res.proof.dict() if res.proof else None,
            "layers": res.decision_layers
        }
