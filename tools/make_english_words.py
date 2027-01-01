"""Make murmurink/handwriting/english/words.txt, the words that the reading of an English page is compared with.

    python tools/make_english_words.py 12dicts/International/3of6all.txt

The list 3of6all of 12dicts 6.0.2 (http://wordlist.aspell.net/12dicts/) was compiled by Alan Beale and released into the
public domain by him. It has British and American spellings and all endings, but few names; NAMES has common ones.
"""
import re
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "murmurink" / "handwriting" / "english" / "words.txt"
NAMES = """
Africa Alexander Alice America Amsterdam Andrew Anna Anthony Asia Athens Australia Austria Barbara Belgium Berlin
Boston Brazil Britain Brussels Cairo California Canada Caroline Charles Charlotte Chicago China Chris Christine
Christopher Colombia Daniel David Delhi Denmark Dorothy Dubai Dublin Edward Egypt Elizabeth Emily Emma England Eric
Europe Finland Florida France Frank Fred George Germany Grace Greece Hannah Harry Helen Henry Holland Houston Hungary
India Indonesia Iran Iraq Ireland Isabel Israel Istanbul Italy Jack Jacob James Jane Japan Jennifer Jessica Jim Joe
John Jonathan Jordan Joseph Julia Karachi Kate Katherine Kenya Kevin Lahore Laura Lebanon Linda London Louis Lucy
Luke Madrid Malaysia Margaret Maria Mark Martha Martin Mary Matthew Melbourne Mexico Michael Michelle Mike Morocco
Moscow Mumbai Netherlands Nicholas Nigeria Norway Oliver Oxford Pakistan Palestine Paris Patricia Patrick Paul Peter
Philip Philippines Poland Portugal Rachel Rebecca Richard Riyadh Robert Rome Russia Ryan Sam Samuel Sarah Scotland
Simon Singapore Sophie Spain Stephen Steven Susan Sweden Switzerland Sydney Syria Texas Thomas Tim Tokyo Tom Toronto
Tunisia Turin Turkey Vienna Vietnam Wales Washington William York Zoe
Ahmed Aisha Ali Fatima Hassan Hussein Ibrahim Khalid Mohammed Muhammad Omar Yusuf
Blvd Dr Esq Jr Mr Mrs Ms Prof Rd Sr St vs etc
"""


def main() -> None:
    """Keep single words, without the marks that the list puts behind some of them."""
    lines = Path(sys.argv[1]).read_text("ascii").splitlines()
    words = {re.sub(r"[^A-Za-z']+$", "", line) for line in lines if " " not in line.strip()}
    # One letter is a word only in these two cases; the list has the names of all letters.
    words = {word for word in words if re.fullmatch(r"[A-Za-z][A-Za-z']+", word)} | {"a", "I"} | set(NAMES.split())
    TARGET.write_text("\n".join(sorted(words)) + "\n", "ascii")
    print(f"{len(words)} words in {TARGET}")


if __name__ == "__main__":
    main()
