"""The rules for showing and settling words, on made-up recogniser output."""
import pytest

from murmurink.speech.settling import Settler, Word


def spoken(text, step=0.4):
    """Words of `text`, one every `step` seconds."""
    return [Word(word, i * step, i * step + step - 0.05) for i, word in enumerate(text.split())]


@pytest.fixture
def settler():
    return Settler(show_after=0.1, settle_after=1.0)


def test_a_new_word_waits_for_a_moment(settler):
    assert settler.update(1.0, spoken("في")).newest == []
    assert settler.update(1.12, spoken("في")).newest == ["في"]


def test_a_word_followed_by_another_does_not_wait(settler):
    assert settler.update(1.0, spoken("في البيت")).newest == ["في"]


def test_a_guess_that_changes_at_once_is_never_shown(settler):
    settler.update(1.0, spoken("في البيت"))
    settler.update(1.2, spoken("في البيت"))
    settler.update(1.4, spoken("في البيت كبر"))
    settler.update(1.45, spoken("في البيت كبير"))
    assert settler.update(1.6, spoken("في البيت كبير")).newest == ["في", "البيت", "كبير"]


def test_a_shown_word_stays_until_its_correction_is_steady(settler):
    settler.update(1.0, spoken("في بيت"))
    settler.update(1.2, spoken("في بيت"))
    assert settler.update(1.3, spoken("في البيت")).newest == ["في", "بيت"]
    assert settler.update(1.45, spoken("في البيت")).newest == ["في", "البيت"]


def test_the_wandering_full_stop_is_hidden_and_does_not_restart_the_wait(settler):
    settler.update(1.0, spoken("في البيت."))
    assert settler.update(1.12, spoken("في البيت")).newest == ["في", "البيت"]
    assert settler.update(1.2, spoken("في البيت.")).newest == ["في", "البيت"]


def test_words_settle_when_steady_and_followed_by_others(settler):
    settler.update(1.0, spoken("واحد اثنان ثلاثة أربعة"))
    transcript = settler.update(2.1, spoken("واحد اثنان ثلاثة أربعة"))
    assert transcript.settled == ["واحد", "اثنان", "ثلاثة"]
    assert transcript.newest == ["أربعة"]


def test_the_last_word_settles_in_a_pause(settler):
    settler.update(1.0, spoken("في البيت."))
    assert settler.update(2.1, spoken("في البيت.")).newest == ["البيت"]
    transcript = settler.update(2.25, spoken("في البيت."))
    assert (transcript.settled, transcript.newest) == (["في", "البيت."], [])


def test_words_before_a_pause_do_not_come_again(settler):
    settler.update(1.0, spoken("في البيت"))
    settler.update(2.25, spoken("في البيت"))
    corrected = [Word("في", 0, 0.35), Word("البيوت.", 0.4, 1.6)]
    assert settler.update(2.4, corrected, committed=2).settled == ["في", "البيت"]
    later = corrected + [Word("ثم", 2.6, 2.7), Word("ذهب", 2.9, 3.0)]
    assert settler.update(3.2, later, committed=2).newest == ["ثم"]
    assert settler.finish(later).settled == ["في", "البيت", "ثم", "ذهب"]


def test_settled_words_have_times(settler):
    settler.update(1.0, spoken("واحد اثنان ثلاثة"))
    assert settler.update(2.1, spoken("واحد اثنان ثلاثة")).times == [pytest.approx((0, 0.35)), pytest.approx((0.4, 0.75))]
    assert len(settler.finish(spoken("واحد اثنان ثلاثة")).times) == 3


def test_committed_words_settle_at_once(settler):
    assert settler.update(1.0, spoken("واحد اثنان."), committed=2).settled == ["واحد", "اثنان."]


def test_settled_words_survive_a_later_change_of_mind(settler):
    settler.update(1.0, spoken("واحد اثنان ثلاثة أربعة"))
    settler.update(2.1, spoken("واحد اثنان ثلاثة أربعة"))
    transcript = settler.update(2.5, spoken("واحد أثنين ثلاثة أربعة"), committed=4)
    assert transcript.settled == ["واحد", "اثنان", "ثلاثة", "أربعة"]


def test_a_settled_word_is_not_repeated_when_its_time_moves(settler):
    settler.update(1.0, spoken("واحد اثنان ثلاثة أربعة"))
    settler.update(2.1, spoken("واحد اثنان ثلاثة أربعة"))
    later = [Word(w.text, w.start + 0.3, w.end + 0.3) for w in spoken("واحد اثنان ثلاثة أربعة")]
    assert settler.finish(later).settled == ["واحد", "اثنان", "ثلاثة", "أربعة"]


def test_a_word_said_twice_is_kept_twice(settler):
    settler.update(1.0, spoken("لا لا لا شكرا"))
    settler.update(2.1, spoken("لا لا لا شكرا"))
    assert settler.finish(spoken("لا لا لا شكرا")).settled == ["لا", "لا", "لا", "شكرا"]


def test_finish_settles_everything(settler):
    settler.update(1.0, spoken("في البيت"))
    transcript = settler.finish(spoken("في البيت الكبير."))
    assert (transcript.settled, transcript.newest) == (["في", "البيت", "الكبير."], [])


def test_nothing_heard(settler):
    assert settler.update(1.0, []).newest == []
    assert settler.finish([]).settled == []
