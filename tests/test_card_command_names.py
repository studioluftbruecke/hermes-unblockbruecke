"""`/card <deck>` takes the name the page shows and every entry `/card decks` lists."""
import pytest

from ub_fakes import FakeCtx, card, deck_doc, load_plugin, make_store, sub, write_user_deck


def card_command(tmp_path, *own_decks):
    store = make_store(tmp_path)
    for doc in own_decks:
        write_user_deck(store, doc)
    ctx = FakeCtx(tmp_path / "data")
    load_plugin().register(ctx)
    return ctx.commands["card"]


def own(slug, name, line):
    """A one-card deck, so a draw from it is known by its line."""
    return deck_doc(slug, name=name, cards=[card(1, human=line)])


@pytest.mark.parametrize("word", ["human", "Human", " HUMAN ", "human-unblock"])
def test_human_draws_from_the_deck_the_page_calls_human(tmp_path, word):
    assert card_command(tmp_path)(word).startswith("Human · hu-")


def test_agent_still_draws_from_the_agent_deck_with_both_faces(tmp_path):
    command = card_command(tmp_path, own("agent", "Agent", "My own agent line."))
    answer = command("agent")
    assert answer.startswith("Agent · ag-") and "For an agent: " in answer


def test_an_own_deck_is_drawn_by_its_name_with_spaces(tmp_path):
    assert "Who gets the call?" in card_command(tmp_path, own("release-day", "Release day", "Who gets the call?"))("Release  Day")


def test_a_file_name_wins_over_a_name(tmp_path):
    command = card_command(tmp_path, own("human", "Night shift", "From the file human."), own("music", "Coding", "Named Coding."))
    assert "From the file human." in command("human")
    assert command("coding").startswith("Coding · co-")


def test_a_shipped_name_wins_over_the_same_name_on_an_own_deck(tmp_path):
    command = card_command(tmp_path, own("a-people", "Human", "From my people deck."))
    assert command("human").startswith("Human · hu-")
    assert "From my people deck." in command("a-people")


@pytest.mark.parametrize("name", ["Human", "People"])
def test_an_own_copy_of_human_is_what_human_draws(tmp_path, name):
    command = card_command(tmp_path, own("human-unblock-own", name, "From my copy."))
    assert "From my copy." in command("human") and "From my copy." in command(name)


def test_every_deck_the_list_names_can_be_drawn(tmp_path):
    lines = {slug: f"Only in {slug}." for slug in ("agent", "decks", "help", "release-day", "human-unblock-own")}
    command = card_command(tmp_path, *(own(slug, slug.capitalize(), line) for slug, line in lines.items()))
    listed = [entry.rsplit(" (", 1)[0] for entry in command("decks").removeprefix("Decks: ").split(", ")]
    drawn = [command(entry) for entry in listed]
    assert len(listed) == len(sub("decks").SHIPPED) - 1 + len(lines)
    for line in lines.values():
        assert sum(line in answer for answer in drawn) == 1, (line, listed)
    assert all(" · " in answer.splitlines()[0] for answer in drawn), drawn
