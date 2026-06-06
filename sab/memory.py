import sqlite3
import logging
import os
from datetime import datetime
from typing import List, Optional
import difflib
from urllib.parse import urlparse

logger = logging.getLogger("AgentMemory")


class AgentMemory:
    """
    SAB-X Long-Term Memory Module.
    Uses SQLite to persist action trajectories across sessions, enabling the AI agent
    to recall previously successful strategies for similar goals and pages.
    """

    def __init__(self, db_path: str = "sab_memory.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Creates the memory table if it doesn't already exist."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS action_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT NOT NULL,
                    page_url_hash TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    element_selector TEXT,
                    action_value TEXT,
                    success INTEGER NOT NULL DEFAULT 0,
                    timestamp TEXT NOT NULL
                )
            ''')
            conn.execute('''
                CREATE INDEX IF NOT EXISTS idx_goal_url
                ON action_memory (goal, page_url_hash)
            ''')
            conn.commit()
        finally:
            conn.close()
        logger.info(f"Memory database initialized at: {self.db_path}")

    @staticmethod
    def _extract_domain(url: str) -> str:
        """Extracts the base domain from the URL for grouping."""
        parsed = urlparse(url)
        return parsed.netloc

    def record_action(self, goal: str, page_url: str, action_type: str,
                      element_selector: Optional[str], action_value: Optional[str],
                      success: bool) -> None:
        """Records an action result into the memory database."""
        domain = self._extract_domain(page_url)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                '''INSERT INTO action_memory
                   (goal, page_url_hash, action_type, element_selector, action_value, success, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (goal, domain, action_type, element_selector, action_value,
                 1 if success else 0, datetime.now().isoformat())
            )
            conn.commit()
            logger.debug(f"Recorded action: {action_type} on {domain} -> {'✓' if success else '✗'}")
        finally:
            conn.close()

    def recall_similar(self, goal: str, page_url: str, limit: int = 5) -> List[str]:
        """
        Recalls previously successful actions for a matching goal and page URL.
        Returns a list of human-readable hint strings for LLM injection.
        """
        domain = self._extract_domain(page_url)
        conn = sqlite3.connect(self.db_path)
        # Fetch all successful memories across any goal/url for the same domain
        try:
            cursor = conn.execute(
                '''SELECT goal, action_type, element_selector, action_value, timestamp
                   FROM action_memory
                   WHERE success = 1 AND page_url_hash LIKE ?
                   ORDER BY timestamp DESC''',
                (f"%{domain}%",)
            )
            rows = cursor.fetchall()
        finally:
            conn.close()

        if not rows:
            return []

        # Fuzzy match goals
        scored_memories = []
        for mem_goal, action_type, selector, value, ts in rows:
            similarity = difflib.SequenceMatcher(None, goal.lower(), mem_goal.lower()).ratio()
            if similarity > 0.6:  # Fuzzy threshold
                scored_memories.append((similarity, mem_goal, action_type, selector, value))

        # Sort by similarity, then take limit
        scored_memories.sort(key=lambda x: x[0], reverse=True)
        top_memories = scored_memories[:limit]

        hints = []
        for sim, mem_goal, action_type, selector, value in top_memories:
            parts = [f"Goal Match ({sim:.2f}): '{mem_goal}'", f"Action: {action_type}"]
            if selector:
                parts.append(f"Target: {selector}")
            if value:
                parts.append(f"Value: {value}")
            hints.append(" | ".join(parts))

        logger.info(f"Recalled {len(hints)} memory hints for goal on page {domain}")
        return hints

    def clear(self) -> None:
        """Clears all stored memories."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("DELETE FROM action_memory")
            conn.commit()
        finally:
            conn.close()
        logger.info("Memory cleared.")
