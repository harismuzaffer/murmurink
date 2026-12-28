"""Problems the user can act on. The page translates them by code; `message` is the English text."""

MESSAGES = {
    "not_local": "This request did not come from the Khatt page on this computer.",
    "bad_request": "Khatt did not understand this request. Reload the page and try again. Your text is kept.",
    "busy": "Khatt is already listening in another tab. Stop it there first.",
    "learning_now": "Khatt is learning a handwriting, which needs the whole processor. Try again in about a minute.",
    "speech_failed": "The speech recogniser stopped working. Your text is kept; press the button to go on.",
    "speech_stuck": "The speech recogniser stopped answering, so your last words may be missing. Your text is kept; press the button to go on.",
    "too_slow": "This computer could not keep up, so Khatt stopped listening. What you said until then is written. Close other programs before you go on.",
    "no_pages": "Choose at least one picture of your handwriting.",
    "too_many_pages": "That is too many pictures. Use at most 8 pages.",
    "text_too_long": "The text for this page is too long. One page holds at most 5,000 characters.",
    "no_arabic": "The text for this page has no Arabic letters.",
    "file_too_big": "This picture is larger than 25 MB. Use a smaller one.",
    "empty_file": "This file is empty. Choose the picture again.",
    "not_a_picture": "This file is not a picture Khatt can read. Use a JPG, PNG or WebP picture.",
    "damaged_picture": "This picture is damaged and cannot be opened fully. Take or copy it again.",
    "picture_too_large": "This picture has too many pixels. Use one below 60 megapixels.",
    "picture_too_small": "This picture is too small to see the pen strokes. Use one at least 800 pixels long.",
    "blank_page": "No handwriting was found on this page. Use a dark pen, good light and a page that fills the picture.",
    "not_handwriting": "This picture does not look like a handwritten page.",
    "text_mismatch": "The writing on this page does not match its text. Check that the text is complete and in the same order.",
    "unreadable_page": "Khatt could not read this page. Use a sharp, well-lit photo of a page in Arabic, or type what it says.",
    "listening_now": "Khatt is listening in another tab. Stop it there first, then learn the handwriting.",
    "reader_missing": "The handwriting reader is not installed. Run once: uv run python -m khatt.handwriting.download",
    "learning_failed": "Khatt could not learn from these pages. Try a sharper, well-lit photo.",
    "learning_stopped": "Learning was stopped because the page did not answer. Try again.",
    "not_found": "This handwriting no longer exists.",
    "unreadable_handwriting": "This saved handwriting can no longer be read. Delete it and add it again.",
    "not_ready": "This handwriting is not ready to be saved.",
    "bad_name": "Give the handwriting a name of 1 to 40 characters.",
    "bad_word": "This word is too long to draw.",
    "storage_failed": "Khatt could not write to its data folder. Check that the disk is not full.",
}


class Problem(Exception):
    """Something went wrong that the user should be told about."""

    def __init__(self, code: str, status: int = 400, page: int | None = None):
        super().__init__(MESSAGES[code])
        self.code = code
        self.status = status
        self.page = page  # which uploaded page, counted from 1

    def as_dict(self) -> dict:
        """The JSON form sent to the page."""
        body = {"type": "error", "code": self.code, "message": MESSAGES[self.code]}
        if self.page is not None:
            body["page"] = self.page
        return body
