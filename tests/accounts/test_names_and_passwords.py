"""Which names and passwords are allowed, and which names count as the same."""
import time

import pytest

from murmurink.accounts import AccountProblem, passwords
from murmurink.accounts.names import clean_name, name_key


@pytest.mark.parametrize("given, kept", [
    ("Sara", "Sara"), ("  Sara   Lind ", "Sara Lind"), ("سارة", "سارة"), ("عبد الله ٢", "عبد الله ٢"), ("مُحَمَّد", "مُحَمَّد"),
    ("Zoe\u0301", "Zo\u00e9"), ("Ｓａｒａ", "Sara"), ("o'neill-2", "o'neill-2"), ("چوہدری", "چوہدری"), ("Sara\u00a0Lind", "Sara Lind"),
])
def test_good_names(given, kept):
    assert clean_name(given) == kept


@pytest.mark.parametrize("name", [
    "", " ", "a", "a" * 41, "a" * 100_000, None, 5, "123456", "--", ".sara", "sara-", "\u064eسارة",
    "Sar\u0430",  # a Cyrillic a
    "Σara", "Sara سارة",
    "ara\u202eS", "sara\u200b", "sara\u200f", "\u2066sara", "sa\u00adra", "sara\n", "sara\t2", "sara\x00", "sara\ud800",
    "a/b", "sara<b>", "sara😀", "سـارة", "س\u064e\u064f\u0650\u0651ارة", "s\u0336ara", "ﷲ\u202e", "sɑra",
])
def test_bad_names(name):
    with pytest.raises(AccountProblem) as problem:
        clean_name(name)
    assert problem.value.code == "bad_name"


@pytest.mark.parametrize("one, other", [
    ("Sara", "sARA"), ("Zoé", "ZOE\u0301"), ("Zoé", "zoe"), ("Sara Lind", "sara.lind"), ("Ali", "AIi"), ("Bob0", "BobO"),
    ("أحمد", "احمد"), ("سارة", "ساره"), ("مُحَمَّد", "محمد"), ("علي", "على"), ("كريم", "کریم"), ("Straße", "STRASSE"),
    ("نور ٢", "نور 2"), ("نور ۲", "نور ٢"), ("Ｓａｒａ", "Sara"),
])
def test_names_that_count_as_the_same(one, other):
    assert name_key(one) == name_key(other)


def test_different_names_stay_different():
    names = ["Sara", "Sarah", "Omar", "Noor", "نور", "نورة", "سارة", "محمد", "محمود", "Sara 2", "Sara 3"]
    assert len({name_key(name) for name in names}) == len(names)


@pytest.mark.parametrize("text", ["", "\ud800", "\x00", "x" * 1_000_000, "\u202e", "😀"])
def test_any_text_has_a_key(text):
    name_key(text).encode("utf-8")


@pytest.mark.parametrize("password, code", [
    ("nine char", "short_password"), ("x" * 1001, "long_password"), ("aaaaaaaaaaaa", "weak_password"),
    ("1234567890", "weak_password"), ("QWERTYUIOP", "weak_password"), ("Password123", "weak_password"),
    ("SaraAlHarbi1", "weak_password"), ("sara al-harbi", "weak_password"), ("saraalharbisaraalharbi", "weak_password"), (None, "bad_request"),
])
def test_bad_passwords(password, code):
    with pytest.raises(AccountProblem) as problem:
        passwords.check_new(password, "Sara al Harbi")
    assert problem.value.code == code


@pytest.mark.parametrize("password", ["three green lamps", "ثلاثة مصابيح خضراء", "8273645182", "x7" * 5 + "abcd" * 240, "Sara likes tea"])
def test_good_passwords(password):
    passwords.check_new(password, "Sara")
    stored = passwords.make_hash(password)
    assert passwords.is_right(password, stored)
    assert not passwords.is_right(password + "x", stored)
    assert password not in stored


def test_the_same_password_from_another_keyboard():
    assert passwords.is_right("cafe\u0301 au lait", passwords.make_hash("café au lait"))


def test_two_hashes_of_a_password_differ():
    assert passwords.make_hash("three green lamps") != passwords.make_hash("three green lamps")


@pytest.mark.parametrize("password", ["", "x" * 1001, "x" * 1_000_000, "\ud800 and more", "\x00" * 12])
def test_any_text_can_be_tried(password):
    assert not passwords.is_right(password, passwords.make_hash("three green lamps"))
    assert not passwords.is_right(password, None)


def test_a_hash_keeps_its_settings(monkeypatch):
    """So the cost can be raised later without locking anybody out."""
    stored = passwords.make_hash("three green lamps")
    monkeypatch.setattr(passwords, "COST", 32)
    assert passwords.is_right("three green lamps", stored)


def test_real_cost_is_high_and_the_same_for_unknown_names():
    stored = passwords.make_hash("three green lamps")

    def seconds(*given):
        """The quickest of three: what else runs on the computer only makes it slower."""
        times = []
        for _ in range(3):
            start = time.perf_counter()
            passwords.is_right(*given)
            times.append(time.perf_counter() - start)
        return min(times)

    wrong, unknown, long = seconds("wrong password", stored), seconds("wrong password", None), seconds("x" * 100_000, stored)
    assert wrong > 0.05
    assert unknown == pytest.approx(wrong, rel=0.5)
    assert long == pytest.approx(wrong, rel=0.5)
