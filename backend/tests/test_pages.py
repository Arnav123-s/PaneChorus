"""Pages of a browser that gives no place to what is out of view, as Chrome does on a Mac."""

from panechorus.desktop.pages import with_places

VIEW = (0, 100, 800, 500)


def lines(first, last, count=30):
    return [(n, f"line {n}", (0, 100 + 40 * (n - first), 800, 140 + 40 * (n - first)) if first <= n <= last else None) for n in range(count)]


def test_what_is_out_of_view_follows_below_and_above():
    placed = with_places(lines(10, 19), VIEW)
    assert [n for n, *_ in placed] == list(range(30))
    tops = [box[1] for *_, box in placed]
    assert tops == sorted(tops)
    assert [n for n, _, box in placed if box[3] > 501] == list(range(20, 30)) and [n for n, _, box in placed if box[1] < 99] == list(range(10))


def test_one_page_further_is_about_as_much_as_shows():
    bottom, high = VIEW[3], VIEW[3] - VIEW[1]
    goal = max((p for p in with_places(lines(0, 9), VIEW) if bottom + 1 < p[2][3] <= bottom + high * 0.95), key=lambda p: p[2][3])
    assert 17 <= goal[0] <= 19


def test_at_the_end_nothing_is_below_and_a_hidden_link_does_not_count():
    end = with_places(lines(20, 29), VIEW)
    assert not [p for p in end if p[2][3] > 501]
    hidden = [("skip", "Skip to the text", None), *lines(0, 9, 10), ("map", "Map", None)]
    assert [n for n, *_ in with_places(hidden, VIEW)] == list(range(10))


def test_a_page_without_any_place_stays_empty():
    assert with_places([(1, "a", None), (2, "b", None)], VIEW) == []


def test_chrome_on_a_mac_squeezes_what_is_out_of_view_into_one_pixel():
    """As measured there: the view ends at 683, and everything below it is said to be from 682 to 683."""
    view = (22, 140, 1002, 683)
    shows = [("Which wind is good?", 476, 507), ("A light breeze", 528, 549), ("How long is the line?", 631, 661)]
    hidden = ["Every kite comes with 30 metres", "Do you repair kites?", "Yes, most tears are mended", "Where are you?"]
    page = [(w, w, (204, a, 805, b)) for w, a, b in shows] + [(w, w, (204, 682, 805, 683)) for w in hidden]
    placed = with_places(page, view)
    assert [w for w, _, box in placed if box[3] > 684] == hidden
    tops = [box[1] for *_, box in placed]
    assert tops == sorted(set(tops))

    page = [(w, w, (204, 140, 805, 141)) for w in hidden] + [(w, w, (204, a, 805, b)) for w, a, b in shows]
    assert [w for w, _, box in with_places(page, view) if box[1] < 139] == hidden
    assert [w for w, _, box in with_places([*page[-3:], (1, "last", (204, 682, 805, 683))], view) if box[3] > 684] == [1]
