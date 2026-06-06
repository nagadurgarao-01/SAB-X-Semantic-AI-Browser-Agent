# SAB-X — Semantic AI Browser Agent

SAB-X is a Semantic AI Browser Agent built with Python, Playwright, and OpenAI/LLMs. It orchestrates complex web interactions and goals (e.g., logging in, navigating, performing tasks) semantically using automated browsing, intelligent UI parsing, and validation.

---

## Features

- **Semantic AI Orchestration**: Solves high-level objectives (e.g., "search Wikipedia for Python") dynamically.
- **Playwright Browser Automation**: Under-the-hood browser control for secure and fast interactions.
- **Credential Resolver**: Securely handles logins via command-line arguments, `.env` file configurations, or interactive prompt fallbacks.
- **Robust Memory and State Management**: Employs SQLite databases (`sab_memory.db`) to retain agent state, runs log tracking (`sab_run_log.txt`), and context.
- **Clean Terminal UI**: Leverages `rich` for formatting, logs, and interactive progress updates.

---

## Directory Structure

```text
Browser/
├── sab/                    # Core application source code
│   ├── action.py           # Actions execution engine (clicks, inputs, page navigation)
│   ├── agent.py            # AI Agent decision-making loop
│   ├── api_layer.py        # Communication layer with APIs
│   ├── browser.py          # Playwright browser setup and operations
│   ├── llm.py              # LLM client setup and interactions
│   ├── memory.py           # SQLite or local database memory tracking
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
├── .env                    # Environment variables (API keys and credentials)
├── main.py                 # Main entrypoint script
├── requirements.txt        # Python dependencies
└── pytest.ini              # Testing configurations
```

---

## Setup and Installation

1. **Clone & Navigate to Project**:
   ```bash
   cd Browser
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
   SAB_USERNAME=your_username
   SAB_PASSWORD=your_password
   SAB_PHONENUMBER=your_phone_number
   SAB_OTP=your_otp
   ```

---

## Usage

You can run the browser agent by invoking `main.py` along with a goal.

```bash
python main.py "your goal description" --url "starting_url"
```

### Examples

- **Search Wikipedia**:
  ```bash
  python main.py "Search for Python programming language and print the summary" --url "https://en.wikipedia.org"
  ```

- **Logging in with secure prompt**:
  ```bash
  python main.py "Login and check my dashboard" --url "https://example.com/login" --username "my_user" --prompt-password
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

---

## Running Tests

Run tests using `pytest`:

```bash
pytest
```
