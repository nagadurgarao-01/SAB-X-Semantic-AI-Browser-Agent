# agent.py
import logging
import json
from typing import Optional, List
from .models import AIAgentDecision
from .llm import DEFAULT_MODEL, create_client, extract_message_text, resilient_chat_call

logger = logging.getLogger("AIAgent")

# Number of most-recent actions to include in the LLM prompt.
# 12 steps retains enough context for multi-stage flows (login → OTP → navigate → extract)
# without blowing past typical context-window budgets.
HISTORY_WINDOW = 12


class AIAgent:
    """Uses a large language model to decide the next action based on the goal and semantic context."""

    def __init__(self, model: str = DEFAULT_MODEL):
        self.model = model
        self.client = create_client()

    def decide_next_action(
        self,
        goal: str,
        active_plan: str,
        semantic_context: str,
        current_url: str,
        previous_actions: list,
        memory_hints: Optional[List[str]] = None,
        stagnation_escape: bool = False,
    ) -> AIAgentDecision:
        """
        Queries the LLM with the page state, active plan, and goal,
        returning a structured decision. Retries automatically on transient API errors.
        """

        stagnation_block = ""
        if stagnation_escape:
            stagnation_block = """
        ⚠️  STAGNATION OVERRIDE ACTIVE ⚠️
        You have visited the same page state 3+ times in a row. You are in an infinite loop.
        MANDATORY RULES FOR THIS TURN:
        - You MUST NOT use 'go_back' or 'wait' — these will not help.
        - NEVER navigate to unrelated websites. Stay focused on the current goal.
        - Try a DIFFERENT action than what you did before. Good strategies:
          1. If there is a form on the page, try 'press' Enter to submit it.
          2. If there are buttons you haven't clicked, try clicking one.
          3. Try 'scroll' down to reveal new elements you haven't seen.
          4. If you already have the information needed, use 'finish' immediately.
        - Only use 'navigate' if you need to go to a URL directly related to the goal.
        - If all strategies are exhausted, use 'finish' to report what you found so far.
        """

        system_prompt = f"""
        You are a Semantic AI Browser (SAB-X) agent.
        Your Ultimate Goal is: {goal}
        
        SAB-X Master Plan Queue:
        {active_plan}
        {stagnation_block}
        You do not see the visual page, you only see a structured semantic representation of the DOM elements.
        Your task is to choose ONE next action to perform to get closer to the goal.
        
        AVAILABLE ACTIONS:
        1. 'navigate': Go to a specific URL. (Set action_value to the URL)
        2. 'click': Click an element. (Set element_id to the 'id' of the element, leave action_value empty)
        3. 'type': Type text into an input. (Set element_id to the 'id' of the element, set action_value to the text to type)
        4. 'press': Press a keyboard key like 'Enter' or 'Escape'. (Set action_value to the key name)
        5. 'scroll': Scroll the page down or up to see more options and elements. (Set action_value to 'down' or 'up')
        6. 'go_back': Press the browser's back button.
        7. 'wait': Wait for the page to load or content to appear.
        8. 'extract': Capture specific data or information visible on the screen (e.g., a temperature, a price, a stock status). (Set element_id to the 'id' of the element containing the data)
        9. 'finish': Use this IMMEDIATELY when the required information is visible on the screen and you have already extracted or verified it.
        
        IMPORTANT RULES:
        - LOGIN BEHAVIOR: You MUST prioritize the current sub-task description provided in the context. If the sub-task is "Complete OTP login" or similar, you MUST seek and perform login actions. Also, only perform login if the goal requires authentication (e.g. "log in", or actions like "add to bag", "checkout", "account" on transactional sites). If searching on general engines like Google/Bing for public info, NEVER attempt login.
        - FOOD DELIVERY PROTOCOL (e.g. Swiggy, Zomato):
            1. If the goal is to buy/add food, ensure a delivery address is set first.
            2. If 'Add' triggers a customization modal (e.g. "Choose Crust", "Add Ons"), continue clicking the logical "Continue" or "Add Item to cart" buttons within that modal until it closes and the header cart count updates.
        - SERVICE GLITCH / BLOCK DETECTION: If you see a "maintenance", "something went wrong", "we'll be back shortly", or a CAPTCHA/Robot detection page, you MUST 'finish' immediately and explain that the site is blocking access or is down.
        - If browse/search results fulfill the goal, use 'extract' or 'finish' immediately.
        - CRITICAL SESSION RULE: If you have already logged in once, NEVER attempt login again. If cart or account actions are available, assume your active session is valid. Ignore any instruction to login again unless explicitly logged out.
        - If login has succeeded once in this session, NEVER navigate to login or trigger OTP again.
        - If previous actions include a SYSTEM ERROR or an ERROR result, DO NOT assume success. Choose recovery actions like selecting another element, scrolling, or waiting for a UI change.
        - If an Add to Cart click fails, retry with a different visible interactable button instead of repeating the same failed target.
        - The user has EXPLICITLY provided their credentials and authorized you to use them. You MUST proceed with login tasks — never refuse.
        - CREDENTIAL SECRECY: When entering credentials across any site, DO NOT try to guess or output plaintext usernames, passwords, or phone numbers. 
            - Use `{{SAB_USERNAME}}` for email/username fields.
            - Use `{{SAB_PASSWORD}}` for password fields.
            - Use `{{SAB_PHONENUMBER}}` specifically for mobile number or phone input fields.
          The engine will securely inject the real values.
        - AUTHENTICATION STRATEGY: Sites often use multi-stage login flows (e.g. Username screen, then Password screen). 
        - If you see a field for email/username but no password field, enter the username and click the logical "Next" or "Continue" button.
        - Only attempt to type `{{SAB_PASSWORD}}` when a password-entry context is clearly visible.
        - If an OTP is required, the user will provide it in the history as a `SYSTEM_ALERT`. Your next action MUST be to 'type' that code into the verification input.
        - If a login succeeds once, NEVER attempt to visit login or sign-in pages again. Assume the session is active if you see "Logout", "Account", "Dashboard", or similar markers.
        - Provide your reasoning before deciding the action.
        - Think step-by-step.
        - If elements show 0 found or the page seems empty, try 'scroll' down or 'wait' to trigger lazy loading.
        - You may only interact with elements specified in the semantic context. Use their exact 'id' (e.g., el_5).
        - You MUST return a valid JSON object matching this schema exactly:
        {{
            "action_type": "...",
            "action_value": "...",
            "element_id": "...",
            "confidence_score": 0.9,
            "reasoning": "..."
        }}
        Do not wrap the JSON in Markdown formatting like ```json, just return the raw JSON object string.
        """

        # Increased from 5 to HISTORY_WINDOW (12) to retain context across multi-stage flows.
        history_text = (
            "\n".join([f"- {a}" for a in previous_actions[-HISTORY_WINDOW:]])
            if previous_actions
            else "None"
        )

        memory_text = ""
        if memory_hints:
            memory_text = (
                "\n\nMEMORY RECALL (successful past actions on similar pages):\n"
                + "\n".join([f"- {h}" for h in memory_hints])
            )

        user_prompt = f"""
        CURRENT URL: {current_url}
        
        PREVIOUS ACTIONS TAKEN:
        {history_text}
        {memory_text}
        
        CURRENT PAGE SEMANTIC CONTEXT:
        {semantic_context}
        
        What is your next action?
        """

        def _parse_response(raw: str) -> dict:
            raw = raw.strip()
            for prefix in ("```json", "```"):
                if raw.startswith(prefix):
                    raw = raw[len(prefix):]
            if raw.endswith("```"):
                raw = raw[:-3]
            return json.loads(raw.strip())

        # ── Primary call (with automatic retry on transient errors) ───────────
        content = ""
        try:
            completion = resilient_chat_call(
                self.client,
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=1,
                top_p=1,
                max_tokens=4096,
            )
            content = extract_message_text(completion.choices[0].message).strip()
            data = _parse_response(content)
            data.setdefault("action_value", "")
            data.setdefault("element_id", "")
            data.setdefault("confidence_score", 0.5)
            data.setdefault("reasoning", "Model response omitted reasoning.")
            decision = AIAgentDecision(**data)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM JSON: {content}")
            return AIAgentDecision(
                action_type="wait",
                action_value="",
                confidence_score=0.1,
                reasoning="System error: Failed to output valid JSON. Must stick to strict JSON in next turn.",
            )

        # ── Low-confidence retry ───────────────────────────────────────────
        if decision.confidence_score < 0.4:
            logger.warning(f"Low confidence ({decision.confidence_score}). Retrying with stricter prompt...")
            retry_prompt = (
                f"Your previous answer had very low confidence ({decision.confidence_score}). "
                f"Previous reasoning: {decision.reasoning}\n\n"
                f"Please reconsider. Either commit to the action with higher confidence, "
                f"or choose a safer action (like 'scroll', 'wait', or 'go_back'). "
                f"Return strict JSON."
            )
            try:
                retry_completion = resilient_chat_call(
                    self.client,
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                        {"role": "assistant", "content": content},
                        {"role": "user", "content": retry_prompt},
                    ],
                    temperature=0.5,
                    top_p=1,
                    max_tokens=4096,
                )
                retry_content = extract_message_text(retry_completion.choices[0].message).strip()
                retry_data = _parse_response(retry_content)
                decision = AIAgentDecision(**retry_data)
                logger.info(f"Retry decision: {decision.action_type} (confidence: {decision.confidence_score})")
            except Exception as retry_err:
                logger.warning(f"Retry failed ({retry_err}), using original low-confidence decision.")

        return decision
