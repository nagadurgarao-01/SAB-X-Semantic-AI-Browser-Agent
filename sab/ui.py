# sab/ui.py
import logging
import sys
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console(legacy_windows=False, force_terminal=bool(getattr(sys.stdout, "isatty", lambda: False)()))
logger = logging.getLogger("SAB-X.UI")

class SABUIManager:
    """Handles terminal UI rendering for the SAB-X Orchestrator."""

    @staticmethod
    def print_startup_panel(goal: str, start_url: str):
        # Mask password if it was passed literally (fallback)
        display_goal = goal
        if "Login password:" in goal:
            display_goal = goal.split("| Login password:")[0].strip() + " | Login password: ••••••••"

        console.print(Panel(
            Text.assemble(
                ("🎯 Goal:   ", "bold blue"), (f"{display_goal}\n", "italic white"),
                ("🌐 Origin: ", "bold blue"), (f"{start_url}", "white")
            ),
            title="[bold white]🤖 SAB-X Autonomous Browser[/bold white]",
            border_style="blue",
            expand=False
        ))

    @staticmethod
    def print_execution_plan(task_plan):
        plan_table = Table(title="SAB-X Execution Plan", border_style="green", show_header=True)
        plan_table.add_column("Step", style="bold cyan")
        plan_table.add_column("Objective", style="italic")
        for t in task_plan.sub_tasks:
            plan_table.add_row(str(t.step_number), t.description)
        console.print(plan_table)
        console.print(f"[dim grey]Plan Reasoning: {task_plan.reasoning}[/dim grey]\n")

    @staticmethod
    def print_step_header(step: int, max_steps: int):
        console.rule(f"[bold white]Step {step}/{max_steps}[/bold white]")

    @staticmethod
    def print_finish_panel(message: str):
        console.print(Panel(
            f"[bold green]🎉 {message}[/bold green]",
            subtitle="GOAL ACHIEVED",
            border_style="bright_green"
        ))

    @staticmethod
    def prompt_for_otp() -> str | None:
        console.print(Panel(
            Text.assemble(
                ("🔐 OTP / 2FA REQUIRED\n\n", "bold red"),
                ("The site is asking for a verification code.\n", "yellow"),
                ("Please check your email, authenticator app, or SMS\n", "yellow"),
                ("and enter the code below.\n\n", "yellow"),
                ("Press ", "white"), ("Enter", "bold cyan"), (" after typing the code.", "white")
            ),
            title="[bold red]⚠️  Action Required — Enter OTP[/bold red]",
            border_style="red",
            expand=False
        ))
        
        otp = input("\n   🔑 Enter OTP code: ").strip()
        if otp:
            console.print(f"[bold green]✅ OTP received: {'•' * len(otp)}[/bold green]\n")
            logger.info("🔓 OTP captured — delegating input to AI Agent.")
            return otp
        return None

    @staticmethod
    def status(message: str):
        return console.status(message)
