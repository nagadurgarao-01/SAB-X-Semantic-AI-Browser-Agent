# SAB-X — Semantic AI Browser Agent

SAB-X is a Semantic AI Browser Agent built with Python, Playwright, and OpenAI/LLMs. It orchestrates complex web interactions and goals (e.g., logging in, navigating, performing tasks) semantically using automated browsing, intelligent UI parsing, and validation.

---

## Features

- **Semantic AI Orchestration**: Solves high-level objectives (e.g., "search Wikipedia for Python") dynamically.
- **Playwright Browser Automation**: Under-the-hood browser control for secure and fast interactions.
- **Credential Resolver**: Securely handles logins via command-line arguments, `.env` file configurations, or interactive prompt fallbacks.
- **Robust Memory and State Management**: Persistent WAL-mode SQLite database (`sab_memory.db`) with thread-safe writes retains action trajectories across sessions.
- **Session Persistence**: Saves and restores browser cookies/localStorage (`sab_session.json`) so subsequent runs skip OTP login automatically.
- **Multi-Tab Support**: Automatically follows OAuth popups and payment-redirect tabs without losing the active session.
- **Resilient LLM Calls**: All API calls are wrapped with exponential-backoff retry (2 s / 4 s / 8 s) to survive rate limits and transient errors.
- **Rich Action History**: The agent retains the last 12 steps of context (up from 5) to handle multi-stage flows correctly.
- **Screenshot Fallback**: When stagnation is detected on a near-empty page, a timestamped screenshot is saved to `screenshots/` for inspection.
- **Configurable Browser Fingerprint**: Locale and timezone are fully configurable — no hardcoded regional defaults.
- **Rotating Logs**: All runs are logged to `sab_run.log` with automatic rotation (5 MB max, 3 backups).
- **Clean Terminal UI**: Leverages `rich` for formatting, logs, and interactive progress updates.

---

## Directory Structure

```text
Browser/
├── sab/                    # Core application source code
│   ├── action.py           # Actions execution engine (clicks, inputs, page navigation)
│   ├── agent.py            # AI Agent decision-making loop (12-step history)
│   ├── api_layer.py        # Communication layer with APIs
│   ├── browser.py          # Playwright browser setup, session persistence, multi-tab support
│   ├── llm.py              # LLM client + resilient_chat_call() with retry
│   ├── memory.py           # Thread-safe persistent SQLite memory (WAL mode)
│   ├── models.py           # Data models (Pydantic schema definitions)
│   ├── orchestrator.py     # Main workflow manager coordinating parser, planner, and agent
│   ├── parser.py           # Parses HTML/DOM to structural, clean formats for the LLM
│   ├── planner.py          # Generates tactical plans to achieve user goals
│   ├── semantic.py         # Semantic mapping and text extraction utilities
│   ├── state.py            # Browser states, current page state representation
│   ├── state_machine.py    # Transition rules and verification statuses
│   ├── ui.py               # Rich UI elements and terminal console logs
│   └── validator.py        # Validates page/action correctness
├── tests/                  # Test suite
├── screenshots/            # Stagnation debug screenshots (auto-created)
├── .env                    # Environment variables (API keys and credentials)
├── main.py                 # Main entrypoint script
├── requirements.txt        # Pinned Python dependencies
└── pytest.ini              # Testing configurations
```

---

## Setup and Installation

1. **Clone & Navigate to Project**:
   ```bash
   git clone https://github.com/nagadurgarao-01/SAB-X-Semantic-AI-Browser-Agent.git
   cd SAB-X-Semantic-AI-Browser-Agent
   ```

2. **Create and Activate Virtual Environment**:
   ```bash
   python -m venv venv
   # On Windows:
   .\venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Install Playwright Browsers**:
   ```bash
   playwright install
   ```

5. **Configure Environment Variables**:
   Create a `.env` file in the root folder with the following contents:
   ```env
   OPENAI_API_KEY=your_openai_api_key_here
   LLM_API_KEY=your_llm_api_key_here
   LLM_BASE_URL=https://integrate.api.nvidia.com/v1

   SAB_USERNAME=your_username
   SAB_PASSWORD=your_password
   SAB_PHONENUMBER=your_phone_number
   SAB_OTP=your_otp

   # Optional — override browser fingerprint via env instead of CLI
   SAB_LOCALE=en-US
   SAB_TIMEZONE=America/New_York
   SAB_SESSION_FILE=sab_session.json
   ```

---

## Usage

```bash
python main.py "your goal description" --url "starting_url"
```

### Examples

- **Search Wikipedia**:
  ```bash
  python main.py "Search for Python programming language and print the summary" --url "https://en.wikipedia.org"
  ```

- **Watch the browser work live** (non-headless):
  ```bash
  python main.py "Search for Python programming language" --url "https://en.wikipedia.org" --show-browser
  ```

- **Login with secure prompt**:
  ```bash
  python main.py "Login and check my dashboard" --url "https://example.com/login" --username "my_user" --prompt-password
  ```

- **Give a complex task more steps**:
  ```bash
  python main.py "Login, search for pizza, add to cart, and checkout" --url "https://swiggy.com" --max-steps 60
  ```

- **Override browser region**:
  ```bash
  python main.py "Search for local news" --url "https://bbc.com" --locale en-GB --timezone Europe/London
  ```

### Arguments

| Argument | Shortcut | Description |
| :--- | :--- | :--- |
| `goal` | | **Required**. Objective for the browser agent to accomplish. |
| `--url` | | The starting URL (default: `about:blank`). |
| `--username` | | Login username (overrides `.env` `SAB_USERNAME`). |
| `--password` | | Login password (overrides `.env` `SAB_PASSWORD`). |
| `--prompt-password` | | Securely prompts for password in terminal if not provided elsewhere. |
| `--phoneNumber` | `-p` | Mobile number for OTP-based sites. |
| `--otp` | | OTP / verification code if already known. |
| `--show-browser` | | Run in visible (non-headless) mode — useful for debugging. |
| `--max-steps` | | Maximum agent steps before giving up (default: `30`). |
| `--locale` | | Browser locale string (default: `en-US`). |
| `--timezone` | | Browser timezone (default: `America/New_York`). |

---

## Session Persistence

After a successful login, SAB-X automatically saves the browser session (cookies + localStorage) to `sab_session.json`. On the next run against the same site, the session is restored — skipping OTP and login entirely.

To reset the session manually:
```bash
del sab_session.json
```

---

## Debug Screenshots

When the agent detects stagnation on a near-empty page (e.g., a bot-block or CAPTCHA), it saves a timestamped screenshot before halting:

```
screenshots/stagnation_20260724_215600.png
```

---

## Running Tests

```bash
pytest
```

All 18 tests pass with 0 errors.

---

## Changelog

### v2.0 — Latest
- **Fixed**: Stale `auth_required` variable causing incorrect auth gates after all sub-tasks complete.
- **Fixed**: SQLite `database is locked` crashes from concurrent memory writes.
- **New**: `resilient_chat_call()` — all LLM calls now retry with exponential backoff.
- **New**: Session persistence (`sab_session.json`) — skip OTP on re-runs.
- **New**: Multi-tab / OAuth popup support.
- **New**: Screenshot saved to `screenshots/` on stagnation wall.
- **New**: `--show-browser`, `--max-steps`, `--locale`, `--timezone` CLI flags.
- **New**: Rotating log file (`sab_run.log`, 5 MB, 3 backups).
- **Improved**: Agent action history extended from 5 → 12 steps.
- **Improved**: Configurable browser locale & timezone (no hardcoded `en-IN`).
- **Chore**: All `requirements.txt` dependencies pinned to stable versions.
