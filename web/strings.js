// Every text of the interface, in English and Arabic. {name} is filled in by t().
import { read, write } from "./storage.js";

const STRINGS = {
  en: {
    title: "Khatt",
    otherLanguage: "العربية",
    writing: "Your text",
    hint: "Press the button and speak Arabic. The words appear here while you speak.",
    start: "Start speaking",
    starting: "Opening the microphone…",
    stop: "Stop",
    finishing: "Finishing…",
    listening: "Listening. Lighter words may still change.",
    stillWorking: "Writing your last words. This computer is slow right now.",
    notKept: "The browser could not store your text. Copy it before you close this page.",
    choiceNotKept: "This handwriting is in use, but the browser could not remember the choice.",
    stopped: "Click a word to correct it.",
    tooQuiet: "Khatt cannot hear you. Check that the right microphone is on and not muted.",
    noSpeech: "No speech was heard. Move closer to the microphone and try again.",
    handwriting: "Handwriting",
    standardFont: "Standard font",
    addHandwriting: "Add my handwriting",
    manage: "Manage",
    copy: "Copy text",
    copied: "Text copied.",
    copyFailed: "The browser did not allow copying. Select nothing else and try again.",
    savePicture: "Save picture",
    saveFailed: "The browser could not make the picture. Try again with a shorter text.",
    clear: "Clear",
    cleared: "Page cleared.",
    undo: "Undo",
    close: "Close",
    addTitle: "Add my handwriting",
    photoHelp: "Choose a photo of any Arabic page you have written. Khatt reads it and learns your letters. Lay the page flat in good light and let it fill the picture. Two pages come closer to your hand than one.",
    noPage: "No written page yet?",
    writeHelp: "Copy this text by hand with a dark pen on plain white paper, then add a photo of it. It contains every form of every letter. Your lines may break anywhere.",
    fromPhoto: "Whatever is written on it (Khatt reads it)",
    suggestedText: "The suggested text",
    choosePhotos: "Choose photos",
    pageNumber: "Page {number}",
    pageSays: "This page says",
    ownText: "Something else",
    ownTextLabel: "Type exactly what the page says, from start to end",
    removePage: "Remove",
    cannotPreview: "This picture cannot be shown",
    learn: "Learn my handwriting",
    cancel: "Cancel",
    learning: "Learning your handwriting. This takes about a minute and keeps the computer busy.",
    uploading: "Reading your pictures…",
    previewTitle: "This is how it looks",
    nameLabel: "Name",
    nameExample: "My handwriting",
    save: "Save",
    tryAgain: "Use other photos",
    saved: "“{name}” is saved and in use.",
    manageTitle: "Saved handwritings",
    noneSaved: "No handwriting is saved yet.",
    rename: "Rename",
    remove: "Delete",
    confirmRemove: "Delete “{name}” and its photos? This cannot be undone.",
    keep: "Keep it",
    removed: "“{name}” was deleted.",
    onPage: "Page {number}: {message}",
    errors: {
      mic_refused: "The browser blocked the microphone. Click the microphone icon in the address bar, allow it, and try again.",
      mic_missing: "No microphone was found. Connect one and try again.",
      mic_in_use: "The microphone could not be opened. Another program may be using it.",
      mic_failed: "The microphone could not be started. Reload the page and try again. Your text is kept.",
      mic_lost: "The microphone was disconnected. What you said until then is written.",
      server_down: "Khatt is not running. Start it again, then try once more. Your text is kept.",
      bad_answer: "Khatt gave an answer this page does not understand. Reload the page. Your text is kept.",
      // The page checks these itself before uploading, so the server's own text never arrives.
      no_pages: "Choose at least one picture of your handwriting.",
      too_many_pages: "That is too many pictures. Use at most 8 pages.",
      no_text: "Write down what this page says, so that Khatt can match the letters.",
      file_too_big: "This picture is larger than 25 MB. Use a smaller one.",
    },
  },
  ar: {
    title: "خطّ",
    otherLanguage: "English",
    writing: "نصّك",
    hint: "اضغط الزر وتحدّث بالعربية. تظهر الكلمات هنا وأنت تتكلم.",
    start: "ابدأ الكلام",
    starting: "جارٍ فتح الميكروفون…",
    stop: "توقّف",
    finishing: "لحظة من فضلك…",
    listening: "أستمع إليك. الكلمات الفاتحة قد تتغيّر.",
    stillWorking: "جارٍ كتابة كلماتك الأخيرة. الحاسوب بطيء الآن.",
    notKept: "لم يتمكن المتصفح من حفظ نصّك. انسخه قبل إغلاق الصفحة.",
    choiceNotKept: "هذا الخط مستعمل الآن، لكن المتصفح لم يتمكن من تذكّر الاختيار.",
    stopped: "اضغط على أي كلمة لتصحيحها.",
    tooQuiet: "لا أسمع صوتك. تأكد من اختيار الميكروفون الصحيح ومن أنه غير مكتوم.",
    noSpeech: "لم يُسمع أي كلام. اقترب من الميكروفون وحاول مرة أخرى.",
    handwriting: "الخط",
    standardFont: "الخط العادي",
    addHandwriting: "أضف خط يدي",
    manage: "إدارة",
    copy: "نسخ النص",
    copied: "نُسخ النص.",
    copyFailed: "لم يسمح المتصفح بالنسخ. حاول مرة أخرى.",
    savePicture: "حفظ صورة",
    saveFailed: "لم يتمكن المتصفح من إنشاء الصورة. جرّب نصًا أقصر.",
    clear: "مسح",
    cleared: "مُسحت الصفحة.",
    undo: "تراجع",
    close: "إغلاق",
    addTitle: "أضف خط يدي",
    photoHelp: "اختر صورة لأي صفحة عربية كتبتها بيدك، وسيقرؤها البرنامج ويتعلّم حروفك. ضع الورقة مستوية في ضوء جيد واجعلها تملأ الصورة. صفحتان أقرب إلى خطك من صفحة واحدة.",
    noPage: "ليست لديك صفحة مكتوبة؟",
    writeHelp: "انسخ هذا النص بيدك بقلم داكن على ورق أبيض غير مسطّر، ثم أضف صورته. فيه كل أشكال الحروف، وابدأ سطرًا جديدًا حيث تشاء.",
    fromPhoto: "ما هو مكتوب فيها (يقرؤه البرنامج)",
    suggestedText: "النص المقترح",
    choosePhotos: "اختر الصور",
    pageNumber: "الصفحة {number}",
    pageSays: "المكتوب في هذه الصفحة",
    ownText: "نص آخر",
    ownTextLabel: "اكتب ما في الصفحة كما هو، من أولها إلى آخرها",
    removePage: "إزالة",
    cannotPreview: "لا يمكن عرض هذه الصورة",
    learn: "تعلّم خطي",
    cancel: "إلغاء",
    learning: "جارٍ تعلّم خطك. يستغرق هذا نحو دقيقة ويشغل الحاسوب.",
    uploading: "جارٍ قراءة الصور…",
    previewTitle: "هكذا يبدو خطك",
    nameLabel: "الاسم",
    nameExample: "خط يدي",
    save: "حفظ",
    tryAgain: "استعمل صورًا أخرى",
    saved: "حُفظ «{name}» وهو مستعمل الآن.",
    manageTitle: "الخطوط المحفوظة",
    noneSaved: "لا توجد خطوط محفوظة بعد.",
    rename: "تسمية",
    remove: "حذف",
    confirmRemove: "هل تريد حذف «{name}» وصوره؟ لا يمكن التراجع عن ذلك.",
    keep: "إبقاء",
    removed: "حُذف «{name}».",
    onPage: "الصفحة {number}: {message}",
    errors: {
      mic_refused: "منع المتصفح استعمال الميكروفون. اضغط على رمز الميكروفون في شريط العنوان واسمح به ثم حاول مرة أخرى.",
      mic_missing: "لم يُعثر على ميكروفون. وصّل واحدًا وحاول مرة أخرى.",
      mic_in_use: "تعذّر فتح الميكروفون. ربما يستعمله برنامج آخر.",
      mic_failed: "تعذّر تشغيل الميكروفون. أعد تحميل الصفحة وحاول مرة أخرى. نصّك محفوظ.",
      mic_lost: "انفصل الميكروفون. كُتب ما قلته حتى تلك اللحظة.",
      server_down: "برنامج خطّ لا يعمل. شغّله من جديد ثم حاول مرة أخرى. نصّك باقٍ في الصفحة.",
      bad_answer: "وصل رد غير مفهوم من البرنامج. أعد تحميل الصفحة. نصّك محفوظ.",
      not_local: "هذا الطلب لم يأتِ من صفحة خطّ على هذا الحاسوب.",
      bad_request: "لم يفهم البرنامج هذا الطلب. أعد تحميل الصفحة وحاول مرة أخرى. نصّك محفوظ.",
      busy: "البرنامج يستمع الآن في نافذة أخرى. أوقفه هناك أولًا.",
      learning_now: "البرنامج يتعلّم خطًا الآن ويحتاج إلى المعالج كله. حاول بعد نحو دقيقة.",
      listening_now: "البرنامج يستمع الآن في نافذة أخرى. أوقفه هناك أولًا ثم تعلّم الخط.",
      reader_missing: "قارئ الخط غير مثبّت. شغّل هذا الأمر مرة واحدة: uv run python -m khatt.handwriting.download",
      unreadable_handwriting: "لم يعد من الممكن قراءة هذا الخط المحفوظ. احذفه وأضفه من جديد.",
      speech_stuck: "لم يعد التعرّف على الكلام يستجيب، وقد تنقص الكلمات الأخيرة. نصّك محفوظ؛ اضغط الزر للمتابعة.",
      speech_failed: "توقف التعرّف على الكلام. نصّك محفوظ؛ اضغط الزر للمتابعة.",
      too_slow: "لم يلحق الحاسوب بكلامك فتوقف الاستماع. كُتب ما قلته حتى تلك اللحظة. أغلق البرامج الأخرى قبل المتابعة.",
      no_pages: "اختر صورة واحدة على الأقل من خط يدك.",
      too_many_pages: "عدد الصور كبير. الحد الأقصى ٨ صفحات.",
      no_text: "اكتب ما في هذه الصفحة حتى يتمكن البرنامج من مطابقة الحروف.",
      text_too_long: "نص هذه الصفحة طويل جدًا. الحد الأقصى ٥٠٠٠ حرف.",
      no_arabic: "لا توجد حروف عربية في نص هذه الصفحة.",
      file_too_big: "حجم الصورة أكبر من ٢٥ ميغابايت. استعمل صورة أصغر.",
      empty_file: "هذا الملف فارغ. اختر الصورة مرة أخرى.",
      not_a_picture: "هذا الملف ليس صورة يمكن قراءتها. استعمل JPG أو PNG أو WebP.",
      damaged_picture: "هذه الصورة تالفة ولا يمكن فتحها كاملة. التقطها أو انسخها من جديد.",
      picture_too_large: "أبعاد الصورة كبيرة جدًا. استعمل صورة أقل من ٦٠ ميغابكسل.",
      picture_too_small: "الصورة صغيرة ولا تظهر فيها تفاصيل الخط. استعمل صورة لا يقل طولها عن ٨٠٠ بكسل.",
      blank_page: "لا توجد كتابة في هذه الصفحة. استعمل قلمًا داكنًا وضوءًا جيدًا واجعل الورقة تملأ الصورة.",
      not_handwriting: "لا تبدو هذه الصورة صفحة مكتوبة بخط اليد.",
      text_mismatch: "المكتوب في الصفحة لا يطابق نصها. تأكد من أن النص كامل وبالترتيب نفسه.",
      unreadable_page: "تعذّرت قراءة هذه الصفحة. استعمل صورة واضحة جيدة الإضاءة لصفحة عربية، أو اكتب ما فيها.",
      learning_stopped: "توقف التعلّم لأن الصفحة لم تستجب. حاول مرة أخرى.",
      learning_failed: "تعذّر تعلّم الخط من هذه الصفحات. جرّب صورة أوضح بإضاءة جيدة.",
      not_found: "هذا الخط لم يعد موجودًا.",
      not_ready: "هذا الخط ليس جاهزًا للحفظ.",
      bad_name: "اكتب اسمًا من حرف واحد إلى ٤٠ حرفًا.",
      bad_word: "هذه الكلمة أطول من أن تُرسم.",
      storage_failed: "تعذّر الحفظ في مجلد البيانات. تأكد من وجود مساحة على القرص.",
    },
  },
};

const REMEMBER = "khatt-language";
const saved = read(REMEMBER);
export let language = saved in STRINGS ? saved : navigator.language.startsWith("ar") ? "ar" : "en";

export function t(key, values = {}) {
  return STRINGS[language][key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

// English server errors come with their own text; the page only translates them.
export function explain(problem) {
  const message = STRINGS[language].errors[problem.code] ?? problem.message;
  return problem.page ? t("onPage", { number: localNumber(problem.page), message }) : message;
}

export function localNumber(number) {
  return number.toLocaleString(language === "ar" ? "ar-EG" : "en");
}

// Fills in every element marked with data-t (its text) or data-t-label (its spoken label).
export function translatePage(root = document) {
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
  document.title = t("title");
  root.querySelectorAll("[data-t]").forEach((element) => (element.textContent = t(element.dataset.t)));
  root.querySelectorAll("[data-t-label]").forEach((element) =>
    element.setAttribute("aria-label", t(element.dataset.tLabel)));
}

export function switchLanguage() {
  language = language === "ar" ? "en" : "ar";
  write(REMEMBER, language); // without storage the choice lasts until the page is closed
}
