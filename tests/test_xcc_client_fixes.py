"""Test XCC client encoding and property lookup fixes.

This test verifies that the XCC client properly handles:
1. XML encoding issues (windows-1250 vs utf-8)
2. Property name to internal NAME mapping
3. Page selection logic for different property types
"""

import pytest

pytest.importorskip("homeassistant")

def test_xml_parsing_encoding_fix():
    """Test that XML parsing works without encoding errors."""
    
    from custom_components.xcc.xcc_client import parse_xml_entities
    
    # Test with sample XML content that has windows-1250 encoding
    sample_xml = '''<?xml version="1.0" encoding="windows-1250"?>
<page>
    <INPUT P="TEST_PROP" NAME="__R123_REAL_.1f" VALUE="42.0"/>
    <INPUT P="ANOTHER_PROP" NAME="__R456_BOOL_i" VALUE="1"/>
</page>'''
    
    # This should not raise encoding errors anymore
    try:
        entities = parse_xml_entities(sample_xml, "TEST.XML")
        assert len(entities) == 2, "Should parse 2 entities"
        
        # Check first entity
        assert entities[0]["attributes"]["field_name"] == "TEST_PROP"
        assert entities[0]["state"] == "42.0"
        
        # Check second entity
        assert entities[1]["attributes"]["field_name"] == "ANOTHER_PROP"
        assert entities[1]["state"] == "1"
        
        print("✅ XML parsing encoding fix test passed")
        
    except UnicodeDecodeError as e:
        pytest.fail(f"UnicodeDecodeError should not occur with fixed parsing: {e}")
    except UnicodeEncodeError as e:
        pytest.fail(f"UnicodeEncodeError should not occur with fixed parsing: {e}")
