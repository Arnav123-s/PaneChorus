import asyncio

import pytest

from fakes import FakeDesktop, FakeOverlay, Script
from panechorus.engine import Engine
from panechorus.store import Store


@pytest.fixture
def desktop():
    return FakeDesktop()


@pytest.fixture
def make_engine(tmp_path, desktop):
    def make(**answers):
        engine = Engine(Store(tmp_path), desktop, FakeOverlay(), Script(**answers))
        engine.store.data["settings"]["byHand"] = False  # only takes time here; it has tests of its own
        for agent in engine.store.agents:
            agent["lastStatus"] = "ready"
        return engine

    return make


@pytest.fixture
def until():
    async def wait(condition, seconds=3.0):
        for _ in range(int(seconds / 0.01)):
            if condition():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("Condition was not met in time.")

    return wait
