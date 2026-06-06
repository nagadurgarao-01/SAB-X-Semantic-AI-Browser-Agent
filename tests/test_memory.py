import os
import sqlite3
import pytest
from sab.memory import AgentMemory

TEST_DB = "test_sab_memory.db"


@pytest.fixture(autouse=True)
def cleanup_db():
    """Ensures a fresh test database for every test."""
    yield
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)


def test_record_and_recall():
    """Records an action and verifies it can be recalled."""
    mem = AgentMemory(db_path=TEST_DB)
    mem.record_action(
        goal="Search for Python",
        page_url="https://www.google.com/search",
        action_type="type",
        element_selector="el_5",
        action_value="Python",
        success=True,
    )
    hints = mem.recall_similar("Search for Python", "https://www.google.com/search")
    assert len(hints) == 1
    assert "type" in hints[0]
    assert "el_5" in hints[0]


def test_recall_empty():
    """Recalling with no matching records returns an empty list."""
    mem = AgentMemory(db_path=TEST_DB)
    hints = mem.recall_similar("Buy a laptop", "https://amazon.com")
    assert hints == []


def test_recall_only_successful():
    """Recalls should only return successful actions."""
    mem = AgentMemory(db_path=TEST_DB)
    mem.record_action("Login", "https://example.com/login", "click", "el_1", "", success=False)
    mem.record_action("Login", "https://example.com/login", "type", "el_2", "admin", success=True)

    hints = mem.recall_similar("Login", "https://example.com/login")
    assert len(hints) == 1
    assert "type" in hints[0]
    assert "admin" in hints[0]


def test_clear():
    """Clearing memory should remove all records."""
    mem = AgentMemory(db_path=TEST_DB)
    mem.record_action("Go", "https://example.com", "click", "el_0", "", success=True)
    mem.clear()
    hints = mem.recall_similar("Go", "https://example.com")
    assert hints == []


def test_url_hash_ignores_query_params():
    """Same URL path with different query params should match."""
    mem = AgentMemory(db_path=TEST_DB)
    mem.record_action("Search", "https://site.com/api?q=hello", "click", "el_3", "", success=True)
    hints = mem.recall_similar("Search", "https://site.com/api?q=world")
    assert len(hints) == 1
