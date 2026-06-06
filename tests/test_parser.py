from sab.parser import DOMParser

def test_parser_anchors():
    html = '''
    <html>
        <body>
            <a href="https://example.com" class="link-item" data-sab-id="el_0">Click Me</a>
        </body>
    </html>
    '''
    parser = DOMParser()
    elements = parser.parse(html)
    
    # Check that anchor tag is captured, is_interactable, and text is extracted
    anchors = [e for e in elements if e.tag_name == 'a']
    assert len(anchors) == 1
    anchor = anchors[0]
    
    assert anchor.text_content == "Click Me"
    assert anchor.is_interactable is True
    assert anchor.attributes.get('href') == "https://example.com"

def test_parser_input():
    html = '''
    <input type="text" name="username" placeholder="Enter Username" data-sab-id="el_1"/>
    '''
    parser = DOMParser()
    elements = parser.parse(html)
    
    inputs = [e for e in elements if e.tag_name == 'input']
    assert len(inputs) == 1
    inp = inputs[0]
    
    assert inp.is_interactable is True
    assert inp.attributes.get('type') == 'text'
    assert inp.attributes.get('placeholder') == 'Enter Username'
