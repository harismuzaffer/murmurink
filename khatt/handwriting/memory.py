"""Giving memory back to the system. Learning needs a lot of it for a short time, on a server that others share."""
import ctypes

BLOCK = 4 * 2 ** 20  # bytes; a phone photo as numbers takes 6 to 23 MB
MMAP_THRESHOLD = -3  # M_MMAP_THRESHOLD in malloc.h

LIBC = ctypes.CDLL(None)
HAS_GLIBC = hasattr(LIBC, "malloc_trim")  # other systems have no such calls, and just keep more memory


def return_large_blocks() -> None:
    """From now on, freed pictures go back to the system at once. Otherwise freed blocks this large are soon kept."""
    if HAS_GLIBC:
        LIBC.mallopt(MMAP_THRESHOLD, BLOCK)


def give_back() -> None:
    """Return what was freed in between smaller blocks that are still in use."""
    if HAS_GLIBC:
        LIBC.malloc_trim(0)
