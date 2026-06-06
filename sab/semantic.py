from typing import List, Dict
from .models import DOMElement

class SemanticEngine:
    """Takes parsed DOM elements and structures them for AI consumption."""

    # Max characters for the semantic context sent to the LLM
    # Upgraded for modern large context window models (GPT-4 / Gemini)
    # Prevents dropping critical static text (like Product Titles or Errors) simply because a page has many links.
    MAX_CONTEXT_CHARS = 40000

    def __init__(self):
        # We only really care about passing interactable elements or elements with significant text to the LLM.
        pass

    def get_semantic_context(self, elements: List[DOMElement]) -> str:
        """
        Converts the list of parsed elements into a string that the LLM can understand.
        Prioritizes interactable elements when applying the token budget.
        """
        interactable_lines = []
        text_lines = []
        
        for el in elements:
            if el.is_interactable:
                interactable_lines.append(el.to_semantic_string())
            elif el.text_content and len(el.text_content.strip()) > 3:
                text_lines.append(el.to_semantic_string())
        
        # Build context with interactable elements first (always included)
        result_lines = list(interactable_lines)
        current_chars = sum(len(line) for line in result_lines)
        
        # Fill remaining budget with text elements
        for line in text_lines:
            if current_chars + len(line) > self.MAX_CONTEXT_CHARS:
                break
            result_lines.append(line)
            current_chars += len(line)
            
        return "\n".join(result_lines)

    def extract_element_by_id(self, elements: List[DOMElement], element_id: str) -> DOMElement | None:
        """Finds an element by our internal SAB ID."""
        for el in elements:
            if el.element_id == element_id:
                return el
        return None

    def detect_logged_in(self, elements: List[DOMElement]) -> bool:
        """
        Heuristically scans the DOM to determine if the user is in a logged-in state.
        Looks for standard authenticated-only components like 'logout', 'my account', etc.
        """
        has_login_prompt = False
        has_auth_positive = False

        for el in elements:
            if not el.text_content:
                continue
            text = el.text_content.lower()
            if any(k in text for k in ["login", "sign in", "request otp", "create account", "join now"]):
                has_login_prompt = True
            if any(k in text for k in ["logout", "sign out", "my account", "my profile", "orders", "wishlist", "dashboard", "billing", "settings"]):
                has_auth_positive = True

        # Require at least one positive authenticated marker and no explicit login prompt.
        return has_auth_positive and not has_login_prompt
