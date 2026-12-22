import pytest

from panechorus import card

REQUEST = {
    "id": "ok-1", "agentName": "Qwen", "color": "#4F46E5", "kind": "risk", "title": "Run PowerShell: Remove-Item C:\\old.txt",
    "exact": "Remove-Item C:\\old.txt", "window": "Desktop", "reason": "This command can delete files.", "canRemember": False, "review": None,
}


def test_buttons_are_where_the_card_says():
    image, places = card.draw(REQUEST)
    assert places.keys() == {"no", "yes"}
    for answer, (left, top, right, bottom) in places.items():
        assert 0 <= left < right <= image.width and 0 <= top < bottom <= image.height
        assert card.answer_at(places, (left + right) // 2, (top + bottom) // 2) == answer
    assert card.answer_at(places, 3, 3) == ""
    assert card.draw({**REQUEST, "canRemember": True}, 2.0)[1].keys() == {"no", "yes", "always"}


@pytest.mark.parametrize("exact", ["x\n" * 40, "word " * 300, "safe\u202egnirts", "zero\u200bwidth", "\u041f\u0440\u0438\u0432\u0435\u0442", "a\x07b"])
def test_what_the_card_cannot_show_cannot_be_approved_there(exact):
    assert card.draw({**REQUEST, "exact": exact, "canRemember": True})[1].keys() == {"no"}


def test_everything_shown_when_it_fits():
    assert "yes" in card.draw({**REQUEST, "exact": "Hello caf\u00e9 \u201cquoted\u201d\nsecond line"})[1]
