"""Known phrases and own words: what is put right, and above all what is left alone."""
import time

import pytest

from murmurink.fixes import Fix, Heard, phrases
from murmurink.fixes.phrases import OwnWord, distance, find, letters, read_phrases, simple, sounds


def heard(text):
    """The words of a text, half a second each."""
    return [Heard(word, i / 2, i / 2 + 0.4) for i, word in enumerate(text.split())]


def fixes(text, language="en", own=()):
    return find(heard(text), language, list(own))


def fixed(text, language="en", own=(), also_unsure=False):
    """The text after its fixes."""
    words = text.split()
    for fix in reversed(fixes(text, language, own)):
        if fix.is_sure or also_unsure:
            words[fix.start:fix.stop] = fix.text.split()
    return " ".join(words)


@pytest.mark.parametrize("wrong, right", [
    ("She said asalm alaykum to us.", "She said Assalamu alaikum to us."),
    ("Asalamu alaikham, how are you?", "Assalamu alaikum, how are you?"),
    ("The children are well Alhamduliller.", "The children are well Alhamdulillah."),
    ("We flew to Karuchi yesterday.", "We flew to Karachi yesterday."),
    ("Yusuf advised Mubarak, and Hyderabar is far.", "Yusuf advised Mubarak, and Hyderabad is far."),
])
def test_clear_mishearings_are_put_right(wrong, right):
    assert fixed(wrong) == right


def test_words_are_matched_across_their_borders():
    assert fixes("he said a salam alay kum to me") == [Fix(2, 6, "Assalamu alaikum", True, "phrase")]


@pytest.mark.parametrize("text", [
    "He said salam and left.",
    "We saw a llama in the zoo.",
    "She lives in Charlotte now.",
    "We met Mubarak's brother.",
    "Allah or Lahore, the car ran to the head of the queue.",
    "Karen and Michelle sat with Marshall in the shallow water.",
    "As a long as you are here, the jab was sooner than numerous others.",
    "The corn is in the car.",
    "",
])
def test_ordinary_text_is_left_alone(text):
    assert fixes(text) == []


@pytest.mark.parametrize("text", [
    "Assalamu alaikum everyone", "inshallah we will", "in the Koran", "Mohammed and Muhammad", "Ramadan 2021", "in Medina",
    "Ramzan Mubarak to all", "Jazakallahu khairan brother",
])
def test_the_listed_spelling_and_other_choices_stay(text):
    assert fixes(text) == []


@pytest.mark.parametrize("text, right", [
    ("al hamdulillah I am fine", "Alhamdulillah I am fine"),
    ("a salam alaikum everyone", "Assalamu alaikum everyone"),
    ("assalam alaikum how are you", "Assalamu alaikum how are you"),
    ("salam or lake um my friends", "Assalamu alaikum my friends"),
    ("a salam or lake um my friends", "Assalamu alaikum my friends"),
    ("As-salamu alaykum, brother", "Assalamu alaikum, brother"),
    ("assalamualaikum everyone", "Assalamu alaikum everyone"),
    ("jazak allah khair", "Jazakallah khair"),
    ("masha allah very nice", "Mashallah very nice"),
    ("Insha'Allah we will", "Inshallah we will"),
])
def test_other_usual_spellings_become_the_listed_one(text, right):
    assert fixed(text) == right


BEFORE = "I a and he to my is we in so the as all said".split()
AFTER = "I a and he to my is we in so are here or us".split()


@pytest.mark.parametrize("text, right", [
    ("Asalam will like him everyone", "Assalamu alaikum everyone"),  # "him" is the end of "alaikum"
    ("He said, asalam will like him.", "He said, Assalamu alaikum."),
])
def test_an_ordinary_word_that_is_the_missing_end_goes_too(text, right):
    assert fixed(text) == right


@pytest.mark.parametrize("text", [
    "asalam will like my friends", "asalam will like I'm Ali", "asalam will like it everyone", "I'll have Julila, I am fine",
])
def test_an_unsure_end_is_only_suggested(text):
    found = fixes(text)
    assert [(fix.start, fix.stop, fix.is_sure) for fix in found] == [(0, 3, False)]


@pytest.mark.parametrize("text", [
    "Shukra in the morning", "Alhandoli all is good", "a salam or lake in the house",
    "hiderbard you know", "Barakalu fique I'm fine",
])
def test_a_word_that_often_follows_is_never_surely_taken(text):
    assert all(fix.stop <= len(text.split()) - 2 for fix in fixes(text) if fix.is_sure)


def test_a_phrase_without_its_end_waits_for_the_next_word():
    # The server drops a fix that overlaps an earlier one, so half a phrase must not be fixed first.
    assert fixes("asalam will like") == []
    assert fixed("asalam will like.") == "Assalamu alaikum."


def test_a_name_after_ill_have_stays():
    assert fixes("I'll have Jalila call you and I'll have Juliana too") == []


def lost_neighbours(spellings, language="en", own=(), before=BEFORE, after=AFTER):
    """Ordinary words beside a phrase that a fix, sure or not, would take away."""
    listed = {simple(spelling) for spelling in spellings}
    lost = []
    for spelling in spellings:
        count = len(spelling.split())
        for one, other in zip(before, after):
            for fix in fixes(f"{one} {spelling} {other}", language, own):
                # "a salam alaikum" is itself in the list, so there the "a" belongs to the phrase.
                if fix.start == 0 and simple(f"{one} {spelling}") not in listed or fix.stop == count + 2:
                    lost.append((one, spelling, other, fix.text))
    return lost


def test_no_fix_takes_an_ordinary_word_beside_a_phrase():
    spellings = [spelling for phrase in read_phrases()["en"]
                 for spelling in phrase.fine + phrase.also + phrase.heard + phrase.maybe]
    assert lost_neighbours(spellings) == []


def test_no_fix_takes_an_ordinary_word_beside_an_own_word():
    own = [OwnWord("Muzaffar", []), OwnWord("Srinagar", ["sri nagger"]), OwnWord("Ismail", []), OwnWord("Shahnawaz", [])]
    spellings = ["muzaffer", "Muzaffar", "srinager", "sri nagger", "sri nagar", "shah nawaz", "ismaeel", "shahnavaz"]
    assert lost_neighbours(spellings, own=own) == []
    assert fixed("I met muzaffer in srinager and he left", own=own) == "I met Muzaffar in Srinagar and he left"


def test_ordinary_words_do_not_join_into_an_own_word():
    own = [OwnWord(name, []) for name in ("Asif", "Abid", "Noman", "Sikandar")]
    assert fixes("as if a bid for no man took a 39-second break", own=own) == []


def test_no_fix_takes_an_ordinary_word_in_arabic_script():
    small = "و في من يا أنا هو على ثم".split()
    spellings = [spelling for phrase in read_phrases()["ar"] for spelling in phrase.fine + phrase.also + phrase.heard]
    assert lost_neighbours(spellings, "ar", [], small, small) == []
    assert lost_neighbours(["شهنواظ", "شه نواز"], "ar", [OwnWord("شهنواز", [])], small, small) == []
    small = "میں اور کے یہ وہ نے ہے سے".split()
    spellings = [spelling for phrase in read_phrases()["ur"] for spelling in phrase.fine + phrase.also + phrase.heard]
    assert lost_neighbours(spellings, "ur", [], small, small) == []


def test_marks_and_endings_stay():
    assert fixed("«Karuchi's» streets, Alhamduliller!") == "«Karachi's» streets, Alhamdulillah!"


def test_a_phrase_does_not_cross_the_end_of_a_sentence():
    assert fixes("We met Asalamu. Alaikum was there.") != [Fix(2, 4, "Assalamu alaikum.", True, "phrase")]


def test_own_words_are_found_by_sound():
    own = [OwnWord("Shahnawaz", []), OwnWord("Kubernetes", [])]
    assert fixed("I met Shahnavaz about Cubernetis today", own=own) == "I met Shahnawaz about Kubernetes today"


def test_own_words_say_so():
    assert fixes("I met Shahnavaz", own=[OwnWord("Shahnawaz", [])]) == [Fix(2, 3, "Shahnawaz", True, "own_word")]


def test_a_short_own_word_is_only_suggested_by_sound():
    [fix] = fixes("I met Nomin", own=[OwnWord("Noman", [])])
    assert not fix.is_sure and fix.text == "Noman"


def test_what_was_heard_before_is_learned():
    own = [OwnWord("Qasim", ["cassum", "cause a him"])]
    assert fixed("I called cassum and cause a him yesterday", own=own) == "I called Qasim and Qasim yesterday"
    assert fixes("I called cause a him yesterday", own=[OwnWord("Qasim", [])]) == []


@pytest.mark.parametrize("ordinary", ["costume", "cause him"])
def test_ordinary_words_heard_before_are_only_suggested(ordinary):
    [fix] = fixes(f"I called {ordinary} yesterday", own=[OwnWord("Qasim", [ordinary])])
    assert not fix.is_sure and fix.text == "Qasim"


def test_own_words_win_over_the_list():
    own = [OwnWord("Karachee", ["Karuchi"])]
    assert fixed("from Karuchi", own=own) == "from Karachee"
    assert fixes("from Karachee", own=own) == []


def test_own_words_work_in_arabic_and_urdu():
    assert fixed("ذهبت مع شهنواظ اليوم", "ar", [OwnWord("شهنواز", ["شهنواظ"])]) == "ذهبت مع شهنواز اليوم"
    assert fixed("میں نے خت کھولا", "ur", [OwnWord("Murmurink", ["خت"])], also_unsure=True) == "میں نے Murmurink کھولا"


def test_sound_alone_only_suggests_in_arabic_script():
    [fix] = fixes("ذهبت مع شهنواظ اليوم", "ar", [OwnWord("شهنواز", [])])
    assert not fix.is_sure and fix.text == "شهنواز"


def test_both_scripts_have_nearly_the_same_sounds():
    assert distance(sounds("karachi"), sounds("کراچی")) < 0.5
    assert distance(sounds("karachi"), sounds("لاہور")) > 2


def test_vowel_signs_do_not_matter():
    assert letters("السَّلامُ") == "السلام"


@pytest.mark.parametrize("odd", ["...", "«»", "a" * 500, "🙂", "123", "'", "\u064b"])
def test_odd_words_do_no_harm(odd):
    assert fixes(f"{odd} hello {odd}", own=[OwnWord(odd, [odd, ""])]) is not None


def test_an_unknown_language_has_only_own_words():
    assert fixes("bonjour Karuchi", "fr") == []


def test_fixes_do_not_overlap():
    found = fixes("asalm alaykum alhamduliller mashaller Karuchi ".strip() + " inshaller" * 5)
    assert all(one.stop <= other.start for one, other in zip(found, found[1:]))


def test_every_spelling_in_the_list_is_left_alone():
    for phrase in read_phrases()["en"]:
        for spelling in phrase.fine:
            assert fixes(f"we say {spelling} here") == [], spelling


@pytest.mark.parametrize("language, wrong, right", [
    ("ar", "فتحت كن بيوتر جديد", "فتحت كمبيوتر جديد"),
    ("ur", "اس نے کہا انشا اللہ اور گیا", "اس نے کہا ان شاء اللہ اور گیا"),
])
def test_foreign_words_in_arabic_and_urdu(language, wrong, right):
    assert fixed(wrong, language) == right
    assert fixes(right, language) == []


def test_eat_mubarak_is_only_suggested():
    [fix] = fixes("They eat Mubarak everyone")
    assert not fix.is_sure and fix.text == "Eid Mubarak"


def test_a_mistake_in_the_list_is_reported(tmp_path, monkeypatch):
    broken = tmp_path / "phrases.txt"
    broken.write_text("[en]\nKarachi | herd: Karuchi\n")
    monkeypatch.setattr(phrases, "PHRASES", broken)
    with pytest.raises(ValueError, match="line 2: 'herd'"):
        read_phrases.__wrapped__()


def test_it_is_fast_with_many_own_words():
    firsts = "Shahna Kuber Tanvee Zulfi Bilqui Mehru Ghazan Farhat Nasreen Iqba".split()
    lasts = "waz netes rul qar s nisa far ullah abad pur gar wala dar zai khan mand stan ani eshi oor".split()
    own = [OwnWord(first + last, []) for first in firsts for last in lasts]
    assert len(own) == 200
    fixes("the first call reads the lists", own=own)
    words = heard("I met Shanawas in Karuchi and we talked about the weather until Mehrunisa came with Zulficar " * 2)
    start = time.thread_time()
    find(words, "en", own)
    # Far more strange words at once than while speaking. Generous, because other programs may be busy.
    assert time.thread_time() - start < 0.15
