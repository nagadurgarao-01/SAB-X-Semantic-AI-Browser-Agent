import pytest
from sab.browser import BrowserEngine
from sab.parser import DOMParser
from sab.semantic import SemanticEngine

def test_full_extraction_loop():
    """Tests the Playwright -> Parser -> Semantic Engine pipeline."""
    engine = BrowserEngine(headless=True)
    parser = DOMParser()
    semantic = SemanticEngine()
    
    try:
        engine.start()
    except PermissionError as exc:
        pytest.skip(f"Playwright launch is blocked in this environment: {exc}")
    try:
        # We use a fast, stable page
        engine.goto("https://example.com")
        html = engine.get_dom()
        
        elements = parser.parse(html)
        assert len(elements) > 0
        
        context = semantic.get_semantic_context(elements)
        
        # example.com has a heading "Example Domain"
        assert "Example Domain" in context
    finally:
        engine.stop()
