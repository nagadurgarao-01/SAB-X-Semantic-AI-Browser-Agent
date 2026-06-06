# action.py
import logging
from .browser import BrowserEngine
from .models import DOMElement, ActionCommand
from typing import List

logger = logging.getLogger("SAB-X.Action")

class ActionEngine:
    """Executes actions decided by the AI against the BrowserEngine."""

    def __init__(self, browser_engine: BrowserEngine, secrets: dict = None):
        self.browser = browser_engine
        self.secrets = secrets or {}

    @staticmethod
    def _looks_like_phone_value(value: str) -> bool:
        digits = "".join(ch for ch in value if ch.isdigit())
        return len(digits) >= 6

    @staticmethod
    def _is_phone_like_element(element: DOMElement | None) -> bool:
        if not element:
            return False
        attrs = {k.lower(): str(v).lower() for k, v in (element.attributes or {}).items()}
        return (
            attrs.get("type") in {"tel", "number"}
            or "mobile" in attrs.get("name", "")
            or "phone" in attrs.get("name", "")
            or "mobile" in attrs.get("placeholder", "")
            or "phone" in attrs.get("placeholder", "")
        )

    def _fill_phone_input(self, active_val: str) -> str | None:
        if not self.browser.page:
            return None
        loc = self.browser.page.locator(
            "input[type='tel'], input[name*='mobile' i], input[name*='phone' i], input[inputmode='numeric']"
        ).first
        if loc.count() == 0:
            return None
        loc.fill(active_val, timeout=5000)
        self.browser.wait_for_page_ready()
        return "Typed phone number into detected mobile field"

    def _click_auth_submit(self, action_hint: str) -> str | None:
        if not self.browser.page:
            return None
        hint = (action_hint or "").lower()
        if not any(token in hint for token in ["login", "sign in", "continue", "verify", "otp"]):
            return None

        submit_candidates = [
            "form input[type='submit']",
            "form button[type='submit']",
            "form button",
            "form a",
        ]
        for selector in submit_candidates:
            loc = self.browser.page.locator(selector).first
            if loc.count() == 0:
                continue
            try:
                loc.click(timeout=2000, force=True)
            except Exception:
                try:
                    loc.dispatch_event("click")
                except Exception:
                    continue
            self.browser.wait_for_page_ready()
            return f"Clicked auth submit via {selector}"
        return None

    def execute_action(self, command: ActionCommand, element: DOMElement = None) -> str:
        """
        Executes a browser action based on a strongly typed command.
        Returns a string representing the result or description.
        """
        logger.debug(f"[ACTION] type='{command.action_type}', value='{command.action_value}', element='{element.element_id if element else 'None'}'")
        try:
            if command.action_type == 'navigate':
                if not command.action_value.startswith(('http://', 'https://')):
                    return "ERROR: Invalid URL scheme. Navigation aborted."
                self.browser.goto(command.action_value)
                self.browser.wait_for_page_ready()
                return f"Navigated to {command.action_value}"
                
            elif command.action_type == 'click':
                auth_click = self._click_auth_submit(
                    f"{command.action_value} {element.text_content if element else ''}"
                )
                if auth_click:
                    return auth_click
                if not element:
                    if not command.element_id:
                        return "ERROR: Cannot click, no valid context element provided."
                    self.browser.click(f"[data-sab-id='{command.element_id}']")
                    self.browser.wait_for_page_ready()
                    return f"Clicked element {command.element_id} via selector fallback"
                if not element.is_interactable:
                    logger.warning("Attempting to click a non-interactable element.")
                    # Best-effort fallback: click by visible text when the chosen node is a wrapper/span.
                    if self.browser.page and element.text_content:
                        try:
                            self.browser.page.get_by_text(element.text_content, exact=False).first.click(timeout=4000)
                            self.browser.wait_for_page_ready()
                            return f"Clicked by text fallback '{element.text_content[:40]}'"
                        except Exception:
                            pass
                    return f"ERROR: Target element {element.element_id} is non-interactable."
                if element and "buy" in element.text_content.lower() and "cart" not in element.text_content.lower():
                    return "Blocked: Attempted to click Buy Now instead of Add to Cart"
                    
                self.browser.click(f"[data-sab-id='{element.element_id}']")
                self.browser.wait_for_page_ready()
                return f"Clicked element {element.element_id}"
                
            elif command.action_type == 'type':
                if not element:
                    if not command.element_id:
                        return "ERROR: Cannot type, no element provided."
                
                # Secure credential injection
                display_val = command.action_value
                active_val = command.action_value
                if active_val == '{{SAB_USERNAME}}':
                    active_val = self.secrets.get('username', '')
                    display_val = '{{SAB_USERNAME}}'
                elif active_val == '{{SAB_PHONENUMBER}}':
                    active_val = self.secrets.get('phoneNumber', '')
                    display_val = '{{SAB_PHONENUMBER}}'
                elif active_val == '{{SAB_PASSWORD}}':
                    field_type = (element.attributes.get('type', '') if element.attributes else '').lower()
                    field_name = (element.attributes.get('name', '') if element.attributes else '').lower()
                    field_placeholder = (element.attributes.get('placeholder', '') if element.attributes else '').lower()
                    password_like = (
                        field_type == 'password'
                        or 'password' in field_name
                        or 'password' in field_placeholder
                        or 'passcode' in field_name
                        or 'passcode' in field_placeholder
                        or 'one-time' in field_placeholder
                    )
                    
                    if not password_like:
                        logger.warning(f"Field {element.element_id} does not look like a password input, but LLM requested password injection. Proceeding with caution.")
                        
                    active_val = self.secrets.get('password', '')
                    display_val = '********'

                if self._looks_like_phone_value(active_val) and not self._is_phone_like_element(element):
                    phone_fill_result = self._fill_phone_input(active_val)
                    if phone_fill_result:
                        return phone_fill_result

                selector = f"[data-sab-id='{element.element_id if element else command.element_id}']"
                self.browser.fill(selector, active_val)
                self.browser.wait_for_page_ready()
                target_id = element.element_id if element else command.element_id
                return f"Typed '{display_val}' into element {target_id}"
                
            elif command.action_type == 'press':
                target_selector = f"[data-sab-id='{element.element_id}']" if element else None
                self.browser.press(command.action_value, selector=target_selector)
                self.browser.wait_for_page_ready()
                if element:
                    return f"Pressed key '{command.action_value}' on element {element.element_id}"
                return f"Pressed key '{command.action_value}' globally"
                
            elif command.action_type == 'scroll':
                self.browser.scroll(command.action_value)
                if self.browser.page:
                    self.browser.page.wait_for_timeout(300)
                return f"Scrolled {command.action_value}"
                
            elif command.action_type == 'go_back':
                self.browser.go_back()
                self.browser.wait_for_page_ready()
                return "Navigated backward in browser history"
                
            elif command.action_type == 'wait':
                self.browser.wait_for_page_ready()
                return "Waited for page to stabilize"
                
            elif command.action_type == 'extract':
                if element:
                    return f"EXTRACTED DATA: {element.text_content}"
                return "EXTRACTED DATA: (Current page context captured)"
                
            elif command.action_type == 'finish':
                return "Goal Achieved. " + command.action_value
                
            else:
                return f"Unknown action type: {command.action_type}"
                
        except Exception as e:
            return f"ERROR: {str(e)}"
