"""Measures the website without a server's help in Firefox: `uv run python tests/browser/measure_on_device.py`.

Prints the size of the downloads, the time until the page can be used and until it can listen, and the memory of all of Firefox
beyond an empty page. Uses only public recordings and pages. docs/tickets/O3.md has the results.
"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import conftest  # noqa: E402, F401  (says where Firefox is)
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from browser_tools import add_button, open_settings  # noqa: E402
from on_device_site import Site, way  # noqa: E402
from test_on_device import PHOTO, dictate, download_arabic, message, speak, two_languages, wait_until_kept  # noqa: E402

LISTENS = """async (wishes) => {
  const { prepare } = await import("/static/backend.js");
  await prepare(wishes);
  return performance.now();
}"""


def firefox_memory() -> float:
    """Megabytes of all processes that this program has started, but the server; shared pages are counted once."""
    parents, names = {}, {}
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            name, rest = (folder / "stat").read_text().rsplit(")", 1)
            parents[int(folder.name)], names[int(folder.name)] = int(rest.split()[1]), name.split("(", 1)[1]
        except OSError:
            continue  # it has ended
    mine = {os.getpid()}
    while more := {pid for pid, parent in parents.items() if parent in mine and pid not in mine}:
        mine |= more
    total = 0
    for pid in mine - {os.getpid()}:
        if names[pid].startswith(("python", "node")):
            continue
        try:
            rollup = Path(f"/proc/{pid}/smaps_rollup").read_text()
            total += int(rollup.split("\nPss:", 1)[1].split()[0]) / 1000
        except (OSError, IndexError):
            continue
    return total


class Highest:
    """The highest memory while something runs."""

    def __enter__(self):
        self.value, self.runs = 0.0, True
        self.thread = threading.Thread(target=self.watch)
        self.thread.start()
        return self

    def watch(self):
        while self.runs:
            self.value = max(self.value, firefox_memory())
            time.sleep(0.25)

    def __exit__(self, *_):
        self.runs = False
        self.thread.join()


def bytes_from(site: Site, start: int) -> str:
    sizes = {}
    for one in site.asked[start:]:
        kind = one.path.split("/")[1] if "-files/" in one.path and one.path.endswith(".gz") else "page"
        sizes[kind] = sizes.get(kind, 0) + one.size
    return ", ".join(f"{kind} {size / 1e6:.1f} MB" for kind, size in sizes.items()) or "nothing"


def main() -> None:
    """One visit after the other, each with Firefox started again."""
    site = Site(Path(tempfile.mkdtemp()))
    profile = tempfile.mkdtemp()
    load = lambda: f"load {os.getloadavg()[0]:.0f}"  # noqa: E731
    try:
        with sync_playwright() as playwright:
            for visit in ("first", "second", "third, without a connection"):
                site.is_cut = "without" in visit
                context = playwright.firefox.launch_persistent_context(
                    profile, **way(site), viewport={"width": 1280, "height": 800}, locale="en-US")
                page = context.new_page()
                page.wait_for_timeout(1500)
                empty, asked = firefox_memory(), len(site.asked)
                page.goto(site.address, wait_until="commit")
                expect(page.locator(".typing")).to_be_editable()
                usable = page.evaluate("performance.now()")
                if visit == "first":
                    wait_until_kept(page)
                    print(f"{visit} visit: usable after {usable:.0f} ms, {bytes_from(site, asked)}, "
                          f"memory +{firefox_memory() - empty:.0f} MB, {load()}")
                    asked, began = len(site.asked), time.monotonic()
                    download_arabic(page)
                    print(f"Arabic: {bytes_from(site, asked)}, {time.monotonic() - began:.1f} s without any delay of a network")
                else:
                    listens = page.evaluate(LISTENS, {"language": "ar", "harakat": False})
                    print(f"{visit} visit: usable after {usable:.0f} ms, can listen after {listens:.0f} ms, {bytes_from(site, asked)}, {load()}")
                page.wait_for_timeout(2000)
                print(f"  memory with Arabic +{firefox_memory() - empty:.0f} MB")
                if visit == "second":
                    with Highest() as highest:
                        alike = dictate(page)
                    print(f"  dictation of 35 s: at most +{highest.value - empty:.0f} MB, {alike:.0%} as spoken, {load()}")
                    asked = len(site.asked)
                    open_settings(page)
                    page.locator(".add-language", has_text="English").click()
                    expect(message(page)).to_contain_text("Murmurink now writes it too", timeout=60_000)
                    page.wait_for_timeout(2000)
                    print(f"  English to follow into: {bytes_from(site, asked)}, memory +{firefox_memory() - empty:.0f} MB")
                    for sound in ("Arabic alone", "Arabic, then English"):
                        with Highest() as highest:
                            speak(page, two_languages()) if "then" in sound else dictate(page)
                        page.wait_for_timeout(2000)
                        print(f"  {sound}: at most +{highest.value - empty:.0f} MB, afterwards +{firefox_memory() - empty:.0f} MB, {load()}")
                    asked = len(site.asked)
                    open_settings(page)
                    page.locator("#speech-choices label:has([name=harakat][value=on])").click()
                    expect(message(page)).to_contain_text("Harakat added", timeout=60_000)
                    page.keyboard.press("Escape")
                    print(f"  harakat: {bytes_from(site, asked)}, memory +{firefox_memory() - empty:.0f} MB")
                    asked, began = len(site.asked), time.monotonic()
                    add_button(page).click()
                    page.locator("#photos").set_input_files(PHOTO)
                    with Highest() as highest:
                        page.get_by_role("button", name="Learn my handwriting").click()
                        expect(page.locator("#sample .word img")).to_have_count(14, timeout=900_000)
                    print(f"  learning one small page: {bytes_from(site, asked)}, {time.monotonic() - began:.0f} s, "
                          f"at most +{highest.value - empty:.0f} MB, {load()}")
                    page.get_by_role("button", name="Save", exact=True).click()
                    page.wait_for_timeout(3000)
                    print(f"  afterwards +{firefox_memory() - empty:.0f} MB")
                if site.is_cut:
                    page.locator("#clear").click()  # the text of the visit before
                    print(f"  dictation: {dictate(page):.0%} as spoken")
                    print("  storage:", json.dumps(page.evaluate("navigator.storage.estimate()")))
                context.close()
            print(f"processors for Firefox: {len(os.sched_getaffinity(0))}")
    finally:
        site.stop()


if __name__ == "__main__":
    main()
