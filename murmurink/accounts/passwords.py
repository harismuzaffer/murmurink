"""Passwords: which are good enough, and their scrypt hashes.

N = 2^15, r = 8, p = 3 is one of the settings that OWASP names as equally strong. It takes 32 MiB, which the
server can spare while it learns a handwriting; the settings with 64 and 128 MiB are no safer. Measured on the
laptop: docs/tickets/L1.md.
"""
import base64
import hashlib
import hmac
import os
import threading
import unicodedata

from murmurink.accounts.names import name_key
from murmurink.accounts.problems import AccountProblem

COST, BLOCK, ROUNDS = 2 ** 15, 8, 3
MIN_LENGTH, MAX_LENGTH = 10, 1000
MIN_DIFFERENT = 5  # characters
# The usual first guesses that are long enough. Slow hashing and the limits on tries do the rest.
KNOWN = {"password12", "password123", "password1234", "passwordpassword", "mypassword", "letmein123", "welcome123",
         "iloveyou123", "1q2w3e4r5t", "1qaz2wsx3edc", "qwerty1234", "qwerty12345", "admin12345", "abcd123456",
         "abc1234567", "khattkhatt", "murmurink1"}
ROWS = ("01234567890123456789", "98765432109876543210", "qwertyuiopasdfghjklzxcvbnm", "abcdefghijklmnopqrstuvwxyz",
        "ضصثقفغعهخحجدشسيبلاتنمكطئءؤرلاىةوزظ")

one_at_a_time = threading.Lock()  # each takes 32 MiB and one of the server's two processors


def check_new(password, name: str) -> None:
    """Refuse a password that is too short, too long or among the first guesses."""
    if not isinstance(password, str):
        raise AccountProblem("bad_request")
    if len(password) > MAX_LENGTH:
        raise AccountProblem("long_password")
    text = unicodedata.normalize("NFKC", password).casefold()
    if len(text) < MIN_LENGTH:
        raise AccountProblem("short_password")
    without_name = name_key(text).replace(name_key(name), "")
    is_name = name_key(name) in name_key(text) and len(without_name) < MIN_DIFFERENT
    if len(set(text)) < MIN_DIFFERENT or text in KNOWN or any(text in row for row in ROWS) or is_name:
        raise AccountProblem("weak_password")


def make_hash(password: str) -> str:
    """The text to store: the settings, a new salt and the hash."""
    salt = os.urandom(16)
    return "$".join(["scrypt", str(COST), str(BLOCK), str(ROUNDS), encode(salt),
                     encode(scrypt(password, salt, COST, BLOCK, ROUNDS))])


def is_right(password: str, stored: str | None) -> bool:
    """Whether this is the password. Without a stored hash it takes the same time and is never right."""
    if stored is None or len(password) > MAX_LENGTH:
        make_hash(password[:MAX_LENGTH])
        return False
    _, cost, block, rounds, salt, expected = stored.split("$")
    found = scrypt(password, base64.b64decode(salt), int(cost), int(block), int(rounds))
    return hmac.compare_digest(found, base64.b64decode(expected))


def scrypt(password: str, salt: bytes, cost: int, block: int, rounds: int) -> bytes:
    # NFKC, because keyboards write the same letter in different ways. surrogatepass: any text must do.
    text = unicodedata.normalize("NFKC", password).encode("utf-8", "surrogatepass")
    with one_at_a_time:
        return hashlib.scrypt(text, salt=salt, n=cost, r=block, p=rounds, dklen=32,
                              maxmem=128 * block * (cost + rounds + 2) * 2)


def encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
