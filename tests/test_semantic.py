from sab.semantic import SemanticEngine
from sab.models import DOMElement

def test_semantic_context():
    elements = [
        DOMElement(
            element_id="el_0",
            tag_name="button",
            text_content="Submit",
            attributes={'role': 'button'},
            is_interactable=True,
            xpath="/html/body/button"
        ),
        DOMElement(
            element_id="el_1",
            tag_name="div",
            text_content="",
            attributes={'class': 'spacer'},
            is_interactable=False,
            xpath="/html/body/div"
        )
    ]
    
    engine = SemanticEngine()
    context = engine.get_semantic_context(elements)
    
    assert "el_0" in context
    assert "Submit" in context
    assert "el_1" not in context  # Div without text and non-interactable should be filtered
