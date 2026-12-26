"""Test page attribute fix."""

from tests.module_loader import load_module

def test_page_attribute_in_parse_xml_entities():
    """Test that parse_xml_entities sets the correct page attribute."""
    
    print("🔍 TESTING PAGE ATTRIBUTE IN PARSE_XML_ENTITIES")
    print("=" * 70)
    
    # Import the function
    parse_xml_entities = load_module("xcc_client").parse_xml_entities
    
    # Mock XML content with INPUT elements
    mock_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<root>
<INPUT P="SVENKU" VALUE="24.5" NAME="SVENKU_REAL_"/>
<INPUT P="FVE-CONFIG-ENABLED" VALUE="1" NAME="FVE_CONFIG_ENABLED"/>
</root>'''
    
    # Test different page names
    test_cases = [
        ("STAVJED1.XML", "STAVJED"),
        ("FVE4.XML", "FVE"),
        ("OKRUH10.XML", "OKRUH"),
    ]
    
    for page_name, expected_device in test_cases:
        print(f"\n📄 Testing page: {page_name}")
        
        # Parse entities
        entities = parse_xml_entities(mock_xml, page_name, "xcc")
        
        print(f"   Found {len(entities)} entities")
        
        # Check that all entities have the correct page attribute
        for entity in entities:
            prop = entity["attributes"]["field_name"]
            page_attr = entity["attributes"].get("page")
            
            print(f"   Entity {prop}: page='{page_attr}'")
            
            # Verify page attribute is set correctly
            assert page_attr == page_name, f"Entity {prop} has wrong page: expected '{page_name}', got '{page_attr}'"
    
    print(f"\n✅ All entities have correct page attributes")

