from bs4 import BeautifulSoup, Tag
from typing import List, Dict, Set
from .models import DOMElement
import uuid

class DOMParser:
    """Parses raw HTML into structured DOMElement representations."""
    
    INTERACTABLE_TAGS = {'a', 'button', 'input', 'select', 'textarea'}
    # Tags whose text-only children are low-value for AI decision-making
    LOW_VALUE_CONTAINERS = {'footer', 'nav', 'aside', 'header'}

    @staticmethod
    def _has_buttonish_class(tag: Tag) -> bool:
        classes = tag.get('class', [])
        if isinstance(classes, str):
            classes = classes.split()
        return any('btn' in c.lower() for c in classes)
    
    def __init__(self):
        pass

    def parse(self, html: str) -> List[DOMElement]:
        soup = BeautifulSoup(html, 'html.parser')
        
        # Remove script and style elements
        for script in soup(["script", "style", "noscript", "svg"]):
            script.extract()

        elements = []

        for tag in soup.find_all(True):  # True finds all tags
            tag: Tag
            
            # Check if interactable or has significant text via ARIA roles and standard inputs
            accessible_roles = {'button', 'link', 'menuitem', 'checkbox', 'radio', 'textbox', 'combobox', 'searchbox', 'switch'}
            is_interactable = (
                tag.name in self.INTERACTABLE_TAGS
                or tag.get('role') in accessible_roles
                or tag.has_attr('tabindex')
                or tag.has_attr('onclick')
                or self._has_buttonish_class(tag)
            )
            text_content = tag.get_text(strip=True)

            # Keep non-interactable text only when it is likely high-signal context.
            if not is_interactable and len(text_content) < 4:
                continue
            
            # If it has no text and is not interactable, skip (simplify the tree)
            if not is_interactable and not text_content:
                continue
            
            # Skip text-only elements inside low-value containers (footer, nav, etc.)
            if not is_interactable and tag.find_parent(self.LOW_VALUE_CONTAINERS):
                continue
            
            # Skip very long text-only elements (decorative paragraphs)
            if not is_interactable and len(text_content) > 300:
                continue
                
            attributes = {k: v if isinstance(v, str) else " ".join(v) for k, v in tag.attrs.items()}
            
            # Read the ID injected safely by browser.py JS evaluator
            sab_id = tag.get('data-sab-id')
            if not sab_id:
                continue # Skip if somehow it missed the injection
            
            # Clean up the attributes so we don't send data-sab-id directly if not needed,
            # though sending it is harmless. We'll leave it in.
                
            el = DOMElement(
                element_id=str(sab_id),
                tag_name=tag.name,
                text_content=text_content,
                attributes=attributes,
                is_interactable=bool(is_interactable),
                xpath=None # Legacy field
            )
            elements.append(el)
            
        return elements
