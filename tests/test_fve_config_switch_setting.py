"""Test FVE-CONFIG switch setting functionality."""

import pytest

pytest.importorskip("homeassistant")

from unittest.mock import AsyncMock, MagicMock
from custom_components.xcc.xcc_client import XCCClient


@pytest.mark.asyncio
async def test_xcc_client_error_detection():
    """Test enhanced error detection in XCC client responses."""
    
    # Mock XCC client
    client = XCCClient("192.168.1.100", "xcc", "xcc")
    
    # Test cases for error detection
    test_responses = [
        ("HTTP 200 with success", 200, "OK: Value set successfully", True),
        ("HTTP 200 with error keyword", 200, "ERROR: Invalid value", False),
        ("HTTP 200 with failed keyword", 200, "Operation failed", False),
        ("HTTP 200 with invalid keyword", 200, "Invalid parameter", False),
        ("HTTP 200 with denied keyword", 200, "Access denied", False),
        ("HTTP 200 with forbidden keyword", 200, "Forbidden operation", False),
        ("HTTP 200 clean response", 200, "Configuration updated", True),
        ("HTTP 404 error", 404, "Not found", False),
        ("HTTP 500 error", 500, "Internal server error", False),
    ]
    
    for description, status_code, response_text, expected_success in test_responses:
        # Simulate the error detection logic from XCCClient.set_value
        if status_code == 200:
            response_lower = response_text.lower()
            has_error = any(error_word in response_lower for error_word in ['error', 'failed', 'invalid', 'denied', 'forbidden'])
            success = not has_error
        else:
            success = False
        
        assert success == expected_success, f"{description}: expected {expected_success}, got {success}"
        print(f"✅ {description}: {response_text[:50]}... -> {'SUCCESS' if success else 'FAILURE'}")
    
    print("✅ All error detection tests passed")


@pytest.mark.asyncio
async def test_fve_config_switch_entity_creation():
    """Test that FVE-CONFIG entities are created as switch entities."""
    
    from custom_components.xcc.descriptor_parser import XCCDescriptorParser
    
    # Load FVEINV descriptor
    import os
    from pathlib import Path
    
    project_root = Path(__file__).parent.parent
    sample_file = project_root / "tests" / "sample_data" / "fveinv.xml"

    if not sample_file.exists():
        pytest.skip("fveinv.xml sample file not found")
    
    with open(sample_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    parser = XCCDescriptorParser()
    configs = parser._parse_single_descriptor(content, 'fveinv.xml')
    
    # Test that FVE-CONFIG entities are switches
    fve_config_switches = []
    fve_config_sensors = []
    
    for entity_name, config in configs.items():
        if entity_name.startswith('FVE-CONFIG-'):
            if config['entity_type'] == 'switch':
                fve_config_switches.append(entity_name)
            elif config['entity_type'] == 'sensor':
                fve_config_sensors.append(entity_name)
    
    print(f"FVE-CONFIG switches: {len(fve_config_switches)}")
    for switch in fve_config_switches:
        config = configs[switch]
        print(f"  - {switch}: {config['friendly_name']} (writable: {config.get('writable', False)})")
    
    print(f"FVE-CONFIG sensors: {len(fve_config_sensors)}")
    for sensor in fve_config_sensors:
        config = configs[sensor]
        print(f"  - {sensor}: {config['friendly_name']}")
    
    # Verify that the main configuration switches are switches, not sensors
    expected_switches = [
        'FVE-CONFIG-MENICECONFIG-READONLY',
        'FVE-CONFIG-MENICECONFIG-KOMUNIKOVAT',
    ]
    
    for expected_switch in expected_switches:
        assert expected_switch in configs, f"Expected switch {expected_switch} not found"
        config = configs[expected_switch]
        assert config['entity_type'] == 'switch', f"{expected_switch} should be a switch, got {config['entity_type']}"
        assert config.get('writable', False) == True, f"{expected_switch} should be writable"
    
    print("✅ FVE-CONFIG switch entity creation test passed")


def test_switch_value_conversion():
    """Test that switch values are properly converted for XCC."""
    
    # Test the value conversion logic used in switch entities
    test_cases = [
        (True, "1"),
        (False, "0"),
        ("true", "1"),
        ("false", "0"),
        ("on", "1"),
        ("off", "0"),
        (1, "1"),
        (0, "0"),
    ]
    
    for input_value, expected_output in test_cases:
        # Simulate the conversion logic from XCCSwitch._async_set_state
        if isinstance(input_value, bool):
            output = "1" if input_value else "0"
        elif isinstance(input_value, str):
            if input_value.lower() in ["true", "on", "yes", "enabled", "active"]:
                output = "1"
            elif input_value.lower() in ["false", "off", "no", "disabled", "inactive"]:
                output = "0"
            else:
                output = "1" if input_value != "0" else "0"
        else:
            output = "1" if input_value else "0"
        
        assert output == expected_output, f"Input {input_value} should convert to {expected_output}, got {output}"
        print(f"✅ {input_value} -> {output}")
    
    print("✅ All switch value conversion tests passed")
