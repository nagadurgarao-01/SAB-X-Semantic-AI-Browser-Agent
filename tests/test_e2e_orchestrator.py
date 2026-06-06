# tests/test_e2e_orchestrator.py
import pytest
from unittest.mock import MagicMock, patch

from sab.orchestrator import SABOrchestrator
from sab.state_machine import SystemState
from sab.models import AIAgentDecision, TaskPlan, SubTask, ValidationResult

class MockBrowser:
    def __init__(self, headless=True):
        self.page = MagicMock()
        self.page.url = "https://mock-shop.com/login"
    
    def start(self): pass
    def stop(self): pass
    def goto(self, url): self.page.url = url
    def wait_for_page_ready(self): pass
    def get_dom(self): return "<html><body><button id='login'>Login</button></body></html>"
    def get_intercepted_apis(self): return []
    def click(self, selector): pass
    def fill(self, selector, value): pass

@pytest.fixture
def orchestrator():
    opt = SABOrchestrator(headless=True)
    opt.browser = MockBrowser()
    
    # Mock Planner
    opt.planner.generate_plan = MagicMock(return_value=TaskPlan(
        reasoning="Test Plan",
        sub_tasks=[
            SubTask(step_number=1, description="Login to site"),
            SubTask(step_number=2, description="Add item to cart")
        ]
    ))
    
    # Mock Parser & Semantic
    opt.parser.parse = MagicMock(return_value=[])
    opt.semantic.get_semantic_context = MagicMock(return_value="[mock context]")
    opt.semantic.extract_element_by_id = MagicMock(return_value=None)
    
    return opt

def test_initial_state_and_auth_transition(orchestrator):
    """
    Test that the orchestrator starts, transitions to authenticating,
    and handles the loop securely without infinite looping.
    """
    
    # We will simulate the agent's decisions for 3 steps
    decisions = [
        # Step 1: Agent tries to login
        AIAgentDecision(action_type="type", action_value="{{SAB_USERNAME}}", element_id="el_1", confidence_score=0.9, reasoning="Log in"),
        # Step 2: Agent confirms successful login, clicks an item
        AIAgentDecision(action_type="click", action_value="", element_id="el_2", confidence_score=0.9, reasoning="Click item"),
        # Step 3: Agent finishes 
        AIAgentDecision(action_type="finish", action_value="Item added", element_id="", confidence_score=0.9, reasoning="Done")
    ]
    orchestrator.agent.decide_next_action = MagicMock(side_effect=decisions)
    
    # Mock the validator verifying tasks 
    orchestrator.validator.validate_task = MagicMock(side_effect=[
        ValidationResult(is_completed=True, reasoning="Login verified"),
        ValidationResult(is_completed=True, reasoning="Item added verified"),
    ])

    orchestrator.max_steps = 3 
    
    # Pretend it logged in successfully after step 1
    original_update_login = orchestrator.state.update_login_status
    def mock_update_login(*args, **kwargs):
        if len(orchestrator.state.history) > 0:
            orchestrator.state.login_completed = True
    orchestrator.state.update_login_status = mock_update_login

    # Run the loop
    success = orchestrator.run("Login and add to cart", "https://mock-shop.com")

    assert orchestrator.state_machine.current_state == SystemState.COMPLETED
    assert success is True
    assert len(orchestrator.state.history) == 3
    assert "type {{SAB_USERNAME}}" in orchestrator.state.history[0]
