"""No-database modes actively trip on engine/network/identity-store use."""

import socket
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from .sql import SafetyViolation


@contextmanager
def no_database():
    import sqlalchemy
    from sqlalchemy.engine import Engine

    from nfl_quant.core.players.identity import PlayerStore
    from nfl_quant.db import engine

    def forbidden(*args, **kwargs):
        raise SafetyViolation("NO_DATABASE_TRIPWIRE")

    with ExitStack() as stack:
        for owner, name in (
            (sqlalchemy, "create_engine"),
            (engine, "build_engine"),
            (engine, "create_engine"),
            (Engine, "connect"),
            (PlayerStore, "__init__"),
            (socket.socket, "connect"),
            (socket.socket, "connect_ex"),
            (socket, "create_connection"),
        ):
            stack.enter_context(patch.object(owner, name, forbidden))
        yield
