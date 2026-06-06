# sab/models.py
from pydantic import BaseModel, Field
from typing import Optional, Dict, List

class DOMElement(BaseModel):
    """Represents a structured element extracted from the DOM."""
    element_id: str  # A unique ID for us to reference this element when asking the AI
    tag_name: str
    text_content: str
    attributes: Dict[str, str]
    is_interactable: bool
    xpath: Optional[str] = None
    
    def to_semantic_string(self) -> str:
        """Returns a concise string representation for the LLM prompt."""
        if "buy" in self.text_content.lower() and "cart" not in self.text_content.lower():
            return ""  # Hide 'Buy Now' buttons from LLM to prevent accidental checkout triggers

        attrs = [f"{k}='{v}'" for k, v in self.attributes.items() if k in ('name', 'type', 'placeholder', 'value', 'href', 'aria-label', 'role')]
        attrs_str = " ".join(attrs)
        interact_marker = "[INTERACTABLE]" if self.is_interactable else ""
        text = self.text_content[:100] + "..." if len(self.text_content) > 100 else self.text_content
        return f"<{self.tag_name} id='{self.element_id}' {attrs_str}>{text}</{self.tag_name}> {interact_marker}".strip()

# ─── Execution Contracts ───────────────────────────────────────────────────────

class SubTask(BaseModel):
    step_number: int
    description: str

class TaskPlan(BaseModel):
    reasoning: str = Field(description="Why this plan makes sense.")
    sub_tasks: List[SubTask] = Field(description="The sequential list of sub-tasks required to achieve the goal.")

class ValidationResult(BaseModel):
    is_completed: bool = Field(description="Whether the target sub-task has been completed based on the current state.")
    reasoning: str = Field(description="Explanation based strictly on whether the elements/URL prove success.")
    
class ActionCommand(BaseModel):
    """Strictly typed command from the Agent to the ActionEngine."""
    action_type: str = Field(description="The type of action: navigate, click, type, press, scroll, go_back, wait, extract, finish")
    action_value: Optional[str] = Field(default="", description="The value for the action (URL, text to type, key to press, etc.)")
    element_id: Optional[str] = Field(default="", description="The ID of the target element, if applicable")

class AIAgentDecision(ActionCommand):
    """The full decision output from the AI Agent."""
    confidence_score: float = Field(description="Agent's confidence in this action (0.0 to 1.0)")
    reasoning: str = Field(description="Step-by-step reasoning for choosing this action")
