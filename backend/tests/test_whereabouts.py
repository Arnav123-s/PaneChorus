"""Several agents know together where the user is, on every system."""

from panechorus.desktop import Whereabouts


def test_an_agent_that_begins_while_another_one_has_the_keyboard_still_knows_the_user():
    place = Whereabouts()
    assert place.begin("a", "letter", lambda w: w == "browser a") == "letter"
    assert place.begin("b", "browser a", lambda w: w == "browser b") == "letter"
    assert place.is_agents("browser a") and place.is_agents("browser b") and not place.is_agents("letter")
    place.end("a")
    assert not place.is_agents("browser a") and place.is_agents("browser b")


def test_two_agents_in_the_same_browser():
    place = Whereabouts()
    in_browser = lambda w: w.startswith("browser")  # noqa: E731
    assert place.begin("a", "letter", in_browser) == place.begin("b", "browser a", in_browser) == "letter"


def test_a_user_who_is_in_the_window_of_the_agent_stays_there():
    place = Whereabouts()
    assert place.begin("a", "browser a", lambda w: w == "browser a") is None
    assert not place.is_agents("browser a")
    # For another agent that is simply where the user is.
    assert place.begin("b", "browser a", lambda w: w == "browser b") == "browser a"


def test_the_user_goes_somewhere_else_meanwhile():
    place = Whereabouts()
    place.begin("a", "letter", lambda w: w == "browser a")
    place.users = "music"
    assert place.begin("b", "browser a", lambda w: w == "browser b") == "music"
    place.end("a")
    place.end("b")
    assert place.begin("c", "letter", lambda w: w == "browser c") == "letter"
