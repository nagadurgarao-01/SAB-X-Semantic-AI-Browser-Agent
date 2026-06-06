# main.py
import argparse
import os
import getpass
import logging
from dotenv import load_dotenv

from rich.logging import RichHandler

from sab.orchestrator import SABOrchestrator
from sab.ui import console

# ─── Console & Logging Setup ────────────────────────────────────────────────
logging.getLogger("openai").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("playwright").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="[%X]",
    handlers=[RichHandler(rich_tracebacks=True, show_path=False, console=console)]
)
logger = logging.getLogger("SAB-X")


# ─── Credential Resolver ─────────────────────────────────────────────────────

def resolve_credentials(args) -> dict:
    """
    Resolves credentials from CMD args → .env file → interactive prompt.
    Priority: CMD args > .env file > prompt user
    Returns a dict with 'username' and 'password' (or None if not provided).
    """
    creds = {"username": None, "password": None, "phoneNumber": None, "otp": None}
    
    # --- PHONE NUMBER ---
    if getattr(args, 'phoneNumber', None):
        creds["phoneNumber"] = args.phoneNumber
        console.print(f"[dim]🔑 Phone number loaded from command line[/dim]")
    elif os.environ.get("SAB_PHONENUMBER"):
        creds["phoneNumber"] = os.environ.get("SAB_PHONENUMBER")
        console.print(f"[dim]🔑 Phone number loaded from .env[/dim]")

    # --- OTP ---
    if getattr(args, 'otp', None):
        creds["otp"] = args.otp
        console.print(f"[dim]🔑 OTP loaded from command line[/dim]")
    elif os.environ.get("SAB_OTP"):
        creds["otp"] = os.environ.get("SAB_OTP")
        console.print(f"[dim]🔑 OTP loaded from .env[/dim]")

    # --- USERNAME ---
    if args.username:
        creds["username"] = args.username
        console.print(f"[dim]🔑 Username loaded from command line[/dim]")
    elif os.environ.get("SAB_USERNAME"):
        creds["username"] = os.environ.get("SAB_USERNAME")
        console.print(f"[dim]🔑 Username loaded from .env[/dim]")

    # --- PASSWORD ---
    if args.password:
        creds["password"] = args.password
        console.print(f"[dim]🔑 Password loaded from command line[/dim]")
    elif os.environ.get("SAB_PASSWORD"):
        creds["password"] = os.environ.get("SAB_PASSWORD")
        console.print(f"[dim]🔑 Password loaded from .env[/dim]")
    elif creds["username"] and args.prompt_password:
        # Secure hidden prompt — password not visible on screen
        creds["password"] = getpass.getpass("🔐 Enter password (hidden): ")
        console.print(f"[dim]🔑 Password entered via secure prompt[/dim]")

    return creds


# ─── Entry Point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="SAB-X — Semantic AI Browser Agent",
        formatter_class=argparse.RawTextHelpFormatter
    )

    parser.add_argument(
        "goal",
        type=str,
        help="The objective for the browser to accomplish\nExample: \"login and show my repositories\""
    )
    parser.add_argument(
        "--url",
        type=str,
        default="about:blank",
        help="The starting URL (default: about:blank)"
    )
    parser.add_argument(
        "--username",
        type=str,
        default=None,
        help="Login username (overrides .env SAB_USERNAME)"
    )
    parser.add_argument(
        "--password",
        type=str,
        default=None,
        help="Login password (overrides .env SAB_PASSWORD)"
    )
    parser.add_argument(
        "--phoneNumber", "-p",
        type=str,
        default=None,
        help="Mobile number for OTP-based sites (overrides .env SAB_PHONENUMBER)"
    )
    parser.add_argument(
        "--prompt-password",
        action="store_true",
        help="Securely prompt for password if not provided via --password or .env"
    )
    parser.add_argument(
        "--otp",
        type=str,
        default=None,
        help="One-time password / verification code if already available"
    )

    args = parser.parse_args()

    # Load .env so resolve_credentials can check SAB_USERNAME / SAB_PASSWORD
    load_dotenv()

    # Resolve credentials: CMD > .env > prompt
    creds = resolve_credentials(args)

    # Launch Orchestrator
    orchestrator = SABOrchestrator(secrets=creds)
    orchestrator.run(args.goal, args.url)
