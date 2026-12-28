// The page on a phone, upright or on its side: the text gets nearly all the room.
//
// style.css does the arranging. Here are the things it cannot do: a few buttons stand in another place, the message
// lies over the end of the sheet and needs room there, and the keyboard of some phones covers the page.
export const PHONE = "(max-width: 560px), (max-height: 480px)"; // the same as in style.css
const READ_WITHIN = 6000; // ms; after that a message leaves the sheet, unless it asks for something
const GAP = 8; // px around the message

const find = (id) => document.getElementById(id);

export class Phone {
  constructor(paper) {
    this.paper = paper;
    this.query = matchMedia(PHONE);
    this.query.addEventListener("change", () => this.arrange());
    this.arrange();
    new ResizeObserver(() => this.makeRoom()).observe(find("status"));
    visualViewport.addEventListener("resize", () => this.fitView());
    find("more").addEventListener("click", ({ target }) => {
      const button = target.closest("button");
      if (button && !button.hasAttribute("popovertarget")) find("more").hidePopover();
    });
  }

  arrange() {
    const isPhone = this.query.matches;
    find("more").hidePopover();
    if (isPhone) {
      find("edit-tools").after(find("copy"));
      find("more").append(find("settings"));
    } else {
      find("page-tools").prepend(find("copy"));
      find("edit-tools").after(find("settings"));
    }
  }

  // The newest line must stand above the message.
  makeRoom() {
    const { sheet, editor } = this.paper;
    const wasAtEnd = this.paper.isAtEnd();
    sheet.style.setProperty("--covered", `${find("status").offsetHeight + GAP}px`);
    if (!this.query.matches) return;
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
