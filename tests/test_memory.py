import os
import pytest
from sab.memory import AgentMemory

TEST_DB = "test_sab_memory.db"


@pytest.fixture(autouse=True)
def memory_instance():
    """
    Provides a fresh AgentMemory for every test and explicitly closes
    the persistent connection before the teardown tries to delete the file.
    This is required because AgentMemory now keeps a persistent SQLite
    connection open (WAL mode) — calling close() releases the file lock
    so Windows can delete it cleanly.
    """
    mem = AgentMemory(db_path=TEST_DB)
    yield mem
    mem.close()  # release the file lock before os.remove
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    # Also remove WAL / SHM sidecar files that SQLite creates in WAL mode
    for ext in ("-wal", "-shm"):
        sidecar = TEST_DB + ext
        if os.path.exists(sidecar):
            os.remove(sidecar)


def test_record_and_recall(memory_instance):
    """Records an action and verifies it can be recalled."""
    mem = memory_instance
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


def test_recall_empty(memory_instance):
    """Recalling with no matching records returns an empty list."""
    hints = memory_instance.recall_similar("Buy a laptop", "https://amazon.com")
    assert hints == []


def test_recall_only_successful(memory_instance):
    """Recalls should only return successful actions."""
    mem = memory_instance
    mem.record_action("Login", "https://example.com/login", "click", "el_1", "", success=False)
    mem.record_action("Login", "https://example.com/login", "type", "el_2", "admin", success=True)

    hints = mem.recall_similar("Login", "https://example.com/login")
    assert len(hints) == 1
    assert "type" in hints[0]
    assert "admin" in hints[0]


def test_clear(memory_instance):
    """Clearing memory should remove all records."""
    mem = memory_instance
    mem.record_action("Go", "https://example.com", "click", "el_0", "", success=True)
    mem.clear()
    hints = mem.recall_similar("Go", "https://example.com")
    assert hints == []


def test_url_hash_ignores_query_params(memory_instance):
    """Same domain with different query params should still match (domain-level grouping)."""
    mem = memory_instance
    mem.record_action("Search", "https://site.com/api?q=hello", "click", "el_3", "", success=True)
    hints = mem.recall_similar("Search", "https://site.com/api?q=world")
    assert len(hints) == 1
