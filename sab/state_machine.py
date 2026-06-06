# sab/state_machine.py
from enum import Enum, auto
import logging

logger = logging.getLogger("SAB-X.StateMachine")

class SystemState(Enum):
    INITIALIZING = auto()
    PLANNING = auto()
    AUTHENTICATING = auto()
    AUTHENTICATED_IDLE = auto()
    EXECUTING_TASK = auto()
    OTP_WAITING = auto()
    STAGNANT = auto()
    COMPLETED = auto()
    FAILED = auto()

class TransitionContext:
    def __init__(self, current_url: str, elements: list, semantic_context: str, history: list):
        self.current_url = current_url
        self.elements = elements
        self.semantic_context = semantic_context
        self.history = history

class ExecutionController:
    """Manages the explicit state machine transitions for the SAB-X control loop."""

    def __init__(self):
        self.current_state = SystemState.INITIALIZING
        self.max_transitions = 50
        self._transition_count = 0

    def set_state(self, new_state: SystemState, reason: str = ""):
        """Transitions the system to a new state explicitly."""
        msg = f"Transition: {self.current_state.name} -> {new_state.name}"
        if reason:
            msg += f" ({reason})"
        logger.info(msg)
        self.current_state = new_state
        self._transition_count += 1

    def evaluate_transitions(self, ctx: TransitionContext, is_login_completed: bool, is_stagnant: bool, is_otp_pending: bool):
        """Calculates transitions implicitly based on events that happen during a cycle."""
        if self._transition_count > self.max_transitions:
            self.set_state(SystemState.FAILED, "Max transitions exceeded")
            return

        if self.current_state == SystemState.COMPLETED or self.current_state == SystemState.FAILED:
            return

        if is_stagnant and self.current_state != SystemState.STAGNANT:
            self.set_state(SystemState.STAGNANT, "Stagnant loop detected by StateTracker")
            return

        if is_otp_pending and self.current_state != SystemState.OTP_WAITING:
            self.set_state(SystemState.OTP_WAITING, "OTP Prompt detected on screen")
            return

        if is_login_completed:
            if self.current_state in [SystemState.AUTHENTICATING, SystemState.INITIALIZING, SystemState.OTP_WAITING]:
                self.set_state(SystemState.AUTHENTICATED_IDLE, "Login procedure confirmed completed")
            elif self.current_state == SystemState.AUTHENTICATED_IDLE:
                self.set_state(SystemState.EXECUTING_TASK, "Moving out of idle into task execution")

        # Recovery from stagnation
        if self.current_state == SystemState.STAGNANT and not is_stagnant:
           self.set_state(SystemState.EXECUTING_TASK, "Recovered from stagnation")
