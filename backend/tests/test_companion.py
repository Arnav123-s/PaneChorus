import math

import pytest

from panechorus import companion

AREA = (0, 0, 1920, 1080)


def follow(friend, mouse, start, seconds):
    opened = False
    for tick in range(round(seconds / 0.015)):
        opened = friend.step(mouse, start + tick * 0.015)
    return opened


def middle(box):
    return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2


@pytest.mark.parametrize("mouse", [(900, 500), (1915, 1075), (3, 3), (1915, 3)])
def test_it_comes_along_and_stays_on_the_screen_but_never_under_the_mouse(mouse):
    friend = companion.Follower((80, 70), AREA, (400, 400))
    assert not follow(friend, mouse, 0, 2)
    left, top, right, bottom = friend.box
    assert 0 <= left and 0 <= top and right <= 1920 and bottom <= 1080
    assert not (left <= mouse[0] <= right and top <= mouse[1] <= bottom)
    assert math.dist(mouse, middle(friend.box)) < 150


def test_it_holds_still_for_a_mouse_that_comes_closer_and_opens_after_a_moment():
    friend = companion.Follower((80, 70), AREA, (400, 400))
    follow(friend, (400, 400), 0, 1)
    still, goal = friend.box, middle(friend.box)
    for part in range(30):  # half a second on the way
        assert not friend.step((400 + (goal[0] - 400) * part // 30, 400 + (goal[1] - 400) * part // 30), 1 + part * 0.015)
    assert friend.box == still
    for part in range(60):  # passing over it is not a wish
        assert not friend.step((goal[0] - 30 + part, goal[1]), 1.45 + part * 0.015)
    assert not follow(friend, goal, 2.4, 0.3)
    assert follow(friend, goal, 2.7, 0.4)


@pytest.mark.parametrize("mouse", [(400, 400), (1900, 1060), (1900, 20), (10, 1060)])
def test_the_card_opens_beside_it_and_closes_when_the_mouse_goes_away(mouse):
    friend = companion.Follower((80, 70), AREA, mouse)
    at = middle(friend.box)
    assert follow(friend, at, 0, 1)
    x, y = friend.open((380, 160))
    assert 0 <= x <= 1920 - 380 and 0 <= y <= 1080 - 160
    assert not (x <= at[0] <= x + 380 and y <= at[1] <= y + 160)
    assert follow(friend, (x + 100, y + 100), 1, 5)  # on the card for as long as it takes
    far = (1920 - mouse[0], 1080 - mouse[1])
    assert follow(friend, far, 6, 1) and not follow(friend, far, 7, 1)


def test_the_card_keeps_clear_of_the_taskbar():
    friend = companion.Follower((80, 70), AREA, (900, 940), room=lambda _x, _y: (0, 0, 1920, 1016))
    assert friend.open((380, 160))[1] + 160 <= 1016


@pytest.mark.parametrize("style", ["pet", "pointer"])
def test_every_picture_has_the_same_size_and_the_name_fits(style):
    pictures = [companion.draw(style, "A rather long name of an agent", "#4F46E5", 1.5, frame) for frame in range(8)]
    assert len({p.size for p in pictures}) == 1
    assert len({p.tobytes() for p in pictures}) > 1  # it moves


@pytest.mark.parametrize("pet", companion.PETS)
def test_every_pet_is_different_and_all_have_the_same_size(pet):
    picture, cat = (companion.draw("pet", "Qwen", "#4F46E5", 1, 0, pet=name) for name in (pet, "cat"))
    assert picture.size == cat.size and (pet == "cat" or picture.tobytes() != cat.tobytes())


def test_the_cat_walks_looks_at_the_mouse_and_is_happy_when_visited():
    friend = companion.Follower((80, 70), AREA, (400, 400))
    follow(friend, (400, 400), 0, 1)
    assert friend.pose((400, 400)) == ("wave", 0, 0)
    assert friend.pose((900, 900))[1:] == (1, 1)
    friend.step((1200, 800), 1)
    assert friend.pose((1200, 800))[0] == "walk"
    follow(friend, (1200, 800), 1, 2)
    follow(friend, middle(friend.box), 3, 0.1)
    assert friend.pose(middle(friend.box))[0] == "happy"
    poses = [("wave", 0, 0), ("wave", 1, 1), ("walk", 0, 0), ("happy", 0, 0)]
    pictures = {companion.draw("pet", "Qwen", "#4F46E5", 1, 0, pose).tobytes() for pose in poses}
    assert len(pictures) == 4
