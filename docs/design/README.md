# V1: a new design for Murmurink

Status: **A, Sheet** was chosen, built and is live. After the first use some of it changed: see "V2". Where the rest of this file, or the
mock-up, says something else, V2 is right. B and C stay here for comparison only.

## V2: after the first use

| What the user said | What changed |
|---|---|
| The paper should be wider | The sheet fills the window up to 1560 px, with 24 px beside it. Inner margins of 7.5% keep the lines from getting too long. |
| The writing controls can go to the top, also on a phone | Undo, Redo, Line, Paragraph and Title stand at the top on every screen. |
| The language settings are confusing | See "Two languages" below. |
| The empty page says things twice | One short sentence in the handwriting: "Speak or type here." |
| The background does not look good | A warm light grey instead of dark green. |
| "Rename or delete" should say manage | "Manage my handwritings". |

- **Below the sheet** stand the message, the speak button in the middle, and Copy, Save picture and Clear, which appear with the first text. An
  empty page has only the button there. The message beside the button needs no row of its own, so the sheet is higher too. Up to 1180 px wide it has one.
- **Phone:** one row of 48 px at the top with the name and the writing tools; below, Copy, the speak button and More. The sheet gets 79% of the
  height at 375 x 720 (78% before). A second row at the top was tried and dropped: it cost half a line of text.
- **Two languages:** the button says "I speak" above the language, and its menu "Language you speak" has nothing but languages. The new menu "Settings"
  has harakat, corrections, my own words and "App language". Harakat is always there, not only while Arabic is chosen, so nothing comes and goes.
  The login page and the device test say "Change to العربية".
- **Paper** stays a menu of its own: it is about the look, and one long menu would be harder to read.
- **Colours:** desk `#e4e2de`, sheet `#fefefd`, text `#22252a`. Yellow `#f5b92e` with a dark edge is only for the speak button; red for stop and
  delete; green `#14664f` for what is chosen. Four desks were compared on the real page: a lighter one (`#efeeeb`) hardly parted from the sheet, a cool one
  (`#e2e5e6`) looked like an office program, a darker stone (`#cdc9c2`) was heavy and nearly beige.
- **Other words:** "Paper colour" and "Ink colour" instead of "Colour" and "Ink"; ink "Normal" instead of "As written".

Open a file in a browser; the small box at the top changes state and language. The address also takes them:
`a-sheet.html#state=finished&lang=ar&say=ur` (`lang` is the interface, `say` the spoken language).

| File | Shows |
|---|---|
| `a-sheet.html` | A, all states, and the language downloads of the later offline version (`later-…`) |
| `b-margin.html`, `c-line.html` | B and C: empty, speaking, finished |

The ink in the mock-ups is sample ink from free fonts. No page photo and no learned handwriting was opened or used.

## Brief

**Who:** a person who speaks Arabic, English or Urdu and wants to see it in handwriting; on a laptop or a phone.
**Main job:** press, speak, see it written. Then correct a word, and copy it or save a picture.

| Moment | What matters | What may wait |
|---|---|---|
| Empty | Where to press, which language is on | Everything that needs text |
| Speaking | The newest words, Stop, the language, new line | Handwriting, paper, copy |
| Just finished | Copy, picture, "click a word to correct it" | Settings |
| Editing | The word, undo, a suggestion next to the word | Everything else |
| Handwriting | Seeing the styles, one clear next step | The page behind it |

**What was wrong:** the page fills any window, so it looks like a table and not like paper. The strip on the right is copied from Arabic
exercise paper and has no use here. About ten controls of the same weight stand in four corners. "Speech" and "Page" do not say what is in them.

**How often each control is needed** (my judgement, there are no usage numbers):
1. Speak and Stop. 2. Language, new line, undo. 3. Copy, picture, paragraph, title. 4. Handwriting, harakat, clear, redo.
5. Paper, corrections, own words. 6. Adding, renaming, deleting a handwriting; language of the interface.

## Everything the interface can do today, and its place in A

| Function | Place in A |
|---|---|
| Speak, stop; states: opening the microphone, listening, finishing; the loudness ring | Large button in the dock, under the sheet |
| Spoken language | Second half of the same button, also while speaking |
| Harakat on/off (Arabic), corrections on/off, my own words (add, delete, undo, heard as) | Menu of the language button |
| New line, new paragraph, title (can be on or off) | Dock, start side |
| Undo, redo, also Ctrl+Z and Ctrl+Y | Dock, start side; phone: top row |
| Copy text, save picture, clear with Undo | Dock, end side, only when there is text; phone: Copy in the top row, the rest under More |
| Typing, selecting, correcting anywhere, also while speaking; lighter words that may still change | On the sheet, as now |
| Correction made (tint, thin line, "X is now Y", Undo), suggestion (dots, Yes / No), words removed (small mark), Put back | On the sheet, as now, with new colours |
| "Remember X?" after respelling a word | Message line |
| Handwriting: choose | "Handwriting" at the top, with a sample of each |
| Add: photos (1 to 5), what the page says (Murmurink reads it / suggested text / own text), text to copy, progress, cancel, preview, name, other photos | Same menu, then a window |
| Rename, delete with a question | Same menu, "Rename or delete" |
| Writing size, line spacing, lined or plain, background, ink colour | "Paper" at the top, shown as pictures |
| Interface in Arabic or English | Top, written in the other language; phone: under More |
| Messages and errors: microphone blocked, missing, in use or lost; nothing heard; too quiet; Murmurink not running; slow computer; not stored; copy or picture failed; bad photos | A row of its own under the sheet, on every screen. Only a long problem grows, up over the end of the sheet |
| Text kept after closing; choices remembered; what the server cannot do is not shown | As now |
| Account menu, people, passwords, login page (switched off) | "Account" at the end of the top row, only when switched on. The login page is not redesigned |

**Dropped or hidden**
- The red margin line and its strip: dropped. Both sides now have the same margin.
- "Standard font" as a choice: replaced by the ready-made styles. It stays as the hidden fallback when ink is late.
- Handwriting, Paper and the interface language disappear while somebody speaks. They were only greyed out before.
- Copy, picture and clear disappear while the page is empty.
- Harakat is only shown when the language is Arabic.

## Three directions

**A, Sheet.** One sheet of paper lies on a dark green desk, and everything you do with it is in one row under it.
- Page: a real sheet, as wide as 1.41 times its height, so never a table. Equal margins, thin lines that end at the margins.
- Colour: green desk `#1d4b40`, white paper, one yellow button `#f5bd3d` that turns red while listening. Type: the system font; the name is ink.
- Controls: under the sheet what you do (edit, speak, take away), above it how it looks (handwriting, paper).

**B, Margin.** The whole window is an exercise-book page, and the margin gets a reason: all controls stand in it.
- Page: white, lines from edge to edge, a double red margin line on the side where the writing starts. Ballpoint blue and red.
- Controls: one list in the margin, speaking at the top, settings at the bottom. Phone: the margin moves to the bottom.
- Weak: on a wide window the lines of text are far too long, and it keeps the strip the user asked about.

**C, One line.** No paper: large ink on yellow, and the newest line always stands at the same height above a line that moves with the voice.
- Page: the whole window `#ffd84a`, 52 px writing, no ruled lines. Black bar across the bottom; its middle is the button.
- Weak: a strong colour for long texts, few words on the screen, and it does not look like the picture that is saved. Real ink would need recolouring.

## Recommendation: A

It answers each complaint: it looks like paper at every window size, the strip is gone, the controls have two places instead of four corners, and one
button is clearly the main one. It also needs the least change under the surface: the sheet still scrolls inside, so editing, scrolling
and "nothing moves while you speak" can stay as they are. B is the better page for a narrow window only; C is the most striking and the least useful.

What I changed after looking at my own pictures:
1. The dock was not in the middle of the sheet and its words were too long. Shorter words, same edges as the sheet.
2. The writing floated above the lines. The lines are now measured from the letters, for every style.
3. The message and its Undo button touched the Stop button. More room.
4. In English the handwriting menu began with things that only work for Arabic. The styles that can be used now come first.
5. Between 560 and 1100 px the dock ran out of the window. It gets smaller there, and up to 820 px it is the phone layout.
6. The add window showed English pages, but Murmurink learns Arabic only. Now it says so and shows Arabic.
7. A title stood between two lines. It now stands on one.
8. The button was not in the middle in English, and moved with its text. It now has one size and one place in all states and languages.
9. On a phone the message covered the last lines of the text. It now has its own row under the sheet.
10. "Rename or delete" was offered without any saved handwriting. It now appears with the first one.

## Languages

- The language button opens a short list: the languages used last first, each in its own script. Switching takes two taps, also while speaking.
- With more than about six languages the list ends with "More languages": all of them, with a search field, name in own script and in the interface language.
- Later, offline: a language that is not on the device shows its size. Choosing it asks first, says which other languages use the same file, then shows
  progress with Cancel. A failed download offers "Try again". "Remove downloads" lists files, not languages, because some languages share one.
  The sizes in the mock-up are examples.
- If Murmurink later changes the language by itself, the button already shows the current one at all times.
- First download of the app: the message line. Backup file: two more rows in the handwriting menu, "Save a backup" and "Open a backup".

## Ready-made styles

Judged by eye in a specimen. The files were downloaded from the `google/fonts` repository on GitHub. Each licence was then confirmed in the
font's own source project. No chosen font reserves its own name. The app uses smaller WOFF2 copies without the letters Murmurink does not need:
together 404 KB, each loaded only when it is used.

| Language | Name in Murmurink | Font, version | TTF, WOFF2 | Licence, source project |
|---|---|---|---|---|
| English | Quick (first choice) | Caveat 2.000 | 404, 52 KB | OFL 1.1, github.com/googlefonts/caveat |
| English | Joined | Homemade Apple | 110, 48 KB | Apache 2.0, github.com/googlefonts/homemadeapple |
| English | Print | Mynerve 1.000 | 279, 53 KB | OFL 1.1, github.com/googlefonts/MyNerve |
| Arabic, Urdu | Naskh (first choice for Arabic) | Amiri 1.002 | 431, 82 KB | OFL 1.1, github.com/aliftype/amiri |
| Arabic | Ruqaa | Aref Ruqaa 1.003 | 111, 42 KB | OFL 1.1, github.com/aliftype/aref-ruqaa |
| Urdu | Nastaliq (first choice) | Noto Nastaliq Urdu 3.009 | 690, 126 KB | OFL 1.1, github.com/notofonts/nastaliq |

- Checked in the font files: Amiri and Noto Nastaliq have all Arabic letters, all nine harakat and all Urdu letters. Aref Ruqaa lacks ۂ and ۃ and its
  Urdu looks uneven, so it is offered for Arabic only.
- The WOFF2 copies draw the same as the originals: no difference in 10,162 to 20,498 test texts for each font (every letter, joining and mark).
- Homemade Apple lacks some letters of other languages, such as ğ, ş and č; those appear in the normal font.
- Not chosen: La Belle Aurore (its source project with a licence was not found), Gulzar (larger file, and a hamza with harakat was drawn wrongly in the specimen), Dancing Script (a wedding card, not a hand), Kalam and Patrick Hand
  (look like fonts), Cedarville (hard to read), Playwrite (a school model, not a person).
- Aref Ruqaa reserves the name "EURM10" for a part of it.
- The choice is remembered per script group: Arabic, Urdu, English. Switching the language brings back the style chosen for it.
- With English and a learned hand the menu says: "Murmurink learns Arabic letters only. This language is written in the style chosen above."
- Nastaliq needs more height: 80 px between lines instead of 58 (phone 66 instead of 48). The height changes once, when the style or language is chosen,
  before the first word, never when a word arrives. A page with any Nastaliq on it keeps the larger height.

## Distance between the lines

Measured with real drawn ink with all harakat, 40 lines for each of six writers from the public test material, writing size 72 px.
- Five present-day hands: no mark touches the line above at 58 px. At 50 px about one line in five has a touch.
- One historical hand with very long strokes touches 3.7 times per line at 58 px, and still 0.8 times at the 72 px of the old design.
- So normal is 59 px (0.82 of the writing size), tight 52 px, wide 72 px. A hand with very long strokes needs "wide".

## Measured checks of the mock-ups (Firefox)

508 screens: A in 20 states, B and C in 3, each in English and Arabic, at 1920x990, 2560x1300, 1366x640, 1024x768, 700x800, 561x900, 375x720, 320x568, 720x360, 640x360.

| Check | A | B | C |
|---|---|---|---|
| Lowest text contrast (AA wants 4.5, large text 3) | 4.86 | 4.58 | 5.5 |
| Buttons smaller than 44 x 44 px | 0 | 0 | 0 |
| Page wider or higher than the window, cut labels | 0 | list scrolls at 1366x640 | 0 |

- Left out of the contrast check: switched-off Undo and Redo, and the pale part of the learning picture (decoration; the percentage is text).
- A: every control on the main desktop screen shows a 3 px outline with the Tab key, in reading order. No animation runs with "reduced motion".
- No page asks the network for anything.
- Not checked: a real phone, a screen reader, Safari and Chrome, harakat on Nastaliq lines, an open keyboard on the phone,
  cream, grey and dark paper on the green desk. Arabic and Urdu texts were not read by a native speaker.

V2 as built was checked in the same way: 238 screens, lowest text contrast 4.51 (grey text on a button under the pointer), edges of buttons at least 3.1,
no button under 44 px, nothing cut or too wide.

## Build plan

The order of the build; the tests must pass after each step.

1. **Sheet and colours** (`style.css`, `page-picture.js`, `icon.svg`). Desk, sheet size, equal margins, no margin line, lines only between the margins, 58 px between lines.
   "Save picture" gets the same margins and lines.
2. **Dock and top row** (`index.html`, `style.css`, `app.js`, `phone.js`, `strings.js`). The phone layout starts at 820 px; the number stands in `style.css` and `phone.js`.
3. **Language button** (`speech-options.js`, `app.js`, `index.html`, `strings.js`). The menu `#speech-menu` moves to it. Changing the language while speaking ends the running
   recording and starts a new one at once, because the language is part of the start message; words between the two must not be lost.
   Only today's languages; no download states.
4. **Paper menu** (`look.js`, `choices.js`): the same choices, shown as pictures.
5. **Handwriting menu and ready-made styles** (new `styles.js`, `handwritings.js`, `app.js`, `word.js`, `paper.js`, `page-picture.js`, new folder `web/fonts/` with the licence texts).
   - A style is a web font for the words of one script. A word with learned ink keeps its picture. Fonts come from our own server.
   - Text never waits for a font. A tiny font of our own with only a space comes first in every list and decides the height of a line, so a font that comes late moves no line.
   - Editing: the cursor is measured in the real letters, so it works for fonts; `.measuring` must use the same font. Joined letters need a test.
   - Picture: `drawOn` already draws words from their computed font; the words on the page have loaded them by then.
   - `paper.pitch()` reads the line height from the page, so lines and cursor follow. The line height is set by the style, not by the words.
6. **Windows and messages** (`style.css`, `index.html`, `fix-bubble.js`, `offer.js`): add, learning, preview, manage, own words, suggestion, errors.
7. README, `docs/DEPENDENCIES.md` (fonts and licences), pictures at all sizes in both languages.

**Stays as it is:** all ids (`#speak`, `#sheet`, `#writing`, `#message`, `#offer`, `#undo`, `#undo-edit`, `#redo-edit`, `#new-line`, `#new-paragraph`, `#make-title`, `#copy`,
`#save-picture`, `#clear`, `#add`, `#manage`, `#open-more`, `#more`, `#language`, `#speech-menu`, `#page-menu`, the dialogs), `data-state` on the button, the names and
values of the radio buttons, full names for screen readers, the scrolling inside `#sheet`, stored settings, everything about accounts, and all server messages.

**Tests to change**
- `#handwriting` is a drop-down list today; about 14 places use `select_option`. It becomes radio buttons, with one helper in `browser_tools.py` for all tests.
- `test_page.py`, `test_editing.py`, `test_safety.py`, `test_slow_ink.py`, `test_corrections.py`: use that helper; "Standard font" becomes a style name.
- `test_page_look.py`: margin line and distances; Paper is hidden and not greyed out while speaking. `test_speech_options.py`: the menu's new button, harakat only with Arabic.
- `test_phone.py`: new places, 820 px, and the sheet's share of the height. `test_layout.py`: line heights.

**Tests to add:** proportions and equal margins from 320 to 2560 px; language changed while speaking loses no word; style remembered per language; Nastaliq: lines do
not move while words arrive, also in the saved picture; cursor in each style; a font that cannot be loaded; contrast and 44 px targets in all states.
