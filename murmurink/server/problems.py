"""Problems the user can act on. The page translates them by code; `message` is the English text."""

MESSAGES = {
    "not_local": "This request did not come from the Murmurink page on this computer.",
    "bad_request": "Murmurink did not understand this request. Reload the page and try again. Your text is kept.",
    "busy": "Murmurink is already listening in another tab. Stop it there first.",
    "learning_now": "Murmurink is learning a handwriting, which needs the whole processor. Try again in a few minutes.",
    "busy_other": "Somebody else is speaking to Murmurink right now. It can only listen to one person at a time. Please try again in a few minutes.",
    "learning_other": "Murmurink is learning somebody else's handwriting right now, which takes about a minute. Please try again soon.",
    "listening_other": "Somebody else is speaking to Murmurink right now, and learning would slow that down. Please try again in a few minutes.",
    "too_many_uploads": "Murmurink is receiving other pictures right now. Please try again in a minute.",
    "upload_too_slow": "The pictures took too long to arrive. Try a better connection or smaller pictures.",
    "too_quiet": "Murmurink stopped listening, because it heard no words for a few minutes and others may be waiting. Your text is kept.",
    "logged_out": "You have been logged out. Your text is kept.",
    "speech_failed": "The speech recogniser stopped working. Your text is kept; press the button to go on.",
    "speech_stuck": "The speech recogniser stopped answering, so your last words may be missing. Your text is kept; press the button to go on.",
    "harakat_failed": "Murmurink could not add harakat. Your text is unchanged.",
    "too_slow": "This computer could not keep up, so Murmurink stopped listening. What you said until then is written. Close other programs before you go on.",
    "no_pages": "Choose at least one picture of your handwriting.",
    "too_many_pages": "That is too many pictures. Use at most 5 pages.",
    "text_too_long": "The text for this page is too long. One page holds at most 5,000 characters.",
    "no_arabic": "The text for this page has no Arabic letters.",
    "file_too_big": "This picture is larger than 25 MB. Use a smaller one.",
    "empty_file": "This file is empty. Choose the picture again.",
    "not_a_picture": "This file is not a picture Murmurink can read. Use a JPG, PNG or WebP picture.",
    "damaged_picture": "This picture is damaged and cannot be opened fully. Take or copy it again.",
    "picture_too_large": "This picture has too many pixels. Use one below 60 megapixels.",
    "picture_too_small": "This picture is too small to see the pen strokes. Use one at least 800 pixels long.",
    "blank_page": "No handwriting was found on this page. Use a dark pen, good light and a page that fills the picture.",
    "not_handwriting": "This picture does not look like a handwritten page.",
    "text_mismatch": "The writing on this page does not match its text. Check that the page is in {language}, and that the text is complete and in the same order.",
    "unreadable_page": "Murmurink could not read this page as {language}. Choose a page written in {language}, or choose another language. If the language is right, use a sharp, well-lit photo, or type what the page says.",
    "listening_now": "Murmurink is listening in another tab. Stop it there first, then try again.",
    "reader_missing": "The handwriting reader is not installed. Run once: uv run python -m murmurink.handwriting.download",
    "learning_failed": "Murmurink could not learn from these pages. Try a sharper, well-lit photo.",
    "learning_stopped": "Learning was stopped because the page did not answer. Try again.",
    "bad_own_words": "Murmurink can remember at most 500 words of your own, each with 1 to 60 characters.",
    "not_found": "This handwriting no longer exists.",
    "unreadable_handwriting": "This saved handwriting can no longer be read. Delete it and add it again.",
    "too_much_to_save": "This is too much for one file. Save the handwritings one by one, under “Manage my handwritings”.",
    "too_many_handwritings": "You have {limit} handwritings, which is the most Murmurink keeps for one person. Delete one first.",
    "preview_gone": "This preview is no longer there. Learn the handwriting again from your photos.",
    "not_ready": "This handwriting is not ready to be saved.",
    "bad_name": "Give the handwriting a name of 1 to 40 characters.",
    "bad_word": "This word is too long, or has letters that a handwriting does not have.",
    "storage_failed": "Murmurink could not write to its data folder. Check that the disk is not full.",
}

# Of the pages, for the messages that name it.
LANGUAGE_NAMES = {"ar": "Arabic", "en": "English", "ur": "Urdu"}


class Problem(Exception):
    """Something went wrong that the user should be told about.

    `details` are sent along for the page's own wording, and fill the gaps in the message.
    """

    def __init__(self, code: str, status: int = 400, page: int | None = None, **details):
        super().__init__(MESSAGES[code].format(**details))
        self.code = code
        self.status = status
        self.page = page  # counted from 1
        self.details = details

    def without_origin(self) -> "Problem":
        """The same problem without the error that caused it, whose traceback would keep the user's photos in memory."""
        return Problem(self.code, self.status, self.page, **self.details)

    def as_dict(self) -> dict:
        """The JSON form sent to the page."""
        body = {"type": "error", "code": self.code, "message": str(self)} | self.details
        if self.page is not None:
            body["page"] = self.page
        return body
