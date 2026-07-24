import sqlite3
import logging
import threading
import os
from datetime import datetime
from typing import List, Optional
import difflib
from urllib.parse import urlparse

logger = logging.getLogger("AgentMemory")


class AgentMemory:
    """
    SAB-X Long-Term Memory Module.

    Uses SQLite (WAL mode, persistent connection, thread-safe) to persist action
    trajectories across sessions, enabling the AI agent to recall previously
    successful strategies for similar goals and pages.
    """

    def __init__(self, db_path: str = "sab_memory.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    # ── Connection management ────────────────────────────────────────────────

    def _get_conn(self) -> sqlite3.Connection:
        """Returns the persistent connection, creating it if needed."""
        if self._conn is None:
            self._conn = sqlite3.connect(
                self.db_path,
                check_same_thread=False,  # guarded by self._lock
                timeout=10,
            )
            # WAL mode allows concurrent readers without blocking the writer.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        return self._conn

    def close(self) -> None:
        """Explicitly close the connection (call on shutdown)."""
        with self._lock:
            if self._conn:
                self._conn.close()
                self._conn = None

    # ── Initialisation ───────────────────────────────────────────────────────

    def _init_db(self):
        """Creates the memory table and indexes if they don't already exist."""
        with self._lock:
            conn = self._get_conn()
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
            conn.execute('''
                CREATE INDEX IF NOT EXISTS idx_success_url
                ON action_memory (success, page_url_hash)
            ''')
            conn.commit()
        logger.info(f"Memory database initialized at: {self.db_path}")

    # ── Helpers ──────────────────────────────────────────────────────────────

    @staticmethod
    def _extract_domain(url: str) -> str:
        """Extracts the base domain from the URL for grouping."""
        parsed = urlparse(url)
        return parsed.netloc

    # ── Write ────────────────────────────────────────────────────────────────

    def record_action(self, goal: str, page_url: str, action_type: str,
                      element_selector: Optional[str], action_value: Optional[str],
                      success: bool) -> None:
        """Records an action result into the memory database."""
        domain = self._extract_domain(page_url)
        with self._lock:
            conn = self._get_conn()
            conn.execute(
                '''INSERT INTO action_memory
                   (goal, page_url_hash, action_type, element_selector, action_value, success, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (goal, domain, action_type, element_selector, action_value,
                 1 if success else 0, datetime.now().isoformat())
            )
            conn.commit()
        logger.debug(f"Recorded action: {action_type} on {domain} -> {'✓' if success else '✗'}")

    # ── Read ─────────────────────────────────────────────────────────────────

    def recall_similar(self, goal: str, page_url: str, limit: int = 5) -> List[str]:
        """
        Recalls previously successful actions for a matching goal and page URL.
        Filtering happens at the SQL level to avoid full table scans.
        Returns a list of human-readable hint strings for LLM injection.
        """
        domain = self._extract_domain(page_url)

        # Push domain + success filtering into SQL — only load relevant rows.
        with self._lock:
            conn = self._get_conn()
            cursor = conn.execute(
                '''SELECT goal, action_type, element_selector, action_value, timestamp
                   FROM action_memory
                   WHERE success = 1 AND page_url_hash = ?
                   ORDER BY timestamp DESC
                   LIMIT 200''',          # hard cap to prevent massive in-memory sets
                (domain,)
            )
            rows = cursor.fetchall()

        if not rows:
            return []

        # Fuzzy-match goals in Python (only against the pre-filtered domain rows).
        scored_memories = []
        for mem_goal, action_type, selector, value, ts in rows:
            similarity = difflib.SequenceMatcher(None, goal.lower(), mem_goal.lower()).ratio()
            if similarity > 0.6:
                scored_memories.append((similarity, mem_goal, action_type, selector, value))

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

    # ── Maintenance ──────────────────────────────────────────────────────────

    def clear(self) -> None:
        """Clears all stored memories."""
        with self._lock:
            conn = self._get_conn()
            conn.execute("DELETE FROM action_memory")
            conn.commit()
        logger.info("Memory cleared.")
