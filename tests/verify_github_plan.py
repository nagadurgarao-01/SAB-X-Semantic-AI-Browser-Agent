# tests/verify_github_plan.py
import os
import sys
import json
from dotenv import load_dotenv

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from sab.planner import TaskPlanner

def test_github_plan():
    load_dotenv()
    planner = TaskPlanner()
    goal = "login to github, go to my repositories page, and read out the name of every repository visible on the page"
    url = "https://github.com/login"
    
    print(f"Generating plan for goal: {goal}")
    plan = planner.generate_plan(goal, url)
    
    print("\n--- Plan Reasoning ---")
    print(plan.reasoning)
    
    print("\n--- Sub-Tasks ---")
    for st in plan.sub_tasks:
        print(f"[{st.step_number}] {st.description}")

    # Check if login is split into multiple steps if it's GitHub
    descriptions = [st.description.lower() for st in plan.sub_tasks]
    has_username_step = any("username" in d or "email" in d for d in descriptions)
    has_password_step = any("password" in d for d in descriptions)
    
    # In a multi-stage login, these might be separate steps or combined but the prompt now allows splitting.
    # We want to see if the LLM followed the "split into two separate sub-tasks" instruction if needed.
    
if __name__ == "__main__":
    if not os.environ.get("NVIDIA_API_KEY"):
        print("Error: NVIDIA_API_KEY not found in .env")
        sys.exit(1)
    test_github_plan()
