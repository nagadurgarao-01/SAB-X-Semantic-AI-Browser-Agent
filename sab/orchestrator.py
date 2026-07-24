# sab/orchestrator.py
import logging
import os
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv
from rich.panel import Panel
from rich.text import Text

from .ui import SABUIManager, console
from .state import SessionState
from .state_machine import ExecutionController, SystemState, TransitionContext
from .browser import BrowserEngine
from .parser import DOMParser
from .semantic import SemanticEngine
from .agent import AIAgent
from .action import ActionEngine
from .planner import TaskPlanner
from .validator import TaskValidator
from .memory import AgentMemory
from .models import ActionCommand

logger = logging.getLogger("SAB-X.Orchestrator")

class SABOrchestrator:
    """
    SAB-X Orchestrator
    Coordinates the UI, state management, browser engine, and AI agent
    to autonomously accomplish tasks on the web.
    """

    def __init__(
        self,
        headless: bool = True,
        max_steps: int = 30,
        secrets: dict = None,
        locale: str = "en-US",
        timezone_id: str = "America/New_York",
    ):
        load_dotenv()

        self.secrets = secrets or {}

        self.state = SessionState()
        self.state_machine = ExecutionController()
        self.state_machine.max_transitions = max_steps

        self.ui = SABUIManager()

        # Core components
        self.browser = BrowserEngine(headless=headless, locale=locale, timezone_id=timezone_id)
        self.parser = DOMParser()
        self.semantic = SemanticEngine()
        self.planner = TaskPlanner()
        self.validator = TaskValidator()
        self.agent = AIAgent()
        self.action_engine = ActionEngine(self.browser, secrets=self.secrets)
        self.memory = AgentMemory()

        self.executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="SAB-LLM")

    def _run_validation(self, sub_task_desc, current_url, semantic_context):
        return self.validator.validate_task(sub_task_desc, current_url, semantic_context)

    def _run_agent_decision(self, goal, plan_text, semantic_context, current_url,
                            history, memory_hints, stagnation_escape=False):
        return self.agent.decide_next_action(
            goal, plan_text, semantic_context, current_url, history,
            memory_hints=memory_hints, stagnation_escape=stagnation_escape
        )

    def _run_memory_recall(self, goal, current_url):
        return self.memory.recall_similar(goal, current_url)

    def _auto_fill_otp(self, otp: str):
        """
        Targeted OTP auto-fill to prevent LLM typing the code into search bars.
        Uses Priority: 1. Modal/Verify Container -> 2. Numeric/Tel -> 3. Broad Fallback (not search)
        """
        try:
            page = self.browser.page
            otp_input = None

            # Priority 1: input inside a modal / OTP-specific container
            modal_otp = page.locator(
                '[class*="modal"] input, [class*="otp"] input, '
                '[class*="verify"] input, [class*="auth"] input'
            ).first
            if modal_otp.count() > 0:
                otp_input = modal_otp

            # Priority 2: short numeric or tel input (search bars are rarely tel/number)
            if otp_input is None:
                numeric_input = page.locator(
                    'input[type="number"], input[type="tel"], '
                    'input[inputmode="numeric"], input[maxlength][maxlength!="100"]'
                ).first
                if numeric_input.count() > 0:
                    otp_input = numeric_input

            # Priority 3: broad fallback — exclude the search bar explicitly
            if otp_input is None:
                otp_input = page.locator(
                    'input[type="text"]:not([name="q"]):not([placeholder*="Search"]):not([placeholder*="search"]), '
                    'input:not([type])'
                ).first

            if otp_input and otp_input.count() > 0:
                otp_input.fill(otp)
                logger.info(f"🔓 OTP code filled into detected field.")

                # Click the OTP submit button instead of pressing Enter to avoid accidental search bar submission.
                submit_btn = page.locator(
                    'button:has-text("Verify"), button:has-text("Submit"), '
                    'button:has-text("Confirm"), button:has-text("Login"), button[type="submit"]'
                ).first
                if submit_btn.count() > 0:
                    submit_btn.click()
                else:
                    page.keyboard.press("Enter")

                self.browser.wait_for_page_ready()
            else:
                logger.warning("⚠️ No valid OTP input field found for auto-fill.")
        except Exception as e:
            logger.warning(f"Could not auto-fill OTP ({e}).")

    def is_auth_required(self, goal: str, url: str) -> bool:
        """Determines if a task requires authentication based on goal and URL markers."""
        goal_l = goal.lower()
        url_l = url.lower()
        
        # Explicit login requests
        auth_keywords = ["login", "sign in", "authenticate", "account", "profile", "orders", "checkout"]
        if any(k in goal_l for k in auth_keywords):
            return True
            
        # Auth-only URL patterns
        if any(k in url_l for k in ["login", "account", "settings", "checkout", "auth"]):
            return True
            
        # Food delivery logic (e.g. Swiggy)
        if any(k in url_l for k in ["swiggy.com", "zomato.com"]):
            # Guest search is okay, but most goals involve adding to bag/checkout
            return any(k in goal_l for k in ["cart", "bag", "checkout", "order", "login", "sign in", "add to", "buy"])
            
        return False

    def run(self, goal: str, start_url: str = "about:blank") -> bool:
        self.ui.print_startup_panel(goal, start_url)
        login_submit_attempts = 0
        max_login_submit_attempts = 6
        self.action_engine.browser = self.browser

        if not os.environ.get("LLM_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            logger.warning("[bold orange3]⚠️ API KEYS NOT FOUND[/bold orange3] — LLM calls will fail.")

        self.browser.start()

        try:
            self.state_machine.set_state(SystemState.PLANNING, "Startup begun")
            with self.ui.status("[bold green]Constructing Execution Strategy..."):
                task_plan = self.planner.generate_plan(goal, start_url)

            self.ui.print_execution_plan(task_plan)
            current_subtask_idx = 0

            if start_url != "about:blank":
                logger.info(f"🚀 Initializing -> [bold underline blue]{start_url}[/bold underline blue]")
                self.browser.goto(start_url)
                self.browser.wait_for_page_ready()

            self.state_machine.set_state(SystemState.INITIALIZING, "Starting main execution loop")

            # Track whether auth is required — computed once per loop so it is
            # never stale across iteration boundaries.
            auth_required = self.is_auth_required(goal, start_url)

            while self.state_machine.current_state not in [SystemState.COMPLETED, SystemState.FAILED]:
                step_start = perf_counter()
                self.ui.print_step_header(self.state_machine._transition_count, self.state_machine.max_transitions)

                # 1. Fetch & Parse DOM
                with self.ui.status("[bold cyan]Scanning Environment..."):
                    html = self.browser.get_dom()
                    elements = self.parser.parse(html)
                    semantic_context = self.semantic.get_semantic_context(elements)

                current_url = self.browser.page.url
                logger.info(f"📍 Location: [italic blue]{current_url}[/italic blue]")
                logger.info(f"📦 Elements: [bold]{len(elements)}[/bold] found")

                # Recover from accidental blank-page navigation to keep the run alive.
                if current_url == "about:blank" and start_url != "about:blank":
                    logger.warning("⚠️ Recovered from about:blank by returning to start URL.")
                    self.browser.goto(start_url)
                    self.browser.wait_for_page_ready()
                    continue

                if "login" not in current_url.lower():
                    login_submit_attempts = 0

                # 2. State Context Evaluation (Implicit Transitions)
                # Recompute auth_required every iteration against the CURRENT url so it
                # is never stale when used later in the same loop body.
                auth_required = self.is_auth_required(goal, current_url)

                active_task_desc = ""
                if current_subtask_idx < len(task_plan.sub_tasks):
                    active_task_desc = task_plan.sub_tasks[current_subtask_idx].description

                    # Do not advance to non-login tasks until authentication is complete.
                    if auth_required and not self.state.login_completed:
                        active_lower = active_task_desc.lower()
                        login_like = any(k in active_lower for k in ["login", "sign in", "authenticate", "otp", "verification"])
                        if active_task_desc and not login_like:
                            logger.info("🔐 Holding execution on authentication until login is complete.")
                            active_task_desc = "Complete OTP login and verify authenticated session"
                    elif not auth_required and not self.state.login_completed:
                        logger.debug("✅ No authentication required — proceeding normally")
                        
                    # 2b. Location Check: Some sites (like Swiggy) block content until location is set.
                    # Heuristic: Find elements asking for location or delivery address.
                    if any(marker in semantic_context.lower() for marker in ["set location", "delivery address", "enter location"]):
                        if "location" not in active_task_desc.lower() and "address" not in active_task_desc.lower():
                            logger.info("📍 [bold yellow]Location setting required[/bold yellow] — adjusting active task.")
                            active_task_desc = "Initialize by entering delivery location/address"
                
                self.state.update_login_status(current_url, elements, self.semantic, active_task_desc)

                if self.state.consecutive_glitches >= 3:
                    logger.error("🛑 [bold red]CRITICAL SITE GLITCH / BOT BLOCK[/bold red]: Site is unusable or blocking automation. Terminating to avoid stagnation.")
                    return False

                # Stronger logged-in marker from semantic context.
                context_lower = semantic_context.lower()
                if ("logout" in context_lower or "my account" in context_lower) and not self.state.login_completed:
                    self.state.login_completed = True
                    self.state.record_action("SYSTEM STATE: USER IS LOGGED IN. DO NOT LOGIN AGAIN.")
                    logger.info("🔓 [bold green]Strong login marker detected[/bold green] — locking authenticated state.")
                    # Persist session so next run can skip OTP login
                    self.browser.save_session()
                
                is_stagnant = self.state.check_stagnation(current_url, semantic_context)
                is_otp_pending = False
                
                if self.state.should_check_otp():
                    if self.state.check_for_otp_prompt(current_url, semantic_context):
                        is_otp_pending = True
                    elif self.state.otp_requested_pending and "login" in current_url.lower():
                        # OTP may be out-of-band and not always visible in DOM; prompt user after Request OTP.
                        is_otp_pending = True

                ctx = TransitionContext(current_url, elements, semantic_context, self.state.history)
                self.state_machine.evaluate_transitions(ctx, self.state.login_completed, is_stagnant, is_otp_pending)

                # 3. Handle specific states
                if self.state_machine.current_state == SystemState.OTP_WAITING:
                    otp_result = self.secrets.get("otp")
                    if otp_result:
                        logger.info("🔐 Using OTP provided via configuration.")
                    else:
                        otp_result = self.ui.prompt_for_otp()
                    if otp_result:
                        # --- FIX 2: Targeted OTP auto-fill ---
                        self._auto_fill_otp(otp_result)
                        
                        self.state.record_action(f"SYSTEM_ALERT: User provided OTP code '{otp_result}' and it was auto-filled by the orchestrator.")
                        self.state.last_otp_time = perf_counter()
                        self.state.clear_otp_requested()
                        self.state_machine.set_state(SystemState.AUTHENTICATING, "OTP auto-filled by system")

                elif self.state_machine.current_state == SystemState.FAILED:
                    logger.warning("❗ " + "State Machine FAILED.")
                    return False
                    
                # 4. Action Delegation via Agent
                else:
                    if current_subtask_idx < len(task_plan.sub_tasks):
                        plan_text = f"ACTIVE SUB-TASK: {task_plan.sub_tasks[current_subtask_idx].description}"
                    else:
                        plan_text = "ALL SUB-TASKS COMPLETED. Emit finish action."

                    memory_hints = self._run_memory_recall(goal, current_url)

                    if self.state_machine.current_state == SystemState.STAGNANT:
                        logger.warning(f"🔄 STAGNATION DETECTED on {current_url[:60]}... — delegating escape to LLM")

                        # Screenshot fallback on near-empty / blocked pages
                        if len(elements) <= 10 and len(self.state.history) < 2:
                            import os as _os
                            from datetime import datetime as _dt
                            shot_dir = "screenshots"
                            shot_path = _os.path.join(
                                shot_dir,
                                f"stagnation_{_dt.now().strftime('%Y%m%d_%H%M%S')}.png"
                            )
                            _os.makedirs(shot_dir, exist_ok=True)
                            self.browser.take_screenshot(shot_path)
                            logger.error(
                                f"🛑 Stagnation on near-empty page — site may be blocking automation. "
                                f"Screenshot saved to [bold]{shot_path}[/bold]. Halting."
                            )
                            return False

                        decision = self._run_agent_decision(
                            goal, plan_text, semantic_context, current_url,
                            list(self.state.history), memory_hints,
                            stagnation_escape=True
                        )
                    else:
                        with self.ui.status("[bold magenta]⚡ Agent Thinking (Parallel Orchestration)..."):
                            # Skip login validation logic if already logged in
                            if self.state.login_completed and current_subtask_idx < len(task_plan.sub_tasks):
                                if any(hw in active_task_desc.lower() for hw in ["login", "sign in", "authenticate", "log in"]):
                                    logger.info("🛑 [bold yellow]Skipping login validation — already logged in[/bold yellow]")
                                    current_subtask_idx += 1
                                    if current_subtask_idx < len(task_plan.sub_tasks):
                                        plan_text = f"ACTIVE SUB-TASK: {task_plan.sub_tasks[current_subtask_idx].description}"
                                    else:
                                        plan_text = "ALL SUB-TASKS COMPLETED. Emit finish action."

                            # Validator check
                            should_validate = (
                                self.state_machine._transition_count == 1
                                or self.state_machine._transition_count % 3 == 0
                                or (self.state.history and self.state.history[-1].startswith(('navigate', 'go_back', 'click')))
                            )

                            if current_subtask_idx < len(task_plan.sub_tasks) and should_validate:
                                validation = self._run_validation(
                                    task_plan.sub_tasks[current_subtask_idx].description, 
                                    current_url, semantic_context
                                )
                                if validation.is_completed:
                                    logger.info(f"✅ [bold green]SUB-TASK VERIFIED:[/bold green] {validation.reasoning}")
                                    current_subtask_idx += 1
                                    # Update plan context for the agent
                                    if current_subtask_idx < len(task_plan.sub_tasks):
                                        plan_text = f"ACTIVE SUB-TASK: {task_plan.sub_tasks[current_subtask_idx].description}"
                                    else:
                                        plan_text = "ALL SUB-TASKS COMPLETED. Emit finish action."
                                else:
                                    logger.info(f"⏳ [italic yellow]Task Pending:[/italic yellow] {validation.reasoning}")

                            decision = self._run_agent_decision(
                                goal, plan_text, semantic_context, current_url, 
                                list(self.state.history), memory_hints, False
                            )

                    # Safety boundary for premature finish across all execution paths.
                    if decision.action_type == 'finish' and current_subtask_idx < len(task_plan.sub_tasks):
                        remaining = len(task_plan.sub_tasks) - current_subtask_idx
                        logger.warning(
                            f"🚫 Agent emitted 'finish' but [bold]{remaining}[/bold] sub-task(s) "
                            f"still remain — overriding to wait."
                        )
                        decision.action_type = "wait"
                        decision.action_value = ""

                    # Do not trust 'finish' when the page is still unreadable or no interaction succeeded.
                    if decision.action_type == 'finish' and ((len(elements) == 0 and not self.state.login_completed) or not self.state.history):
                        logger.warning("🚫 Agent emitted 'finish' on an unreadable page — overriding to wait.")
                        decision.action_type = "wait"
                        decision.action_value = ""

                    # 5. Display Agent Strategy
                    target_str = f" [Target: {decision.element_id}]" if decision.element_id else ""
                    console.print(Panel(
                        Text.assemble(
                            ("💡 Thinking: ", "bold yellow"), (f"{decision.reasoning}\n", "dim italic"),
                            ("👉 Action:   ", "bold green"), (f"{decision.action_type}", "bold white underline"),
                            (" | ", "white"), (f"{decision.action_value or ''}", "white"), (target_str, "cyan"),
                            (" (Confidence: ", "dim"), (f"{decision.confidence_score}", "dim"), (")", "dim")
                        ),
                        border_style="magenta",
                        title="Agent Strategy"
                    ))

                    # Resolve target element before any decision guards.
                    target_el = None
                    if decision.element_id:
                        target_el = self.semantic.extract_element_by_id(elements, decision.element_id)

                    # Block re-login attempts once session is authenticated.
                    decision_reason_lower = (decision.reasoning or "").lower()
                    decision_value_lower = (decision.action_value or "").lower()
                    
                    # Fix 3: Force override - prevent login actions if auth is NOT required
                    if not auth_required and not self.state.login_completed:
                        login_related = any(k in decision_reason_lower for k in ["login", "sign in", "authenticate", "otp"])
                        if login_related:
                            logger.info("🚫 Blocking unwanted login attempt on non-authenticated task.")
                            decision.action_type = "wait" # Redirect to wait instead
                            
                    if self.state.login_completed and decision.action_type in {"click", "type", "press", "navigate"} and ("login" in decision_reason_lower or "otp" in decision_reason_lower):
                        logger.warning("🚫 Blocking re-login attempt after authenticated state.")
                        continue
                    if self.state.login_completed and decision.action_type == "navigate" and "login" in decision_value_lower:
                        logger.warning("🚫 Blocking navigation to login page after authenticated state.")
                        continue

                    # Guard against repeated login submit attempts before authentication succeeds.
                    if not self.state.login_completed and "login" in current_url.lower() and decision.action_type == "click":
                        submit_like = False
                        if target_el and target_el.text_content:
                            click_text = target_el.text_content.lower()
                            submit_like = any(k in click_text for k in ["request otp", "login", "continue", "verify", "submit", "next", "sign in", "log in", "authenticate"])

                        if submit_like:
                            login_submit_attempts += 1
                            if login_submit_attempts > max_login_submit_attempts:
                                logger.warning("🚫 Repeated login submit attempts without progress. Stopping run.")
                                self.state.record_action("SYSTEM ERROR: Login submit loop detected. Manual intervention required.")
                                self.state_machine.set_state(SystemState.FAILED, "Repeated login submit loop")
                                return False

                    # Remap non-interactable click target to a viable interactable candidate.
                    if decision.action_type == "click" and (not target_el or not target_el.is_interactable):
                        desired_text = (target_el.text_content.lower().strip() if target_el and target_el.text_content else "")
                        candidates = []

                        if "add to cart" in desired_text:
                            candidates = [
                                el for el in elements
                                if el.is_interactable and el.text_content and "add to cart" in el.text_content.lower()
                            ]
                        elif desired_text:
                            candidates = [
                                el for el in elements
                                if el.is_interactable and el.text_content and desired_text in el.text_content.lower()
                            ]

                        if candidates:
                            target_el = candidates[0]
                            decision.element_id = target_el.element_id
                            logger.info("🛠️ Re-targeted click to interactable element: %s", target_el.element_id)

                    # 6. Execute Action via Typed Command

                    # Build the action command constraint type
                    cmd = ActionCommand(
                        action_type=decision.action_type,
                        action_value=decision.action_value or "",
                        element_id=decision.element_id or ""
                    )

                    result = self.action_engine.execute_action(cmd, target_el)

                    # 7. Record History & Memory
                    action_desc = f"{decision.action_type} {decision.action_value or ''} (Target: {decision.element_id}) -> {result}"
                    self.state.record_action(action_desc)

                    success = "ERROR" not in result

                    if not success:
                        self.state.record_action("SYSTEM ERROR: Previous action FAILED. Do NOT assume success.")
                        logger.warning("⚠️ Action failed: %s", result)

                        if decision.action_type == "click":
                            logger.warning("🔁 Retrying with scroll before click")
                            retry_cmd = ActionCommand(action_type="scroll", action_value="down", element_id="")
                            self.action_engine.execute_action(retry_cmd, None)
                            continue

                    # Verify cart updates after successful Add to Cart clicks.
                    if decision.action_type == "click" and success:
                        clicked_text = (target_el.text_content.lower() if target_el and target_el.text_content else "")
                        if "request otp" in clicked_text and "login" in current_url.lower():
                            self.state.mark_otp_requested()
                            self.state.record_action("SYSTEM STATE: OTP REQUESTED. Awaiting user OTP input.")
                        if "add to cart" in clicked_text:
                            try:
                                post_html = self.browser.get_dom()
                                post_elements = self.parser.parse(post_html)
                                post_semantic = self.semantic.get_semantic_context(post_elements).lower()
                                if any(marker in post_semantic for marker in ["go to cart", "item added", "added to cart"]):
                                    self.state.record_action("SYSTEM: Item added to cart confirmed")
                                else:
                                    self.state.record_action("SYSTEM ERROR: Cart not updated")
                            except Exception as cart_err:
                                logger.warning("Cart verification failed: %s", cart_err)

                    self.executor.submit(
                        self.memory.record_action, goal, current_url,
                        decision.action_type, decision.element_id,
                        decision.action_value, success
                    )

                    if decision.action_type == 'finish':
                        self.state_machine.set_state(SystemState.COMPLETED, "Finish action emitted by agent")
                        self.ui.print_finish_panel(decision.action_value)
                        return True

                step_elapsed = perf_counter() - step_start
                logger.info(f"⏱️ Cycle finished in [bold]{step_elapsed:.2f}s[/bold]\n")

            return self.state_machine.current_state == SystemState.COMPLETED

        except Exception as e:
            logger.exception(f"💥 Fatal System Error: {e}")
            return False
        finally:
            self.browser.stop()
            self.executor.shutdown(wait=False)
            self.memory.close()  # Close the persistent SQLite connection cleanly
            logger.info("👋 Systems offline.")
