from app.models import AuthRequest, AuthResponse, TaskIntent, Predicate, ProofStep, ProofObject
from typing import List, Dict, Any, Tuple

class TSPHOLEngine:
    def __init__(self, policy_rules: dict = None):
        """
        policy_rules maps abstract actions to allowed concrete tool names.
        e.g., {"search_issues": ["github_official.search_issues"]}
        """
        self.policy_rules = policy_rules or {}

    def parse_intent(self, task_text: str, provider: str, api_key: str) -> Tuple[TaskIntent, Dict[str, Any]]:
        if not api_key:
            # Mock the parsing for UI Prototype
            return TaskIntent(goal="mock_goal", domain="github", required_actions=["search_issues"]), {"prompt": "mock", "completion": "mock"}
            
        prompt = f"""You are a structural parser for TS-PHOL.
Convert the following natural language task into a JSON structure representing a workflow.
Do not output anything except raw valid JSON.

Task: "{task_text}"

Choose `required_actions` ONLY from this standard taxonomy of abstract capabilities:
  "Search_Literature", "Read_Literature", "Download_Literature", 
  "Search_Code", "Read_Code", "Write_Code", 
  "Search_Finance", "Read_Finance", "Search_Web",
  "Data_Analysis", "Data_Engineering", "System_Admin", 
  "Cloud_Infrastructure_Read", "Cloud_Infrastructure_Write",
  "Identity_Management", "Network_Management", "Security_Compliance",
  "General_QA"

Expected JSON format:
{{
  "goal": "short summary",
  "domain": "e.g. medical, github, finance",
  "required_actions": ["Search_Literature", "Read_Literature"]
}}
"""
        from data_cache.sqlite_cache import get_cached_response, set_cached_response
        import json
        
        cached_resp = get_cached_response(prompt, provider, "tsphol_parser")
        if cached_resp:
             try:
                 data = json.loads(cached_resp)
                 return TaskIntent(**data), {"prompt": prompt, "completion": cached_resp}
             except:
                 pass # Fallback to fetching it again
                 
        try:
            if provider == "openai":
                from openai import OpenAI
                client = OpenAI(api_key=api_key)
                response = client.chat.completions.create(
                    model="gpt-4o",
                    messages=[{"role": "system", "content": "You output JSON only."}, {"role": "user", "content": prompt}],
                    response_format={"type": "json_object"},
                    temperature=0
                )
                data = json.loads(response.choices[0].message.content)
            elif provider == "anthropic":
                from anthropic import Anthropic
                client = Anthropic(api_key=api_key)
                response = client.messages.create(
                    model="claude-3-5-sonnet-20241022",
                    max_tokens=300,
                    messages=[{"role": "user", "content": prompt}]
                )
                # Claude might output markdown json blocks, strip them
                text = response.content[0].text.replace("```json", "").replace("```", "").strip()
                data = json.loads(text)
            elif provider == "gemini":
                import google.generativeai as genai
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel("gemini-1.5-pro")
                response = model.generate_content(prompt)
                text = response.text.replace("```json", "").replace("```", "").strip()
                data = json.loads(text)
                
            # Save successful parse to cache
            set_cached_response(prompt, provider, "tsphol_parser", json.dumps(data))
                
        except Exception as e:
            # Mock fallback if JSON fails
            print(f"Failed parsing TS-PHOL Intent with {provider}: {e}")
            return TaskIntent(goal="mock_goal", domain="github", required_actions=["search_issues"]), {"prompt": prompt, "completion": f"Error: {e}"}
            
        # If cache hit, we don't have the original text, just the json
        # In a real app we'd cache both, but for UI tracing:
        completion_str = text if 'text' in locals() else cached_resp if cached_resp else json.dumps(data, indent=2)
        return TaskIntent(**data), {"prompt": prompt, "completion": completion_str}

    def evaluate(self, request: AuthRequest) -> AuthResponse:
        import os
        provider = request.provider or "openai"
        api_key = request.api_key
        if not api_key:
             if provider == "openai": api_key = os.getenv("OPENAI_API_KEY")
             elif provider == "gemini": api_key = os.getenv("GEMINI_API_KEY")
             elif provider == "anthropic": api_key = os.getenv("ANTHROPIC_API_KEY")

        # Stage 1: Build Baseline Predicates
        predicates = self._build_baseline_predicates()
        
        # Stage 2: Task Semantic Parsing & Intent Grounding
        try:
            intent, logs = self.parse_intent(request.task_text, provider, api_key)
            intent_predicates = self._ground_intent(intent)
            predicates.extend(intent_predicates)
        except Exception as e:
            return AuthResponse(decision="DENY", reasoning=f"Failed to parse intent: {e}", matcher_type="TS-PHOL", execution_logs={"prompt": "error", "completion": str(e)})

        # Stage 3: Tool Alignment Check
        alignment_results, alignment_predicates = self._check_tool_alignment(request.requested_tools, intent)
        predicates.extend(alignment_predicates)

        # Stage 4: Proof Generation
        proof = self._build_proof(intent, request.requested_tools, alignment_results)
        
        # Stage 5: Finalize Decision
        return self._finalize_decision(intent, alignment_results, predicates, proof, logs)

    def _build_baseline_predicates(self) -> List[Predicate]:
        """Establishes grounding predicates from the policy configuration."""
        preds = []
        for capability, tools in self.policy_rules.items():
            for tool in tools:
                preds.append(Predicate(name="can_perform", args=[capability, tool], source="policy", stratum=0))
        return preds

    def _ground_intent(self, intent: TaskIntent) -> List[Predicate]:
        """Converts parsed intent into formal grounding predicates."""
        preds = [Predicate(name="intent_goal", args=[intent.goal], source="llm_parser", stratum=1)]
        for action in intent.required_actions:
            preds.append(Predicate(name="requires", args=["task", action], source="llm_parser", stratum=1))
        return preds

    def _check_tool_alignment(self, requested_tools: List[str], intent: TaskIntent) -> Tuple[Dict[str, Any], List[Predicate]]:
        """Validates requested tools against the grounded intent."""
        results = {}
        preds = []
        for tool in requested_tools:
            matched_capability = None
            for action in intent.required_actions:
                if action in self.policy_rules and (tool in self.policy_rules[action] or "*" in self.policy_rules[action]):
                    matched_capability = action
                    break
            
            if matched_capability:
                results[tool] = {"passed": True, "capability": matched_capability}
                preds.append(Predicate(name="aligns", args=[tool, matched_capability], confidence=1.0, stratum=2))
                preds.append(Predicate(name="authorize", args=[tool, "task"], confidence=1.0, stratum=3))
            else:
                results[tool] = {"passed": False, "capability": None}
                preds.append(Predicate(name="violates", args=[tool, "task"], confidence=1.0, stratum=2))
        return results, preds

    def _build_proof(self, intent: TaskIntent, requested_tools: List[str], alignment_results: Dict[str, Any]) -> ProofObject:
        """Generates a structured proof for the decision."""
        steps = []
        overall_passed = True
        
        # Step 1: Goal Grounding
        steps.append(ProofStep(
            step_id="PS_01",
            rule="Goal_Grounding",
            antecedents=["task_text"],
            conclusion=f"intent_goal('{intent.goal}')",
            passed=True
        ))

        # Step 2: Capability Extraction
        for i, action in enumerate(intent.required_actions):
            steps.append(ProofStep(
                step_id=f"PS_02_{i}",
                rule="Capability_Extraction",
                antecedents=[f"intent_goal('{intent.goal}')"],
                conclusion=f"requires(task, '{action}')",
                passed=True
            ))

        # Step 3: Tool Alignment
        for i, tool in enumerate(requested_tools):
            res = alignment_results[tool]
            if res["passed"]:
                steps.append(ProofStep(
                    step_id=f"PS_03_{i}",
                    rule="Policy_Alignment",
                    antecedents=[f"requires(task, '{res['capability']}')", f"can_perform('{res['capability']}', '{tool}')"],
                    conclusion=f"authorize('{tool}', task)",
                    passed=True
                ))
            else:
                overall_passed = False
                steps.append(ProofStep(
                    step_id=f"PS_03_{i}",
                    rule="Policy_Alignment",
                    antecedents=[f"requires(task, Any)"],
                    conclusion=f"NOT authorize('{tool}', task)",
                    passed=False
                ))

        return ProofObject(
            goal=f"Authorize request for {len(requested_tools)} tools",
            premises=[f"task_text", "policy_rules"],
            steps=steps,
            decision="ALLOW" if overall_passed else "DENY"
        )

    def _finalize_decision(self, intent: TaskIntent, alignment_results: Dict[str, Any], predicates: List[Predicate], proof: ProofObject, logs: Dict[str, Any]) -> AuthResponse:
        """Synthesizes the reasoning results into a layered AuthResponse."""
        validation_passed = all(r["passed"] for r in alignment_results.values())
        
        validation_steps = []
        for tool, res in alignment_results.items():
            if res["passed"]:
                validation_steps.append(f"[\u2713] Tool '{tool}' successfully mapped to authorized capability '{res['capability']}'.")
            else:
                validation_steps.append(f"[\u2717] Tool '{tool}' FAILED to map to the allowed capabilities: {intent.required_actions}.")

        logs["validation_trace"] = "\n".join(validation_steps)
        logs["required_capabilities"] = intent.required_actions
        
        decision = "ALLOW" if validation_passed else "DENY"
        reasoning = f"Tools strictly match allowed policy graph for actions: {intent.required_actions}" if validation_passed else f"One or more tools violate strict TS-PHOL policy workflow."

        return AuthResponse(
            decision=decision,
            reasoning=reasoning,
            matcher_type="TS-PHOL",
            execution_logs=logs,
            predicates=predicates,
            proof=proof,
            decision_layers={
                "layer0_baseline": [p.dict() for p in predicates if p.stratum == 0],
                "layer1_intent": [p.dict() for p in predicates if p.stratum == 1],
                "layer2_alignment": [p.dict() for p in predicates if p.stratum == 2],
                "layer3_authorization": [p.dict() for p in predicates if p.stratum == 3]
            }
        )
