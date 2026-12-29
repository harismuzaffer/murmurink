// The page on a phone, upright or on its side: the text gets nearly all the room.
//
// style.css does the arranging. Here are the things it cannot do: a few buttons stand in another place, a long message
// reaches over the end of the sheet and needs room there, and the keyboard of some phones covers the page.
export const PHONE = "(max-width: 820px), (max-height: 480px)"; // the same as in style.css
const READ_WITHIN = 6000; // ms; after that a message leaves the sheet, unless it asks for something
const GAP = 8; // px around the message

const find = (id) => document.getElementById(id);

export class Phone {
  constructor(paper) {
    this.paper = paper;
    this.query = matchMedia(PHONE);
    this.query.addEventListener("change", () => {
      find("more").hidePopover();
      this.arrange();
    });
    this.arrange();
    new ResizeObserver(() => this.makeRoom()).observe(find("notice"));
    visualViewport.addEventListener("resize", () => this.fitView());
    find("more").addEventListener("click", ({ target }) => {
      const button = target.closest("button");
      if (button && !button.hasAttribute("popovertarget")) find("more").hidePopover();
    });
  }

  arrange() {
    const isPhone = this.query.matches;
    if (isPhone) {
      document.querySelector("h1").after(find("edit-tools"), find("copy"));
      find("more").append(find("settings"), find("page-tools"));
    } else {
      document.querySelector("h1").after(find("settings"));
      find("writing-tools").prepend(find("edit-tools"));
      find("page-tools").prepend(find("copy"));
      find("speech-menu").after(find("page-tools"));
    }
  }

  // The newest line must stand above a message that reaches over the sheet.
  makeRoom() {
    const { sheet, editor } = this.paper;
    const wasAtEnd = this.paper.isAtEnd();
    const covered = sheet.getBoundingClientRect().bottom - find("notice").getBoundingClientRect().top;
    sheet.style.setProperty("--covered", `${covered > 0 && find("message").textContent ? Math.ceil(covered) + GAP : 0}px`);
    if (editor.isEditing) editor.showCursor();
    else if (wasAtEnd) this.paper.scrollToEnd();
  }

  // Where the keyboard covers the page instead of making it smaller (iPhone). Not while the page is enlarged.
  fitView() {
    if (visualViewport.scale > 1.01) return;
    const isCovered = this.query.matches && innerHeight - visualViewport.height > 80;
    document.body.style.height = isCovered ? `${visualViewport.height}px` : "";
    if (isCovered) scrollTo(0, 0);
  }

  // After a message has changed. One that `stays` is a problem, or has a button.
  showNotice(stays) {
    clearTimeout(this.timer);
    find("notice").classList.remove("read");
    if (!stays) this.timer = setTimeout(() => find("notice").classList.add("read"), READ_WITHIN);
  }
}
