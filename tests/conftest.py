"""Shared test safeguards."""

from collections.abc import Generator
from socket import socket
from typing import NoReturn

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """Fail every test that attempts to open a network socket."""

    def blocked(*args: object, **kwargs: object) -> NoReturn:
        del args, kwargs
        raise AssertionError("Tests must not access the network")

    monkeypatch.setattr(socket, "connect", blocked)
    monkeypatch.setattr(socket, "connect_ex", blocked)
    yield
