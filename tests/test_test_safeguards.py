"""Tests for the deterministic test harness itself."""

from socket import socket

import pytest


def test_network_access_is_blocked() -> None:
    """The autouse safeguard rejects attempts to open network connections."""

    with (
        socket() as connection,
        pytest.raises(AssertionError, match="Tests must not access the network"),
    ):
        connection.connect(("127.0.0.1", 9))
