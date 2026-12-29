//! Facts about Arabic writing: khatt/handwriting/letters.py once more. Texts that the user typed are cleaned by the
//! page itself (web/engine/learning/text.js); here only what the reader reads must be.

const NON_JOINING: &str = "اأإآٱدذرزوؤةىء";
const ALEFS: &str = "اأإآٱ";
const ARABIC: &str = "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيٱ";
const LETTERS_IN_EVERY_FORM: &str = "ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئ";
const MIRRORED: [(char, char); 5] = [('(', ')'), ('[', ']'), ('{', '}'), ('«', '»'), ('<', '>')];

#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub enum Kind { One, Two, Three, Hamza, Madda }

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Side { Above, Below }

/// One drawn letter. Lam-alef is one letter, because its strokes cannot be cut apart.
#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub struct Letter {
    pub first: char,
    pub alef: Option<char>, // of a lam-alef
    pub joined_right: bool, // connected to the letter before it
    pub joined_left: bool, // connected to the letter after it
}

impl Letter {
    pub fn text(&self) -> String {
        self.characters().collect()
    }

    pub fn characters(&self) -> impl Iterator<Item = char> {
        [Some(self.first), self.alef].into_iter().flatten()
    }

    /// Number of characters.
    pub fn len(&self) -> usize {
        1 + self.alef.is_some() as usize
    }

    pub fn is(&self, some: &str) -> bool {
        self.alef.is_none() && some.contains(self.first)
    }

    /// The letter that stands for all those with the same body in this form.
    pub fn family(&self) -> Letter {
        let same = |first| Letter { first, ..*self };
        if self.alef.is_some() {
            return Letter { alef: Some('ا'), ..*self };
        }
        match (self.first, self.joined_left) {
            ('ن' | 'ي' | 'ئ', true) => same('ب'), // at the start and in the middle only
            ('ق', true) => same('ف'),
            ('ي' | 'ئ', false) => same('ى'), // at the end and alone only
            ('ة', false) => same('ه'),
            ('ت' | 'ث', _) => same('ب'),
            ('ح' | 'خ', _) => same('ج'),
            ('ذ', _) => same('د'),
            ('ز', _) => same('ر'),
            ('ش', _) => same('س'),
            ('ض', _) => same('ص'),
            ('ظ', _) => same('ط'),
            ('غ', _) => same('ع'),
            ('أ' | 'إ' | 'آ' | 'ٱ', _) => same('ا'),
            ('ؤ', _) => same('و'),
            _ => *self,
        }
    }

    /// Side and kind of the dots or hamza, if the letter has any.
    pub fn mark(&self) -> Option<(Side, Kind)> {
        use {Kind::*, Side::*};
        Some(match self.alef.unwrap_or(self.first) {
            'ب' | 'ج' => (Below, One),
            'ن' | 'خ' | 'ذ' | 'ز' | 'ض' | 'ظ' | 'غ' | 'ف' => (Above, One),
            'ت' | 'ق' | 'ة' => (Above, Two),
            'ي' => (Below, Two),
            'ث' | 'ش' => (Above, Three),
            'أ' | 'ؤ' | 'ئ' => (Above, Hamza),
            'إ' => (Below, Hamza),
            'آ' => (Above, Madda),
            _ => return None,
        })
    }

    pub fn is_arabic(&self) -> bool {
        ARABIC.contains(self.first)
    }

    /// An opening bracket is the right-hand one in Arabic, so its shape is mirrored.
    pub fn mirrored(&self) -> Letter {
        Letter { first: mirrored(self.first), ..*self }
    }
}

fn mirrored(c: char) -> char {
    MIRRORED.iter().find_map(|&(a, b)| if c == a { Some(b) } else if c == b { Some(a) } else { None }).unwrap_or(c)
}

/// Split a word into its connected groups of letters.
pub fn split_groups(word: &[char]) -> Vec<Vec<Letter>> {
    let mut tokens: Vec<(char, Option<char>)> = Vec::new();
    for &c in word {
        match tokens.last_mut() {
            Some((first, alef)) if *first == 'ل' && alef.is_none() && ALEFS.contains(c) => *alef = Some(c),
            _ => tokens.push((c, None)),
        }
    }
    let (mut groups, mut group) = (Vec::new(), Vec::new());
    for token in tokens {
        let alone = !ARABIC.contains(token.0) || token.0 == 'ء';
        if alone && !group.is_empty() {
            groups.push(std::mem::take(&mut group));
        }
        group.push(token);
        if alone || NON_JOINING.contains(token.1.unwrap_or(token.0)) {
            groups.push(std::mem::take(&mut group));
        }
    }
    if !group.is_empty() {
        groups.push(group);
    }
    groups.iter().map(|group| {
        group.iter().enumerate().map(|(k, &(first, alef))| {
            Letter { first, alef, joined_right: k > 0, joined_left: k + 1 < group.len() }
        }).collect()
    }).collect()
}

/// Position in the text of each character, from the right edge of the word to the left. Numbers and Latin words run
/// left to right inside Arabic text, so their order is reversed.
pub fn order_on_paper(word: &[char]) -> Vec<usize> {
    let mut order = Vec::new();
    let mut i = 0;
    while i < word.len() {
        let mut j = i + 1;
        if runs_left_to_right(word[i]) {
            while j < word.len() && (runs_left_to_right(word[j]) || inside_number(word, j)) {
                j += 1;
            }
        }
        order.extend((i..j).rev());
        i = j;
    }
    order
}

/// Characters of a word in the order they are placed, right to left.
pub fn as_drawn(word: &[char]) -> Vec<char> {
    order_on_paper(word).into_iter().map(|i| mirrored(word[i])).collect()
}

pub fn runs_left_to_right(c: char) -> bool {
    let from_the_right = matches!(c as u32, 0x590..=0x8ff | 0xfb1d..=0xfdff | 0xfe70..=0xfeff | 0x10800..=0x10fff | 0x1e800..=0x1efff);
    is_digit(c) || is_letter(c) && !from_the_right
}

/// A decimal point or a colon between two digits belongs to the number.
fn inside_number(word: &[char], i: usize) -> bool {
    ".,:/٫٬".contains(word[i]) && is_digit(word[i - 1]) && word.get(i + 1).is_some_and(|&c| is_digit(c))
}

pub fn is_digit(c: char) -> bool {
    matches!(c, '0'..='9' | '٠'..='٩' | '۰'..='۹')
}

pub fn is_letter(c: char) -> bool {
    c.is_alphabetic() && !is_mark(c)
}

/// Letters and all kinds of numbers.
pub fn is_letter_or_number(c: char) -> bool {
    is_letter(c) || c.is_numeric()
}

/// Harakat and other signs that sit on a letter: those that the reader knows, and their neighbours in Unicode.
pub fn is_mark(c: char) -> bool {
    matches!(c as u32, 0x300..=0x36f | 0x610..=0x61a | 0x64b..=0x65f | 0x670 | 0x6d6..=0x6dc | 0x6df..=0x6e4
        | 0x6e7..=0x6e8 | 0x6ea..=0x6ed)
}

const COMPOSED: [(char, char, char); 7] = [
    ('ا', '\u{655}', 'إ'), ('ا', '\u{653}', 'آ'), ('ا', '\u{654}', 'أ'), ('و', '\u{654}', 'ؤ'), ('ي', '\u{654}', 'ئ'),
    ('ہ', '\u{654}', 'ۂ'), ('ے', '\u{654}', 'ۓ')];

/// Drop vowel signs and tatweel, which are not drawn, and unfold ligature characters: what `clean` does in Python, for
/// the characters that the reader knows. A hamza that was read as a sign of its own joins its letter.
pub fn clean(text: &str) -> String {
    let (mut out, mut open) = (String::new(), None);
    let mut signs: Vec<char> = Vec::new();
    let mut end = |open: &mut Option<char>, signs: &mut Vec<char>| {
        let Some(mut letter) = open.take() else { return signs.clear() };
        if let Some(&(base, sign, _)) = COMPOSED.iter().find(|c| c.2 == letter) {
            letter = base;
            signs.insert(0, sign);
        }
        signs.sort_by_key(|&sign| rank(sign));
        let mut before = 0;
        for &sign in signs.iter() {
            match COMPOSED.iter().find(|c| (c.0, c.1) == (letter, sign)) {
                Some(&(_, _, whole)) if before < rank(sign) => letter = whole,
                _ => before = rank(sign),
            }
        }
        signs.clear();
        out.push(match letter { 'ی' => 'ي', 'ک' => 'ك', other => other });
    };
    for c in text.chars().flat_map(|c| unfold(c).chars().chain(unfold(c).is_empty().then_some(c)).collect::<Vec<_>>()) {
        if is_mark(c) {
            signs.push(c);
        } else {
            end(&mut open, &mut signs);
            open = Some(c);
        }
    }
    end(&mut open, &mut signs);
    out.retain(|c| c != 'ـ' && c != '\u{200e}');
    out
}

/// The order in which Unicode sorts signs on the same letter; 0 is not used.
fn rank(sign: char) -> u8 {
    match sign as u32 {
        code @ 0x64b..=0x652 => (code - 0x64b) as u8 + 27,
        0x670 => 35,
        0x336 => 1,
        0x655 | 0x656 | 0x65c | 0x65f | 0x6e3 | 0x6ea | 0x6ed => 220,
        _ => 230,
    }
}

/// Characters that stand for others; an empty text means the character itself.
fn unfold(c: char) -> &'static str {
    match c {
        '\u{a0}' | 'ﱣ' => " ",
        'º' => "o",
        '…' => "...",
        'ﭬ' => "ڤ",
        'ﮬ' => "ھ",
        'ﱃ' => "لى",
        'ﱆ' => "مح",
        'ﻬ' => "ه",
        _ => "",
    }
}

/// Every Arabic letter in every joining form.
pub fn every_form() -> Vec<Letter> {
    let mut forms: Vec<Letter> = Vec::new();
    let singles = LETTERS_IN_EVERY_FORM.chars().map(|c| vec![c]);
    for text in singles.chain(["لا", "لأ", "لإ", "لآ"].map(|text| text.chars().collect())) {
        for (before, after) in [(false, false), (true, false), (false, true), (true, true)] {
            let mut word = text.clone();
            if before { word.insert(0, 'ب') }
            if after { word.push('ب') }
            for letter in split_groups(&word).into_iter().flatten() {
                if letter.characters().eq(text.iter().copied()) && !forms.contains(&letter) {
                    forms.push(letter);
                }
            }
        }
    }
    forms
}

/// The words of a text; all kinds of spaces divide them.
pub fn words(text: &str) -> Vec<Vec<char>> {
    text.split_whitespace().map(|word| word.chars().collect()).collect()
}
