# sab/state.py
import hashlib
import logging
from urllib.parse import urlparse
from time import perf_counter
from .semantic import SemanticEngine

logger = logging.getLogger("SAB-X.State")

class SessionState:
    """Tracks browser state, action history, stagnation, and authentication status."""

    def __init__(self):
        self.history = []
        self.state_history = []
        self.login_completed = False
        self.last_scanned_url = None
        self.last_otp_time = None
        self.otp_requested_pending = False
        self.is_glitched = False
        self.consecutive_glitches = 0

    def record_action(self, action_desc: str):
        self.history.append(action_desc)

    def check_stagnation(self, current_url: str, semantic_context: str) -> bool:
        """Determines if the agent is stuck in a loop."""
        state_hash = hashlib.md5((current_url + semantic_context).encode()).hexdigest()
        self.state_history.append(state_hash)
        
        # 3 identical page states within the last 6 steps
        is_stagnant = self.state_history[-6:].count(state_hash) >= 3
        
        # Check for repeated same action
        if len(self.history) >= 2 and self.history[-1] == self.history[-2]:
            if not self.history[-1].startswith("Waited"):
                is_stagnant = True
                logger.warning("🔄 Repeated action detected. Forcing stagnation escape protocol.")

        return is_stagnant

    def update_login_status(self, current_url: str, elements: list, semantic_engine: SemanticEngine, active_task_desc: str):
        """Checks for login completion via DOM or redirects."""
        if not self.last_scanned_url:
            self.last_scanned_url = current_url
            return

        # 0. Check for Service Glitch / Bot Detection
        glitch_keywords = [
            "back shortly", "back soon", "something went wrong", "technical glitch", 
            "maintenance", "try again later", "robot", "human verification", "captcha",
            "unusual traffic", "access denied", "403 forbidden", "enable javascript",
            "please wait while we verify", "checking your browser", "ddos protection",
            "ray id", "cf-wrapper", "temporarily unavailable", "service unavailable"
        ]
        found_glitch = False
        for el in elements:
            if el.text_content and any(k in el.text_content.lower() for k in glitch_keywords):
                found_glitch = True
                break
        
        if found_glitch:
            self.is_glitched = True
            self.consecutive_glitches += 1
            logger.warning(f"⚠️ [bold red]Service glitch or bot detection detected[/bold red] (Count: {self.consecutive_glitches})")
        else:
            self.is_glitched = False
            self.consecutive_glitches = 0

        # 1. Semantic DOM detection
        if not self.login_completed and semantic_engine.detect_logged_in(elements):
            self.login_completed = True
            logger.info("🔓 [bold green]Logged-in state detected via semantic DOM[/bold green] — session is active.")
            self.history.append("SYSTEM STATE: USER IS LOGGED IN. DO NOT LOGIN AGAIN.")
            
        # 1b. Presence of 'Sign In' or 'Login' button is a strong NOT-logged-in signal to prevent false positives
        has_login_prompt = any(k in el.text_content.lower() for k in ["sign in", "request otp", "create account"] for el in elements if el.text_content)
        if has_login_prompt and self.login_completed:
            self.login_completed = False
            logger.warning("🔐 Found login prompt — session might have expired. Re-triggering auth gate.")

        # 2. Redirect detection
        is_login_task = any(hw in active_task_desc.lower() for hw in ["login", "sign in", "authenticate", "log in"])
        if is_login_task and self.last_scanned_url != current_url:
            try:
                last_parsed = urlparse(self.last_scanned_url)
                curr_parsed = urlparse(current_url)
                auth_keywords = ["login", "signin", "auth", "session", "account", "identity", "oauth"]
                
                # If we moved from an auth path to a non-auth path on the same domain
                # or to a generic 'dashboard/home' path
                dashboard_keywords = ["dashboard", "home", "index", "account/home", "my-account"]
                is_last_auth = any(k in last_parsed.path.lower() for k in auth_keywords)
                is_curr_auth = any(k in curr_parsed.path.lower() for k in auth_keywords)
                is_curr_dashboard = any(k in curr_parsed.path.lower() for k in dashboard_keywords)

                if is_last_auth and (not is_curr_auth or is_curr_dashboard) and last_parsed.netloc == curr_parsed.netloc:
                    logger.info("🔓 [bold green]Dynamic login redirect detected[/bold green] — session is active.")
                    self.login_completed = True
                    self.history.append("SYSTEM STATE: USER IS LOGGED IN. DO NOT LOGIN AGAIN.")
            except Exception:
                pass
                
        self.last_scanned_url = current_url

    def should_check_otp(self) -> bool:
        """Controls the rate limiting and logical gating of OTP checks."""
        if self.login_completed:
            return False
        if self.otp_requested_pending:
            return True
        if not self.last_otp_time or perf_counter() - self.last_otp_time > 60:
            return True
        return False

    def mark_otp_requested(self):
        self.otp_requested_pending = True

    def clear_otp_requested(self):
        self.otp_requested_pending = False

    def check_for_otp_prompt(self, current_url: str, semantic_context: str) -> bool:
        """Determines if the DOM or URL implies an OTP prompt."""
        url_l = current_url.lower()
        dom_l = semantic_context.lower()

        auth_url_markers = [
            "account/login", "login", "signin", "sign-in", "auth", "verify", "otp", "2fa", "mfa", 
            "identity", "authenticate", "authorize", "passcode", "challenge", "repositories", "repository",
            "checkout", "cart", "basket", "track-order"
        ]
        otp_url_markers = [
            "verified-device", "sessions/otp", "auth/otp", "two-factor", "one-time", "challenge",
            "mfa-verify", "code-verification", "sms-auth", "two_factor_authentication", "verify-phone"
        ]
        otp_dom_markers = [
            "enter otp", "enter the otp", "verification code",
            "one time password", "verify it's you", "enter login code",
            "otp sent", "otp code", "security code", "passcode", "digit code", "two-factor",
            "mobile number", "phone number"
        ]
        otp_field_markers = [
            "name='otp'", "placeholder='otp", "aria-label='otp", "name='verification", 
            "placeholder='verification", "name='code'", "id='code'", "type='tel'"
        ]

        is_auth_url = any(marker in url_l for marker in auth_url_markers)
        is_otp_url = any(marker in url_l for marker in otp_url_markers)
        has_otp_dom = any(marker in dom_l for marker in otp_dom_markers)
        has_otp_field = any(marker in dom_l for marker in otp_field_markers)

        # --- FIX 1: Exclude search result pages ---
        # Large retailers often show a login modal on search pages. Triggering 
        # OTP-fill here causes navigation to search?q=<otp-code>.
        is_search_page = "/search" in url_l or "search?" in url_l
        if is_search_page:
            return False

        # Require auth/login context for generic OTP text to avoid false positives on product pages.
        if is_otp_url:
            return True
        if is_auth_url and (has_otp_dom or has_otp_field):
            return True
        return False
