# E1, English part: learning an English handwriting (Python, stage 1)

(`E1.md` is about the editor and has nothing to do with this.) Status: **built and tested in Python and on the page. Not in the browser engine or
on Android.** Why these parts were chosen: docs/research/english-handwriting.md.

## How
`murmurink/handwriting/english/`: page to lines and words (`pages`, `words`), reader (`reader`, 6.1 MB), cutting (`cutting`), samples kept in the mirror
(`samples`), drawing (`drawing`), checks (`learning`), saved form (`profile`). Page cleaning, line finding, joining and variation are Murmurink's own, unchanged.
- **Doubtful samples:** every piece is read alone. Runs of letters that look like something else are dropped; single letters cost more. Then trial
  words are read back. The next sample is used, then the base font.
- **Direction of the page:** a page on its side can give clear letters, so it must also give known words.
- **Ink that is not the letter's own:** a letter much higher, deeper or wider than its kind, one far off the writing line, one half as wide as
  usual (its neighbour has the rest) and one beside a comma without ink are left out, with every run that contains them.
- **Dots:** many writers leave out some dots of i and j (w0087 about half). If a quarter or more have one, samples without it cost more.
- **Dirt:** lone specks and faint scraps go. One speck at the foot of a page had made its last line unreadable.

## Results
Nine writers of CSAFE, three scanned pages each, text not given. Two readers without a part in learning read new text.
| | First trial, full reader | Now, 6.1 MB reader |
|---|---|---|
| Right writer first | 9 of 9 | 9 of 9 |
| Likeness distance, own / others (median) | 0.087 / 0.495 | 0.093 / 0.533 |
| The same, text given | 0.071 / 0.490 | 0.076 / 0.488 |
| Letters misread by PP-OCRv5, median (mean) | 5.3% | 2.6% (3.5%) |
| Text given | 5.8% | 1.9% (6.2%) |
| Letters used / wrong names, 18 real pages | 81% / 5.4% | 81% / 4.2% |

The trial's misreading was measured with a shorter text, so that row is not a strict comparison. On two texts of the app's check, mean of all nine:
4.0% of letters by PP-OCRv5 and 2.1% by PP-OCRv6 medium without the text, 5.6% and 2.1% with it.

| Made photo, 12 megapixels, 2 threads | |
|---|---|
| One page | 32 s, 228 MB at most, progress at least every 2.3 s |
| Three pages | 76 s, 280 MB, 2.7 s |
| Straight, 5 degrees tilted, on its side, upside down, ruled | each 99% of letters used, 0.0% wrong names |
| Drawing a word, with PNG | median 2.9 ms, 95% 4.4 ms, longest 7.0 ms |
| Arabic page refused | 4 to 8 s, `unreadable_page` |
| Empty paper | under 1 s, `blank_page` |
| Blurred made picture without writing | 18 to 30 s, `not_handwriting`; the time is in the shared page cleaning, so Arabic has it too |

## Weak
- Somebody who writes small letters as capitals (w0345): 12.8% misread, and 37.5% when the text is given. The hand is not worse then, but nearer to the
  page (0.134 against 0.188): more of it is their own small capitals, which the judge reads as capitals. It also gives up a whole line in which one
  letter is very tall. Word by word and without regard to capitals the two are alike: 5.5% and 7.5% by PP-OCRv5, 6.9% and 5.4% by PP-OCRv6 medium.
- Joined hands still show faults: a tick after a letter (the g of w0080), a wide gap (`c ould`), and letters of the base font between joined ones when a letter is missing.
- **Not tested:** real phone photos of real people.

## Wrong language, text not given
Five English, five Urdu (with photo effects) and eleven Arabic pages of public sets:
| Page | Chosen Arabic | Chosen English | Chosen Urdu |
|---|---|---|---|
| Arabic | - | all refused | all refused |
| English | all refused | - | all refused |
| Urdu | **not refused**: the reader for Arabic is as sure of its letters as on Arabic pages | all refused | - |

## Page and server
See "Handwritings for more than one language" in docs/ARCHITECTURE.md. Without the English reader installed, English is not offered.
A backup of an English hand is refused by the browser engine (`bad_backup`), which cannot draw it yet; so the app without a server offers Arabic only.

## Urdu beside it
Merged with the Urdu ticket: both are learned, drawn and chosen on the page with the server. An English page under Arabic took 70 to 410 s of processor time
until it was refused; now 11 to 18 s, because the reader for Arabic sees mostly Latin letters in it. Not in the browser engine or on Android.
