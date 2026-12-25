"""Load integration modules by path, for tests that run without Home Assistant.

``custom_components.xcc`` imports Home Assistant in its ``__init__``.
"""

import importlib.util
import sys
from pathlib import Path

XCC_DIR = Path(__file__).parent.parent / "custom_components" / "xcc"


def load_module(name):
    """Return the integration module ``name``, loaded under a private name."""

    def load_as(module_name, filename):
        spec = importlib.util.spec_from_file_location(module_name, XCC_DIR / filename)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module

    # xcc_client falls back to a top-level import of descriptor_parser.
    load_as("descriptor_parser", "descriptor_parser.py")
    return load_as(f"_standalone_{name}", f"{name}.py")
