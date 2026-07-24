# planner.py
import json
import logging
from .models import TaskPlan, SubTask
from .llm import DEFAULT_MODEL, create_client, extract_message_text, resilient_chat_call

logger = logging.getLogger("TaskPlanner")


class TaskPlanner:
    """
    SAB-X Planning Engine.
    Breaks down complex, high-level user goals into structured, sequential sub-tasks.
    Uses resilient LLM calls with automatic retry on transient API errors.
    """

    def __init__(self, model: str = DEFAULT_MODEL):
        self.client = create_client()
        self.model = model

    def generate_plan(self, goal: str, starting_url: str) -> TaskPlan:
        """Prompts the LLM to generate a step-by-step execution plan."""

        system_prompt = f"""
        You are the Master Planner for SAB-X (Semantic AI Browser).
        You are planning steps for a Playwright browser agent.
        
        ### EXECUTION CONTEXT:
        Each step will be executed by an AI that can only do ONE DOM action at a time: 
        (click, type, navigate, scroll, press, wait).
        
        ### ACTIONABILITY RULE:
        A step is only valid if a human could open DevTools, look at the page, and point to the EXACT element being interacted with. 
        If a step could apply to multiple pages or elements broadly, it is too vague. Rewrite it.

        ### PLANNING GUIDELINES:
        - Break the high-level user goal into a strictly sequential list of sub-tasks.
        - Assume the browser starts at the given URL.
        - COMBINED RULE: To save steps, you CAN combine "locate, focus, and type/submit" into a single sub-task (e.g. "Type 'Pizza' into the search bar and press Enter").
        - Login must be performed at the beginning of the journey.
        - For sites with multi-stage login (e.g. Username screen, then Password screen), split it into two separate sub-tasks.
        - For OTP-based sites, prefer this flow: (1) Enter phone/email and click continue, (2) Enter user-provided OTP, (3) Verify authenticated state.
        
        Output your response as strict JSON mapping to this schema:
        {{
            "reasoning": "Explanation of the plan...",
            "sub_tasks": [
                {{"step_number": 1, "description": "Open website and wait for load"}},
                {{"step_number": 2, "description": "Type search query into the search bar and submit"}}
            ]
        }}
        """

        user_prompt = f"Goal: {goal}\nStarting URL: {starting_url}"

        try:
            response = resilient_chat_call(
                self.client,
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=1000,
                response_format={"type": "json_object"},
            )

            raw_json = extract_message_text(response.choices[0].message)
            # Clean possible markdown blocks
            if raw_json.startswith("```json"):
                raw_json = raw_json[7:-3]
            elif raw_json.startswith("```"):
                raw_json = raw_json[3:-3]

            plan_data = json.loads(raw_json)
            return TaskPlan(**plan_data)

        except Exception as e:
            logger.error(f"Failed to generate task plan: {e}")
            # Fallback: treat the whole goal as a single step.
            return TaskPlan(
                reasoning="Fallback plan generation due to API error.",
                sub_tasks=[SubTask(step_number=1, description=goal)],
            )
