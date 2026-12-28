"""An arbitrary phone-scanned page (not from KHATT): find lines, place the text, draw new text.

usage: photo_demo.py PAGE OUT.png [--check]
"""
import sys
import time

import cv2
import numpy as np

import page
from demo import FONT, label
from extract import extract_page
from hand import Hand
from recogniser import SmallHTR, break_into_lines, edit_distance
from shaping import clean

# Crop box (top, bottom, left, right) and the text as typed by a user, without line breaks.
PAGES = {
    12: ((690, 2760, 300, 2340),
         "التغيير المناخي يشير إلى التحولات طويلة الأمد في أنماط الطقس ودرجات الحرارة على كوكب الأرض، والتي تسببها "
         "عوامل طبيعية وبشرية مثل انبعاثات الغازات الدفيئة . ارتفاع درجات الحرارة العالمية هو أحد أبرز آثار التغيير "
         "المناخي، حيث يؤدي إلى ذوبان الجليد القطبي وارتفاع مستويات سطح البحر، مما يهدد المدن الساحلية والجزر."),
    8: ((590, 1560, 380, 1960),
        "في مرحلة التنفيذ يتم تحويل التصاميم إلى شيفرة برمجية باستخدام لغات البرمجة المناسبة يعتمد المهندسون على أفضل "
        "الممارسات البرمجية مثل الفصل بين المهام واعاده استخدام الأكواد لتحقيق كود نظيف يسهل قراءته وصيانته على المدى الطويل"),
}
NEW_TEXT = ("السلام عليكم، كيف حالك اليوم؟ سأكتب لك رسالة قصيرة بخط يدي: وصلنا إلى القاهرة صباح الخميس، "
            "وكان الجو جميلا جدا. لا تنس أن تشتري خبزا وحليبا، واتصل بي الساعة 5 مساء على الرقم 0123456789.")

if __name__ == "__main__":
    number, out = int(sys.argv[1]), sys.argv[2]
    (top, bottom, left, right), text = PAGES[number]
    gray = cv2.imread(f"data/sedra/{number}.png", cv2.IMREAD_GRAYSCALE)[top:bottom, left:right]
    reader = SmallHTR()
    start = time.time()
    ink, _ = page.ink_map(gray)
    inks = [page.crop(l)[0] for l in page.split_lines(page.deskew(ink))]
    draft = [reader.read(l) for l in inks]
    lines_text = break_into_lines(reader, inks, clean(text))
    for a, b in zip(lines_text, draft):
        print(f"{a}  ||  {b}")
    joined = clean(text).replace(" ", "")
    print("draft CER", round(edit_distance("".join(draft).replace(" ", ""), joined) / len(joined), 3), "lines", len(inks))
    hand = Hand(FONT)
    lines, stroke = extract_page(gray, lines_text, reader, hand.font)
    hand.add_page(lines, stroke)
    hand.finish()
    if "--check" in sys.argv:
        hand.self_check(reader)
    print("setup", round(time.time() - start, 1), "groups", sum(g.ok for l in lines for g in l.groups), "of", sum(len(l.groups) for l in lines))
    if "--check" in sys.argv:
        checks = hand.check_text(reader, NEW_TEXT)
        print("words fine at once", sum(n == 1 for _, n in checks), "doubtful at the end", sum(not ok for ok, _ in checks), "of", len(checks))
    drawn = hand.draw_lines(NEW_TEXT, gray.shape[1], gray.shape[0] / len(inks))
    print("font letters", len(hand.font_letters), "of", hand.letters_drawn, "".join(l.text for l in hand.font_letters))
    result = np.clip(252 - (252 - page.ink_darkness(gray, ink)) * drawn, 0, 255).astype(np.uint8)
    cv2.imwrite(out, np.vstack([label(gray, "REAL PAGE (arbitrary text, phone scan)"), label(result, "GENERATED new sentences")]))
