import asyncio
from pathlib import Path

import pytest

from fakes import FakeDesktop, FakeOverlay, Script
from panechorus.engine import Engine
from panechorus.files import PLACES, Files
from panechorus.store import Store


@pytest.fixture
def desktop():
    return FakeDesktop()


@pytest.fixture
def make_engine(tmp_path, desktop):
    def make(**answers):
        engine = Engine(Store(tmp_path), desktop, FakeOverlay(), Script(**answers))
        engine.store.data["settings"]["byHand"] = False  # only takes time here; it has tests of its own
        engine.shortcuts = False  # here a model answers every step; test_big_tasks.py has the short ways
        home = tmp_path / "home"
        engine.toolbox.files = Files({place: home / place for place in PLACES}, recycle=lambda path: Path(path).rename(home / "bin" / Path(path).name))
        for name in (*PLACES, "bin"):
            (home / name).mkdir(parents=True, exist_ok=True)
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
