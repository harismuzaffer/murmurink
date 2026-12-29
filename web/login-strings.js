// The texts of the login page, in English and Arabic. The choice of language is the one of the app (strings.js).
import { language } from "./strings.js";

const STRINGS = {
  en: {
    title: "Murmurink",
    otherLanguage: "Change to \u2068العربية\u2069",
    name: "Name",
    nameHelp: "2 to 40 letters or numbers, in Arabic or in Latin letters. You log in with it.",
    password: "Password",
    newPassword: "New password",
    passwordHelp: "At least 10 characters. A few words in a row are easy to remember and hard to guess.",
    show: "Show",
    hide: "Hide",
    showLabel: "Show the password",
    hideLabel: "Hide the password",
    login_heading: "Log in",
    login_intro: "",
    login_send: "Log in",
    invite_heading: "Welcome to Murmurink",
    invite_intro: "Speak, and see it in your own handwriting. Choose a name and a password for your account.",
    invite_send: "Create my account",
    reset_heading: "A new password",
    reset_intro: "Choose a new password for “\u2068{name}\u2069”. You will be logged out everywhere else.",
    reset_send: "Save and log in",
    forgotten: "Forgotten your password? Ask the person who invited you for a new link.",
    toLogin: "I have an account already",
    working: "One moment…",
    otherAccount: "You are logged in as “\u2068{name}\u2069” now. This link logs that account out in this browser.",
    openAgain: "Open your link again to go on. Murmurink does not keep it in the address, so that nobody else can use it.",
    errors: {
      no_name: "Type your name.",
      no_password: "Type your password.",
      wrong_login: "This name and password do not belong together.",
      blocked: "This account is blocked. Ask the person who invited you.",
      too_many_tries: "Too many tries. Wait {wait}, then try again.",
      server_busy: "Murmurink is busy. Try again in a few seconds.",
      bad_link: "This link does not work any more. Each link works once and for a limited time. Ask for a new one.",
      bad_name: "Use 2 to 40 letters or numbers, all Arabic or all Latin letters. Spaces and . - _ ' may stand between them.",
      name_taken: "This name, or one that looks like it, is taken. Choose another one.",
      short_password: "Use at least 10 characters.",
      long_password: "This password is too long. Use at most 1,000 characters.",
      weak_password: "This password is too easy to guess. Use one that is not your name, a row of keys or a known password.",
      server_down: "Murmurink does not answer. Check your connection and try again.",
      no_cookie: "Your browser refused the cookie that keeps you logged in. Allow cookies for this site, then log in.",
      other: "Something went wrong. Reload the page and try again.",
    },
  },
  ar: {
    title: "Murmurink",
    otherLanguage: "التبديل إلى \u2068English\u2069",
    name: "الاسم",
    nameHelp: "من حرفين إلى ٤٠ حرفًا أو رقمًا، بالعربية أو باللاتينية. ستسجّل الدخول به.",
    password: "كلمة المرور",
    newPassword: "كلمة المرور الجديدة",
    passwordHelp: "١٠ أحرف على الأقل. بضع كلمات متتالية يسهل تذكّرها ويصعب تخمينها.",
    show: "إظهار",
    hide: "إخفاء",
    showLabel: "إظهار كلمة المرور",
    hideLabel: "إخفاء كلمة المرور",
    login_heading: "تسجيل الدخول",
    login_intro: "",
    login_send: "دخول",
    invite_heading: "أهلًا بك في Murmurink",
    invite_intro: "تكلّم وشاهد كلامك مكتوبًا بخط يدك. اختر اسمًا وكلمة مرور لحسابك.",
    invite_send: "إنشاء حسابي",
    reset_heading: "كلمة مرور جديدة",
    reset_intro: "اختر كلمة مرور جديدة لحساب «\u2068{name}\u2069». سيُسجَّل خروجك من كل الأجهزة الأخرى.",
    reset_send: "حفظ ودخول",
    forgotten: "نسيت كلمة المرور؟ اطلب رابطًا جديدًا ممّن دعاك.",
    toLogin: "لديّ حساب",
    working: "لحظة من فضلك…",
    otherAccount: "أنت الآن داخل بحساب «\u2068{name}\u2069». هذا الرابط يُخرج ذلك الحساب من هذا المتصفح.",
    openAgain: "افتح الرابط مرة أخرى للمتابعة. لا يبقى الرابط في العنوان حتى لا يستعمله غيرك.",
    errors: {
      no_name: "اكتب اسمك.",
      no_password: "اكتب كلمة المرور.",
      wrong_login: "الاسم وكلمة المرور غير متطابقين.",
      blocked: "هذا الحساب موقوف. تواصل مع من دعاك.",
      too_many_tries: "محاولات كثيرة. انتظر {wait} ثم حاول مرة أخرى.",
      server_busy: "الخادم مشغول. حاول مرة أخرى بعد ثوانٍ.",
      bad_link: "لم يعد هذا الرابط صالحًا. كل رابط يعمل مرة واحدة ولمدة محدودة. اطلب رابطًا جديدًا.",
      bad_name: "استعمل من حرفين إلى ٤٠ حرفًا أو رقمًا، كلها عربية أو كلها لاتينية. يمكن أن تفصل بينها مسافات أو . - _ '",
      name_taken: "هذا الاسم أو اسم يشبهه مستعمل. اختر اسمًا آخر.",
      short_password: "استعمل ١٠ أحرف على الأقل.",
      long_password: "كلمة المرور طويلة جدًا. الحد الأقصى ١٠٠٠ حرف.",
      weak_password: "كلمة المرور سهلة التخمين. لا تستعمل اسمك أو صفًّا من المفاتيح أو كلمة مرور معروفة.",
      server_down: "لا يستجيب Murmurink. تأكد من الاتصال وحاول مرة أخرى.",
      no_cookie: "رفض المتصفح ملف الارتباط الذي يبقيك داخل حسابك. اسمح بملفات الارتباط لهذا الموقع ثم سجّل الدخول.",
      other: "حدث خطأ. أعد تحميل الصفحة وحاول مرة أخرى.",
    },
  },
};

export function text(key, values = {}) {
  return STRINGS[language][key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

// What to say about an error of the server or of the form. `seconds`: how long to wait after too many tries.
export function explain({ code, seconds = 0 }) {
  const errors = STRINGS[language].errors;
  return (errors[code] ?? errors.other).replace("{wait}", () => duration(seconds));
}

function duration(seconds) {
  const [value, unit] = seconds < 60 ? [seconds, "second"] : [Math.ceil(seconds / 60), "minute"];
  const locale = language === "ar" ? "ar-EG" : "en";
  return new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "long" }).format(value);
}
