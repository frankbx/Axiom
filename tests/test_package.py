"""Package-level smoke tests."""

import axiom


def test_package_is_importable() -> None:
    """The installed src-layout package exposes its version."""

    assert axiom.__version__ == "0.1.0"
