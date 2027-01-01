"""Problems with accounts. The page translates them by code; `message` is the English text."""

MESSAGES = {
    "bad_request": "Murmurink did not understand this request. Reload the page and try again.",
    "not_logged_in": "You are not logged in.",
    "account_changed": "Somebody else has logged in in this browser. Reload the page.",
    "owner_only": "Only the owner can do this.",
    "wrong_login": "This name and password do not belong together.",
    "wrong_password": "This password is not right.",
    "blocked": "This account is blocked. Ask the person who invited you.",
    "too_many_tries": "Too many tries. Wait a little, then try again.",
    "server_busy": "Murmurink is busy. Try again in a few seconds.",
    "bad_link": "This link does not work any more. Each link works once and for a limited time. Ask for a new one.",
    "bad_name": "Use 2 to 40 letters or numbers for the name, all Arabic or all Latin letters. Spaces and . - _ ' may stand between them.",
    "name_taken": "This name, or one that looks like it, is taken. Choose another one.",
    "short_password": "Use at least 10 characters for the password.",
    "long_password": "This password is too long. Use at most 1,000 characters.",
    "weak_password": "This password is too easy to guess. Use one that is not your name, a row of keys or a known password.",
    "last_owner": "This is the only owner's account. Without it nobody could invite people or help them back in.",
    "own_account": "You cannot block or remove your own account here.",
    "owner_link": "A new password link for an owner can only be made on the server itself.",
    "too_many_links": "There are too many open links. Withdraw some of them first.",
    "bad_note": "Use at most 40 characters for the note.",
    "no_account": "This account does not exist.",
    "no_link": "This link is no longer open.",
    "files_left": "The account is closed, but some of its files could not be deleted. Murmurink tries again when it starts.",
    "storage_failed": "Murmurink could not use its list of accounts. Try again later.",
}


class AccountProblem(Exception):
    """Something the user should be told about. `status` is the HTTP answer that fits, `details` go to the page."""

    def __init__(self, code: str, status: int = 400, **details):
        super().__init__(MESSAGES[code])
        self.code = code
        self.status = status
        self.details = details

    def as_dict(self) -> dict:
        """The JSON form sent to the page, the same as that of the app's other problems."""
        return {"type": "error", "code": self.code, "message": str(self)} | self.details


class BadDatabase(Exception):
    """The file with the accounts cannot be used. The message is for whoever runs the server."""
