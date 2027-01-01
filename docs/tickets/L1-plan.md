# L1: accounts by invitation (plan)
Decided by the user on 28 Dec: login, **invite only**. The details below are the orchestrator's proposal.

**What people see.** The owner makes a one-time link (valid 7 days) and passes it on. Whoever opens it chooses a name and password and is logged in.
Forgotten password: a new link from the owner (24 hours). An account menu: change password, log out, log out everywhere, delete the account
with everything in it. The owner also sees the list of accounts and open links, and can withdraw a link, block or remove an account.
The page shows the owner names only, never other people's handwritings, photos or words.
Without `--accounts` (a laptop) nothing changes: no login, the data stays where it is.

**Storage.** `data/accounts.db` (SQLite from Python itself): accounts, sessions, links. Everything personal of an account is in
`data/accounts/<id>/`, with the present layout inside (`handwritings/`, `words.json`). Deleting the folder deletes everything.
**Passwords:** `hashlib.scrypt` with its own salt, at least 10 characters; hashing off the event loop, one at a time (memory).
**Sessions and links:** 256 random bits; only their SHA-256 is stored. Cookie `__Host-khatt`: Secure, HttpOnly, SameSite=Strict, 30 days.
Changing or resetting a password ends all other sessions. A link is used up in the same transaction that creates the account.
**Against guessing:** limits per name and per address, the same answer and time for a wrong name and a wrong password; Caddy's address
header counts only on requests from this machine. No secrets, tokens or personal text in logs.
**Isolation:** the account comes from the session only, never from the request. Handwritings, ink, learning, previews, own words and dictations
belong to one account; what is somebody else's answers 404, like what does not exist. Ending a session closes its open dictation.
The browser's own store (kept text, choices) is separate per account and cleared at logout.

**Stage A, now, new files only** (S2 and E2 still change `murmurink/server/app.py` and `web/`): `murmurink/accounts/` with tests: storage, passwords,
sessions, links, limits, command line `python -m murmurink.accounts` (first owner link, list, reset link). `web/login.html`, `login.css`, `login.js`
in English and Arabic. A written list of every route and shared object in the server, and what each needs.
**Stage B, after the present release:** connect it to the server and the page, move the existing handwriting to the owner's account
(copy, check, only then switch; the old folder stays until the user agrees to delete it), limits per account (handwritings, disk, one dictation).
**Stage C:** security review by somebody who did not write it, tests with two accounts on every route, then release. Caddy's shared password goes
last, by the user's own hand, once login has been checked on the server.
