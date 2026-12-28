"""Hide the newest words until they have stayed the same for a short time.

Trades a little delay for less flicker. Only trailing words wait; corrections
further back show at once. The app can use this class on live text directly.
"""
MARKS = ".،؟!؛:…\"'«»,?;"


class Hold:
    def __init__(self, seconds: float):
        self.seconds = seconds
        self.keys, self.since, self.shown = [], [], []

    def update(self, now: float, words: list[str]) -> list[str]:
        """Take the recogniser's current words; return the words to show.

        Call it for every microphone chunk, because time alone can release a word.
        """
        # The model moves its full stop to the newest word at every pass, so marks do not count as changes.
        keys = [word.strip(MARKS) for word in words]
        since = []
        for index, key in enumerate(keys):
            # The same word may move by one place when a correction adds or removes a word.
            places = [i for i in (index, index - 1, index + 1) if 0 <= i < len(self.keys) and self.keys[i] == key]
            since.append(self.since[places[0]] if places else now)
        self.keys, self.since = keys, since

        settled = len(words)
        while settled and now - since[settled - 1] < self.seconds:
            settled -= 1
        # Where an older word was already visible, leave it until its replacement has settled.
        visible = words[:settled] + self.shown[settled:len(words)]
        if visible:
            visible[-1] = visible[-1].rstrip(".،…") or visible[-1]
        self.shown = visible
        return list(visible)
