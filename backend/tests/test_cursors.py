"""How the pointers of the agents move and look, without any screen."""

import math

import pytest

from panechorus import cursors
from panechorus.cursors import Cursor, Glide, draw, first_word, takes


def test_a_move_is_like_one_of_a_hand():
    for _ in range(20):
        glide = Glide((100, 100), (900, 500), 10.0)
        path = [glide.at(10 + glide.takes * i / 60) for i in range(61)]
        assert path[0] == pytest.approx((100, 100)) and path[-1] == pytest.approx((900, 500))
        speeds = [math.dist(a, b) for a, b in zip(path, path[1:])]
        assert max(speeds[25:35]) > 4 * max(speeds[0], speeds[-1])  # slow, fast, slow
        away = max(abs((x - 100) * 400 - (y - 100) * 800) / math.hypot(800, 400) for x, y in path)
        assert 10 < away < 70  # a little bend, never a detour
    assert takes(0) == 0 and takes(100) < takes(1000) <= 0.7


def test_a_new_goal_on_the_way_starts_from_where_it_is():
    cursor = Cursor("A", "#112233", "pet", "cat", 1, (0, 0), 0.0)
    cursor.go((800, 0), "think", "", 0.0)
    before = cursor.place(0.3)
    cursor.go((0, 600), "think", "", 0.3)
    assert math.dist(before, cursor.place(0.3)) < 2


def test_it_runs_there_with_the_word_types_and_then_thinks():
    cursor = Cursor("A", "#112233", "pet", "cat", 1, (0, 0), 0.0)
    cursor.go((800, 0), "type", "Milk", 0.0)
    there = cursor.glide.takes
    assert cursor.frame(there / 2)[0] == "move" and cursor.frame(there / 2)[2:] == (True, "Milk")
    assert cursor.frame(there + 0.1)[::3] == ("type", "Milk")
    assert cursor.frame(there + 3)[::3] == ("think", "")
    for doing in ("ask", "nap"):  # these stay as long as they are true
        cursor.go((800, 0), doing, "", 10.0)
        assert cursor.frame(60.0)[0] == doing
    cursor.leave(70.0)
    assert cursor.frame(70.5)[0] == "cheer" and not cursor.gone(70.5) and cursor.gone(72.0)


def test_it_is_calm_while_nothing_happens():
    cursor = Cursor("A", "#112233", "pet", "cat", 1, (0, 0), 0.0)
    pictures = [cursor.frame(i / 100) for i in range(1000)]
    assert sum(a != b for a, b in zip(pictures, pictures[1:])) < 30  # new pictures in ten seconds


@pytest.mark.parametrize("style", cursors.STYLES)
@pytest.mark.parametrize("scale", [1, 1.5, 2])
def test_every_picture_has_the_same_size(style, scale):
    sizes = set()
    for doing in ("move", *cursors.DOING):
        for frame in range(24):
            picture = draw("Name", "#0f766e", style, "bunny", scale, doing, frame, frame > 5, "Milk" if doing in ("move", "type") else "")
            sizes.add(picture.size)
    assert len(sizes) == 1
    still = [draw("Name", "#0f766e", style, "bunny", scale, doing, 1).tobytes() for doing in ("move", *cursors.DOING)]
    assert len(set(still)) == len(still)  # every action looks different


def test_only_simple_words_are_carried():
    assert first_word("  Milk and eggs") == "Milk" and first_word("Extraordinary") == "Extraordi…"
    assert first_word("") == "" and first_word("\u202eevil") == "…"
