from pathlib import Path

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"
HERE = str(Path(__file__).resolve().parents[1] / "custom_components")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    # Newer test plugins ship their own custom_components package, which hides ours: add ours to it
    import custom_components
    if HERE not in list(custom_components.__path__):
        custom_components.__path__.append(HERE)
    yield
