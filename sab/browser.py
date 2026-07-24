import logging
import os
from typing import List, Dict
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page

logger = logging.getLogger("BrowserEngine")


class BrowserEngine:
    """Wrapper around Playwright for headless/headed browsing.
    
    Improvements over the original:
    - Session persistence: save_session() / load_session() via storage_state.
    - Multi-tab support: automatically follows new tabs opened by the page
      (OAuth popups, payment redirects) by tracking the active page.
    - Configurable locale and timezone via constructor (no hardcoded en-IN).
    """

    def __init__(
        self,
        headless: bool = True,
        locale: str = "en-US",
        timezone_id: str = "America/New_York",
    ):
        self.headless = headless
        self.locale = locale
        self.timezone_id = timezone_id
        self.playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.intercepted_requests: list = []
        # Session file path — overridable via SAB_SESSION_FILE env var
        self.session_path: str = os.environ.get("SAB_SESSION_FILE", "sab_session.json")

    def _resolve_browser_executable(self) -> str | None:
        candidates = [
            os.environ.get("SAB_BROWSER_EXECUTABLE"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        ]
        for path in candidates:
            if path and os.path.exists(path):
                return path
        return None

    # ── Session helpers ──────────────────────────────────────────────────────

    def save_session(self, path: str | None = None) -> None:
        """
        Saves cookies and localStorage to a JSON file so the next run can skip login.
        Call this after a successful authentication.
        """
        if not self.context:
            return
        target = path or self.session_path
        try:
            self.context.storage_state(path=target)
            logger.info(f"💾 Session saved to: {target}")
        except Exception as e:
            logger.warning(f"Could not save session: {e}")

    def load_session(self, path: str | None = None) -> dict | None:
        """
        Returns the storage_state dict if a saved session file exists,
        otherwise returns None (fresh session).
        """
        target = path or self.session_path
        if os.path.exists(target):
            logger.info(f"🔑 Restoring session from: {target}")
            return {"path": target}
        return None

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Initializes the Playwright browser."""
        self.playwright = sync_playwright().start()
        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        launch_kwargs = {
            "headless": self.headless,
            "args": launch_args,
        }
        executable_path = self._resolve_browser_executable()
        if executable_path:
            launch_kwargs["executable_path"] = executable_path
            logger.info(f"Using browser executable: {executable_path}")

        self.browser = self.playwright.chromium.launch(**launch_kwargs)

        # Build context kwargs — inject saved session if available
        ctx_kwargs = {
            "viewport": {"width": 1366, "height": 900},
            "locale": self.locale,
            "timezone_id": self.timezone_id,
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/135.0.0.0 Safari/537.36"
            ),
        }
        saved_session = self.load_session()
        if saved_session:
            ctx_kwargs["storage_state"] = saved_session["path"]

        self.context = self.browser.new_context(**ctx_kwargs)
        self.context.add_init_script(
            """
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
            Object.defineProperty(navigator, 'platform', { get: () => 'Win32' });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
            """
        )

        # Catch and auto-accept any JS dialogs (alerts, confirms) so Playwright doesn't hang
        self.context.on("page", self._on_new_page)

        self.page = self.context.new_page()
        self._setup_interceptors(self.page)

    def _on_new_page(self, page: Page) -> None:
        """
        Multi-tab support: when a site opens a new tab (OAuth popup, payment redirect),
        automatically switch the agent's active page to it so the next DOM scan picks
        up the new window instead of staying on the stale background tab.
        """
        logger.info(f"🗂️  New tab detected — switching active page to: {page.url or '(loading)'}")
        # Auto-accept dialogs on new pages too
        page.on("dialog", lambda d: d.accept())
        self._setup_interceptors(page)
        self.page = page

    def stop(self) -> None:
        """Closes the browser and stops Playwright."""
        if self.page:
            self.page.close()
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

    # ── Navigation ───────────────────────────────────────────────────────────

    def goto(self, url: str) -> None:
        """Navigates to the given URL and waits for basic load."""
        if not self.page:
            raise RuntimeError("Browser is not started. Call start() first.")
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
            self.wait_for_stable()
        except Exception as e:
            print(f"Warning: Navigation timeout or error: {e}")

    def wait_for_stable(self, timeout: int = 3000) -> None:
        """Waits for network idle state with a short timeout. Replaces hardcoded sleeps."""
        if not self.page:
            return
        try:
            self.page.wait_for_load_state("networkidle", timeout=timeout)
        except Exception:
            pass  # Timeout is fine — we just want a best-effort stabilisation

    def wait_for_page_ready(self, timeout: int = 5000) -> None:
        """Ensures the page is fully loaded and stable before interaction/parsing."""
        if not self.page:
            return
        try:
            self.page.wait_for_load_state("load", timeout=timeout)
            self.wait_for_stable(timeout=2000)
            self.page.wait_for_timeout(1000)
            self.page.wait_for_load_state("domcontentloaded", timeout=timeout)
        except Exception as e:
            logger.debug(f"Wait for page ready timed out or failed (non-fatal): {e}")

    # ── DOM ──────────────────────────────────────────────────────────────────

    def get_dom(self) -> str:
        """Injects unique SAB IDs into the live DOM and returns the rendered HTML."""
        if not self.context or not self.context.pages:
            raise RuntimeError("Browser context has no open pages.")

        # Prefer the most recently opened tab (multi-tab support), but if _on_new_page
        # already set self.page to a new tab, honour that.
        # Only fall back to pages[-1] if self.page is no longer in the context.
        open_pages = self.context.pages
        if self.page not in open_pages:
            self.page = open_pages[-1]

        self.wait_for_page_ready()

        js_code = '''() => {
            document.querySelectorAll("[data-sab-id]").forEach(el => el.removeAttribute("data-sab-id"));
            let counter = 0;
            function processNode(node) {
                if (!node) return;
                if (node.shadowRoot) processNode(node.shadowRoot);
                const children = node.children || [];
                for (let i = 0; i < children.length; i++) {
                    const child = children[i];
                    if (child.nodeType === 1) { // ELEMENT_NODE
                        const style = window.getComputedStyle(child);
                        const rect = child.getBoundingClientRect();
                        const isVisible = (
                            style.display !== "none" && 
                            style.visibility !== "hidden" && 
                            style.opacity !== "0" && 
                            child.offsetWidth > 0 && 
                            child.offsetHeight > 0 &&
                            rect.bottom > 0 && 
                            rect.top < window.innerHeight
                        );
                        if (isVisible) {
                            child.setAttribute("data-sab-id", "el_" + counter);
                            counter++;
                        }
                        processNode(child);
                    }
                }
            }
            processNode(document);
        }'''

        html_content = ""
        for attempt in range(3):
            try:
                self.page.evaluate(js_code)
                html_content = self.page.content()
                break
            except Exception as e:
                if "Execution context was destroyed" in str(e):
                    logger.warning(f"Execution context destroyed during get_dom, retrying... ({attempt+1}/3)")
                    self.page.wait_for_load_state("load", timeout=5000)
                    self.page.wait_for_timeout(1000)
                else:
                    logger.error(f"Failed to inject data-sab-ids: {e}")
                    raise

        return html_content

    # ── Screenshot ───────────────────────────────────────────────────────────

    def take_screenshot(self, path: str) -> bool:
        """
        Saves a full-page screenshot to *path*.
        Returns True on success, False on failure.
        """
        if not self.page:
            return False
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.page.screenshot(path=path, full_page=True)
            logger.info(f"📸 Screenshot saved: {path}")
            return True
        except Exception as e:
            logger.warning(f"Screenshot failed: {e}")
            return False

    # ── Interactions ─────────────────────────────────────────────────────────

    def click(self, selector: str) -> None:
        """Clicks an element defined by the given selector with coordinate fallback."""
        if not self.page:
            raise RuntimeError("Browser is not started. Call start() first.")

        loc = self.page.locator(selector).first
        try:
            loc.click(timeout=3000)
        except Exception as e:
            err_str = str(e).lower()
            if "intercepted" in err_str or "not visible" in err_str or "timeout" in err_str:
                logger.debug(f"Click intercepted for {selector}, falling back to coordinate click.")
                box = loc.bounding_box()
                if box:
                    x = box['x'] + box['width'] / 2
                    y = box['y'] + box['height'] / 2
                    try:
                        self.page.mouse.click(x, y)
                        return
                    except Exception:
                        pass
                try:
                    loc.dispatch_event("click")
                    return
                except Exception:
                    try:
                        loc.evaluate("(el) => el.click()")
                        return
                    except Exception:
                        raise e
            else:
                raise e

    def fill(self, selector: str, text: str) -> None:
        """Fills an input field defined by the given selector with text."""
        if not self.page:
            raise RuntimeError("Browser is not started. Call start() first.")

        loc = self.page.locator(selector).first

        # OTP (6 digits): use keyboard.type to step through multi-box inputs
        if len(text) == 6 and text.isdigit():
            loc.click(timeout=5000)
            self.page.keyboard.type(text, delay=50)
        else:
            loc.fill(text, timeout=5000)

    def press(self, key: str, selector: str = None) -> None:
        """Presses a physical keyboard key (e.g. Enter). If selector is provided, focuses it first."""
        if not self.page:
            raise RuntimeError("Browser is not started. Call start() first.")
        if selector:
            loc = self.page.locator(selector).first
            loc.press(key)
        else:
            self.page.keyboard.press(key)

    def scroll(self, direction: str) -> None:
        """Scrolls the active page up or down by one viewport height."""
        if not self.page:
            raise RuntimeError("Browser is not started. Call start() first.")
        if direction.lower() == 'up':
            self.page.evaluate('window.scrollBy({ top: -window.innerHeight, left: 0, behavior: "smooth" })')
        else:
            self.page.evaluate('window.scrollBy({ top: window.innerHeight, left: 0, behavior: "smooth" })')

    def go_back(self) -> None:
        """Navigates back to the previous page in history."""
        if not self.page:
            raise RuntimeError("Browser is not started. Call start() first.")
        try:
            self.page.go_back(wait_until="domcontentloaded", timeout=15000)
            self.wait_for_stable()
        except Exception as e:
            print(f"Warning: go_back timeout or error: {e}")

    # ── Interceptors / Cookies ───────────────────────────────────────────────

    def _setup_interceptors(self, page: Page) -> None:
        """Attaches request/response interceptors to capture background API calls."""
        def on_response(response):
            try:
                request = response.request
                if request.resource_type in ('xhr', 'fetch'):
                    body = None
                    try:
                        body = response.text()[:2000]
                    except Exception:
                        pass
                    self.intercepted_requests.append({
                        'url': request.url,
                        'method': request.method,
                        'resource_type': request.resource_type,
                        'headers': dict(request.headers),
                        'post_data': request.post_data,
                        'response_status': response.status,
                        'response_body': body,
                    })
            except Exception as e:
                logger.debug(f"Interceptor error (non-critical): {e}")

        page.on("response", on_response)

    def get_intercepted_apis(self) -> list:
        """Returns and clears the list of intercepted API requests."""
        captured = list(self.intercepted_requests)
        self.intercepted_requests.clear()
        return captured

    def get_cookies(self) -> Dict[str, str]:
        """Extracts cookies from the current browser context as a dict."""
        if not self.context:
            return {}
        cookies = self.context.cookies()
        return {c['name']: c['value'] for c in cookies}
