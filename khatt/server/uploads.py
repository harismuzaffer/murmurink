"""Reading uploaded handwriting pages safely. File names from the browser are never used."""
import io
import re
import warnings

import numpy as np
from aiohttp import web
from PIL import Image, ImageOps, UnidentifiedImageError

from khatt.server.problems import Problem

MAX_PAGES = 8
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TEXT_CHARACTERS = 5_000
MAX_PIXELS = 60_000_000
MIN_LONG_SIDE = 800
FORMATS = ("JPEG", "PNG", "WEBP")


async def read_form(request: web.Request, saved: int = 0) -> tuple[list[bytes], list[str]]:
    """Read the `page` files and `text` fields of the learning form; they pair up in order.

    `saved` pages exist already: they count towards the limit, and the new ones are numbered after them.
    """
    room = MAX_PAGES - saved
    too_many = Problem("too_many_new", room=room) if saved else Problem("too_many_pages")
    if request.content_type != "multipart/form-data":
        raise Problem("bad_request")
    files, texts = [], []
    try:
        async for part in await request.multipart():
            if part.name == "page":
                if len(files) == room:
                    raise too_many
                files.append(await read_limited(part, MAX_FILE_BYTES, "file_too_big", saved + len(files) + 1))
            elif part.name == "text":
                if len(texts) == room:
                    raise too_many
                raw = await read_limited(part, MAX_TEXT_CHARACTERS * 4, "text_too_long", saved + len(texts) + 1)
                texts.append(raw.decode("utf-8"))
            else:
                raise Problem("bad_request")
    except (ValueError, AssertionError) as error:  # aiohttp's answers to a malformed form; also bad UTF-8
        raise Problem("bad_request") from error
    if not files:
        raise Problem("no_pages")
    if len(files) != len(texts):
        raise Problem("bad_request")
    return files, [check_text(text, number) for number, text in enumerate(texts, start=saved + 1)]


async def read_limited(part, limit: int, code: str, page: int) -> bytes:
    """Read one form field, stopping as soon as it is larger than allowed."""
    data = bytearray()
    while chunk := await part.read_chunk(256 * 1024):
        data += chunk
        if len(data) > limit:
            raise Problem(code, 413, page)
    return bytes(data)


def check_text(text: str, page: int) -> str:
    """Return the page's text with tidy line breaks, or say what is wrong with it.

    An empty text is fine: the page is then read by the app itself.
    """
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    if not text:
        return ""
    if len(text) > MAX_TEXT_CHARACTERS:
        raise Problem("text_too_long", page=page)
    if not re.search(r"[\u0621-\u064a]", text):
        raise Problem("no_arabic", page=page)
    return text


def decode_page(data: bytes, page: int) -> np.ndarray:
    """Turn an uploaded file into a greyscale picture, the right way up."""
    if not data:
        raise Problem("empty_file", page=page)
    try:
        with warnings.catch_warnings():
            # Pillow only warns about very large pictures; the size is checked below, before decoding.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            picture = Image.open(io.BytesIO(data), formats=FORMATS)
    except Image.DecompressionBombError as error:
        raise Problem("picture_too_large", page=page) from error
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as error:
        raise Problem("not_a_picture", page=page) from error
    if picture.width * picture.height > MAX_PIXELS:
        raise Problem("picture_too_large", page=page)
    if max(picture.size) < MIN_LONG_SIDE:
        raise Problem("picture_too_small", page=page)
    try:
        picture.load()
        picture = ImageOps.exif_transpose(picture)
    except (OSError, ValueError, SyntaxError, EOFError) as error:
        raise Problem("damaged_picture", page=page) from error
    return np.asarray(on_white(to_8_bits(picture)).convert("L"))


def to_8_bits(picture: Image.Image) -> Image.Image:
    """Scale the 16-bit greyscale of some scanners. Pillow would clip it, which turns ink white."""
    if not picture.mode.startswith("I"):
        return picture
    return Image.fromarray((np.asarray(picture).clip(0, 65535) / 257).astype(np.uint8))


def on_white(picture: Image.Image) -> Image.Image:
    """Put a transparent picture on white paper; otherwise its background would turn black."""
    if "A" not in picture.getbands() and "transparency" not in picture.info:
        return picture
    picture = picture.convert("RGBA")
    paper = Image.new("RGBA", picture.size, "white")
    return Image.alpha_composite(paper, picture)
