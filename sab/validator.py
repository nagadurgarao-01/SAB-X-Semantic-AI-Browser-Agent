import json
import logging
from .models import ValidationResult
from .llm import DEFAULT_MODEL, create_client, extract_message_text, resilient_chat_call

logger = logging.getLogger("TaskValidator")


class TaskValidator:
    """
    SAB-X Sub-Task Validator.
    Independently verifies if the active sub-task has been completed based on the
    current parsed DOM state. Uses resilient LLM calls with automatic retry.
    """

    def __init__(self, model: str = DEFAULT_MODEL):
        self.client = create_client()
        self.model = model

    def validate_task(self, sub_task: str, current_url: str, semantic_context: str) -> ValidationResult:
        """Determines if the sub_task is conceptually satisfied by the current screen."""

        system_prompt = f"""
        You are the SAB-X Validation Node.
        Your job is to strictly determine if the target SUB-TASK has been completed based on the Current URL and the visible DOM elements.
        
        Target SUB-TASK: {sub_task}
        Current URL: {current_url}
        
        Answer with strict JSON mapping to this schema:
        {{
            "is_completed": true | false,
            "reasoning": "Explanation based strictly on whether the elements/URL prove success..."
        }}
        """

        user_prompt = f"Current Semantic DOM:\n{semantic_context}"

        try:
            response = resilient_chat_call(
                self.client,
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.0,  # Highly deterministic
                max_tokens=600,
                response_format={"type": "json_object"},
            )

            raw_json = extract_message_text(response.choices[0].message)
            if raw_json.startswith("```json"):
                raw_json = raw_json[7:-3]
            elif raw_json.startswith("```"):
                raw_json = raw_json[3:-3]

            data = json.loads(raw_json.strip())
            return ValidationResult(**data)

        except Exception as e:
            logger.error(f"Validator failed to parse: {e}")
            return ValidationResult(is_completed=False, reasoning="Validation engine error.")
