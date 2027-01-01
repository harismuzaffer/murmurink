"""Which letters join, share a body, and how a word is laid out on paper."""
from murmurink.handwriting.letters import Letter, as_drawn, clean, every_form, order_on_paper, split_groups


def shapes(word):
    return [[letter.text for letter in group] for group in split_groups(word)]


def test_a_word_breaks_after_letters_that_do_not_join():
    assert shapes("مدرسة") == [["م", "د"], ["ر"], ["س", "ة"]]


def test_lam_alef_is_one_letter():
    assert shapes("سلام") == [["س", "لا"], ["م"]]


def test_vowel_signs_and_stretching_are_dropped():
    assert clean("نَصٌّ كـــتاب") == "نص كتاب"


def test_numbers_run_left_to_right_inside_arabic():
    assert as_drawn("2026") == "6202"
    assert order_on_paper("عام5.8") == [0, 1, 2, 5, 4, 3]


def test_brackets_turn_around():
    assert as_drawn("(نص)") == ")نص("


def test_dots_do_not_change_the_family():
    assert Letter("ت", True, True).family == Letter("ن", True, True).family
    # At the end of a word nun is a deep bowl and ta is a flat boat.
    assert Letter("ت", True, False).family != Letter("ن", True, False).family


def test_every_form_covers_a_letter_that_joins_on_both_sides():
    forms = {(form.joined_right, form.joined_left) for form in every_form() if form.text == "ع"}
    assert forms == {(False, False), (False, True), (True, False), (True, True)}
