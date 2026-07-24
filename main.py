# main.py
import argparse
import logging
import logging.handlers
import os
import getpass
from dotenv import load_dotenv

from rich.logging import RichHandler

from sab.orchestrator import SABOrchestrator
from sab.ui import console

# ─── Logging Setup ────────────────────────────────────────────────────────────

# Suppress verbose third-party loggers
for _noisy in ("openai", "httpx", "httpcore", "playwright", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

# Rich handler — pretty console output
_rich_handler = RichHandler(rich_tracebacks=True, show_path=False, console=console)
_rich_handler.setLevel(logging.INFO)

# Rotating file handler — max 5 MB, keep 3 backups
_file_handler = logging.handlers.RotatingFileHandler(
    "sab_run.log",
    maxBytes=5 * 1024 * 1024,  # 5 MB
    backupCount=3,
    encoding="utf-8",
)
_file_handler.setLevel(logging.DEBUG)
_file_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(name)s] %(levelname)s — %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
)

logging.basicConfig(
    level=logging.DEBUG,
    format="%(message)s",
    datefmt="[%X]",
    handlers=[_rich_handler, _file_handler],
)

logger = logging.getLogger("SAB-X")


# ─── Credential Resolver ─────────────────────────────────────────────────────

def resolve_credentials(args) -> dict:
    """
    Resolves credentials from CMD args → .env file → interactive prompt.
    Priority: CMD args > .env file > prompt user
    Returns a dict with 'username', 'password', 'phoneNumber', 'otp'.
    """
    creds = {"username": None, "password": None, "phoneNumber": None, "otp": None}

    # --- PHONE NUMBER ---
    if getattr(args, "phoneNumber", None):
        creds["phoneNumber"] = args.phoneNumber
        console.print("[dim]🔑 Phone number loaded from command line[/dim]")
    elif os.environ.get("SAB_PHONENUMBER"):
        creds["phoneNumber"] = os.environ.get("SAB_PHONENUMBER")
        console.print("[dim]🔑 Phone number loaded from .env[/dim]")

    # --- OTP ---
    if getattr(args, "otp", None):
        creds["otp"] = args.otp
        console.print("[dim]🔑 OTP loaded from command line[/dim]")
    elif os.environ.get("SAB_OTP"):
        creds["otp"] = os.environ.get("SAB_OTP")
        console.print("[dim]🔑 OTP loaded from .env[/dim]")

    # --- USERNAME ---
    if args.username:
        creds["username"] = args.username
        console.print("[dim]🔑 Username loaded from command line[/dim]")
    elif os.environ.get("SAB_USERNAME"):
        creds["username"] = os.environ.get("SAB_USERNAME")
        console.print("[dim]🔑 Username loaded from .env[/dim]")

    # --- PASSWORD ---
    if args.password:
        creds["password"] = args.password
        console.print("[dim]🔑 Password loaded from command line[/dim]")
    elif os.environ.get("SAB_PASSWORD"):
        creds["password"] = os.environ.get("SAB_PASSWORD")
        console.print("[dim]🔑 Password loaded from .env[/dim]")
    elif creds["username"] and args.prompt_password:
        creds["password"] = getpass.getpass("🔐 Enter password (hidden): ")
        console.print("[dim]🔑 Password entered via secure prompt[/dim]")

    return creds


# ─── Entry Point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="SAB-X — Semantic AI Browser Agent",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    # ── Core ──────────────────────────────────────────────────────────────────
    parser.add_argument(
        "goal",
        type=str,
        help='The objective for the browser to accomplish\nExample: "login and show my repositories"',
    )
    parser.add_argument(
        "--url",
        type=str,
        default="about:blank",
        help="The starting URL (default: about:blank)",
    )

    # ── Credential args ───────────────────────────────────────────────────────
    parser.add_argument(
        "--username",
        type=str,
        default=None,
        help="Login username (overrides .env SAB_USERNAME)",
    )
    parser.add_argument(
        "--password",
        type=str,
        default=None,
        help="Login password (overrides .env SAB_PASSWORD)",
    )
    parser.add_argument(
        "--phoneNumber", "-p",
        type=str,
        default=None,
        help="Mobile number for OTP-based sites (overrides .env SAB_PHONENUMBER)",
    )
    parser.add_argument(
        "--prompt-password",
        action="store_true",
        help="Securely prompt for password if not provided via --password or .env",
    )
    parser.add_argument(
        "--otp",
        type=str,
        default=None,
        help="One-time password / verification code if already available",
    )

    # ── Browser control ───────────────────────────────────────────────────────
    parser.add_argument(
        "--show-browser",
        action="store_true",
        help="Run in visible (non-headless) mode — useful for debugging",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=30,
        metavar="N",
        help="Maximum number of agent steps before giving up (default: 30)",
    )

    # ── Browser fingerprint ───────────────────────────────────────────────────
    parser.add_argument(
        "--locale",
        type=str,
        default=os.environ.get("SAB_LOCALE", "en-US"),
        help="Browser locale (default: en-US, or SAB_LOCALE env var)",
    )
    parser.add_argument(
        "--timezone",
        type=str,
        default=os.environ.get("SAB_TIMEZONE", "America/New_York"),
        help="Browser timezone (default: America/New_York, or SAB_TIMEZONE env var)",
    )

    args = parser.parse_args()

    # Load .env so resolve_credentials can pick up SAB_USERNAME / SAB_PASSWORD
    load_dotenv()

    # Resolve credentials: CMD > .env > prompt
    creds = resolve_credentials(args)

    # Launch Orchestrator
    orchestrator = SABOrchestrator(
        secrets=creds,
        headless=not args.show_browser,
        max_steps=args.max_steps,
        locale=args.locale,
        timezone_id=args.timezone,
    )
    orchestrator.run(args.goal, args.url)
