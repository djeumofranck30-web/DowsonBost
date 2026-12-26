"""Records the voice assistant: one sound per sentence and per language, with the time of each word.

    python scripts/voice/record.py --models <folder> [--lang fr] [--check]

Only what is missing or has changed is recorded, and what is no longer used is removed.
See README.md in this folder for the models and their licences.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import unicodedata
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ROOT / "src/voice/guides.ts"
LINES = ROOT / "src/voice/lines"  # times of the words
SOUNDS = ROOT / "public/assets/voice"  # served under /assets/, which browsers keep
LANGUAGES = ("fr", "en", "es", "de", "it", "pt")

# To raise when the settings of a voice change: every sound is then recorded again.
VERSION = 1

KOKORO_VOICES = {"fr": "ff_siwis", "en": "af_heart", "es": "ef_dora", "it": "if_sara", "pt": "pf_dora"}
KOKORO_RATE = 24000
KOKORO_FRAME = 600  # samples for one unit of duration
ESPEAK = {"fr": "fr-fr", "es": "es", "it": "it", "pt": "pt-br", "de": "de"}

# How to say what the voices do not know: written word -> spelling that sounds right.
SAY = {
    "fr": {"DowsonBost": "Daossonne Boste", "PDF": "pé dé effe", "Word": "Ouorde", "Google": "Gougueule", "e-mail": "imèle"},
    "es": {"DowsonBost": "Dauson Bost", "CV": "ce uve", "Google": "Gúguel"},
    "de": {"DowsonBost": "Dausen Bost", "E-Mail": "Imehl", "Homeoffice": "Houmoffis"},
    "it": {"DowsonBost": "Dauson Bost", "CV": "ci vu", "Google": "Gugol", "account": "accàunt", "email": "iméil", "Candidati": "Candìdati"},
    "pt": {"DowsonBost": "Dáusson Bost"},
}

# Phonemes to correct in the whole sentence: the name said in one go, no link between « en » and « Word ».
FIX = {"fr": [("daɔsˈɔn bˈɔst", "daosɔnbˈɔst"), ("pˈe dˈe ˈef", "pedeˈɛf"), ("ɑ̃n wˈ", "ɑ̃ wˈ")]}

# Same rule as `wordsOf` in src/voice/book.ts: a lone punctuation mark belongs to the word before it.
WORD = re.compile(r"\S+(?:\s+[^\w\s]+(?=\s|$))*")
SILENT = set(" \u02c8\u02cc\u02d0-,.;:!?\u2014\u2026\"()\u201c\u201d\u00bf\u00a1^")


def words_of(text: str) -> list[str]:
    return WORD.findall(text)


def sentences() -> list[str]:
    found = re.findall(r'msg\("((?:[^"\\]|\\.)*)"\)', GUIDES.read_text("utf8"))
    return list(dict.fromkeys(found))


def translations(language: str) -> dict[str, str]:
    if language == "fr":
        return {text: text for text in sentences()}
    texts = json.loads((ROOT / f"src/locales/{language}.json").read_text("utf8"))
    return {text: texts[text] for text in sentences()}


def spoken(word: str, language: str) -> str:
    for written, said in SAY.get(language, {}).items():
        word = re.sub(rf"\b{written}\b", said, word)
    return word


def split_by_word(whole: str, parts: list[str]) -> list[int]:
    """Index in `whole` where each word starts.

    `whole` is the sentence in phonemes and `parts` are its words, said one by one. They differ a
    little (links between words, weak forms), so the closest alignment of the two decides.
    """
    left = [i for i, c in enumerate(whole) if c not in SILENT]
    right = [(c, w) for w, part in enumerate(parts) for c in part if c not in SILENT]
    rows, cols = len(left), len(right)
    cost = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows + 1):
        for j in range(cols + 1):
            if not i or not j:
                cost[i][j] = i + j
                continue
            same = whole[left[i - 1]] == right[j - 1][0]
            cost[i][j] = min(cost[i - 1][j - 1] + (0 if same else 1.5), cost[i - 1][j] + 1, cost[i][j - 1] + 1)
    owner: dict[int, int] = {}
    i, j = rows, cols
    while i and j:
        same = whole[left[i - 1]] == right[j - 1][0]
        if cost[i][j] == cost[i - 1][j - 1] + (0 if same else 1.5):
            owner[i - 1] = right[j - 1][1]
            i, j = i - 1, j - 1
        elif cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    starts: list[int] = []
    for word in range(len(parts)):
        mine = [left[k] for k, w in owner.items() if w == word]
        start = min(mine) if mine else (starts[-1] if starts else 0)
        while start and whole[start - 1] in "\u02c8\u02cc":
            start -= 1
        starts.append(max(start, starts[-1]) if starts else start)
    return starts


class Kokoro:
    rate = KOKORO_RATE

    def __init__(self, models: Path):
        import numpy as np
        import onnx
        import onnxruntime as ort
        from kokoro_onnx.config import DEFAULT_VOCAB

        # The model decides how long each phoneme lasts: ask for that figure along with the sound.
        model = onnx.load(str(models / "kokoro-v1.0.onnx"))
        model.graph.output.append(onnx.helper.make_empty_tensor_value_info("/encoder/Clip_output_0"))
        self.session = ort.InferenceSession(model.SerializeToString(), providers=["CPUExecutionProvider"])
        self.voices = np.load(models / "voices-v1.0.bin")
        self.vocab = DEFAULT_VOCAB
        self.g2p: dict[str, object] = {}

    @cached_property
    def english(self):
        from misaki import en, espeak

        g2p = en.G2P(trf=False, british=False, fallback=espeak.EspeakFallback(british=False))
        g2p.lexicon.golds["DowsonBost"] = "dˈWsən bˌɔst"
        return g2p

    def phonemes(self, text: str, language: str) -> tuple[str, list[int]]:
        if language == "en":
            _, tokens = self.english(text)
            whole, at, position = "", {}, 0
            for token in tokens:
                position = text.index(token.text, position)
                at[position] = len(whole)
                position += len(token.text)
                whole += (token.phonemes or "") + (token.whitespace and " ")
            starts = [min(v for k, v in at.items() if k >= m.start()) for m in WORD.finditer(text)]
            return whole, starts
        from misaki import espeak

        g2p = self.g2p.setdefault(language, espeak.EspeakG2P(ESPEAK[language]))
        words = [spoken(word, language) for word in words_of(text)]
        whole = g2p(" ".join(words))[0]
        for heard, wanted in FIX.get(language, []):
            whole = whole.replace(heard, wanted)
        return whole, split_by_word(whole, [g2p(word)[0] for word in words])

    def say(self, text: str, language: str):
        import numpy as np

        whole, starts = self.phonemes(text, language)
        kept = [(i, self.vocab[c]) for i, c in enumerate(whole) if c in self.vocab]
        voice = self.voices[KOKORO_VOICES[language]]
        sound, lengths = self.session.run(
            ["audio", "/encoder/Clip_output_0"],
            {
                "tokens": np.array([[0, *(token for _, token in kept), 0]], dtype=np.int64),
                "style": voice[len(kept)].astype(np.float32),
                "speed": np.array([1.0], dtype=np.float32),
            },
        )
        ends = np.cumsum(np.asarray(lengths).reshape(-1)) * KOKORO_FRAME
        assert len(ends) == len(kept) + 2 and abs(ends[-1] - sound.size) <= KOKORO_FRAME, "durations do not match the sound"
        times = [ends[next(k for k, (i, _) in enumerate(kept) if i >= start)] / self.rate for start in starts]
        return sound.reshape(-1), times, whole


class Piper:
    def __init__(self, models: Path):
        import onnx
        import onnxruntime as ort

        folder = models / "vits-piper-de_DE-thorsten-high"
        self.config = json.loads((folder / "de_DE-thorsten-high.onnx.json").read_text("utf8"))
        self.rate = self.config["audio"]["sample_rate"]
        model = onnx.load(str(folder / "de_DE-thorsten-high.onnx"))
        model.graph.output.append(onnx.helper.make_empty_tensor_value_info("/Ceil_output_0"))
        options = ort.SessionOptions()
        self.session = ort.InferenceSession(model.SerializeToString(), options, providers=["CPUExecutionProvider"])

    @cached_property
    def espeak(self):
        import misaki.espeak  # points phonemizer at the bundled espeak-ng
        from phonemizer.backend import EspeakBackend

        assert misaki.espeak
        return EspeakBackend("de", preserve_punctuation=True, with_stress=True, language_switch="remove-flags")

    def phonemes(self, text: str) -> str:
        return unicodedata.normalize("NFD", self.espeak.phonemize([text])[0].strip())

    def say(self, text: str, language: str):
        import numpy as np

        words = [spoken(word, language) for word in words_of(text)]
        groups: list[list[str]] = [[]]
        for word in words:
            groups[-1].append(word)
            if word[-1] in ".?!":
                groups.append([])
        ids, pause = self.config["phoneme_id_map"], np.zeros(int(self.rate * 0.28), dtype=np.float32)
        sounds, times, shown, before = [], [], [], 0
        for group in filter(None, groups):
            whole = self.phonemes(" ".join(group))
            starts = split_by_word(whole, [self.phonemes(word) for word in group])
            tokens, first = [*ids["^"], *ids["_"]], []
            for char in whole:
                first.append(len(tokens))
                if char in ids:
                    tokens += [*ids[char], *ids["_"]]
            tokens += ids["$"]
            np.random.seed(0)
            sound, lengths = self.session.run(
                ["output", "/Ceil_output_0"],
                {
                    "input": np.array([tokens], dtype=np.int64),
                    "input_lengths": np.array([len(tokens)], dtype=np.int64),
                    "scales": np.array([0.5, 1.06, 0.6], dtype=np.float32),
                },
            )
            sound = sound.reshape(-1)
            ends = np.concatenate([[0], np.cumsum(np.asarray(lengths).reshape(-1))]) * 256
            assert len(ends) == len(tokens) + 1 and abs(ends[-1] - sound.size) <= 256, "durations do not match the sound"
            times += [(before + ends[first[start]]) / self.rate for start in starts]
            sounds += [sound, pause]
            before += sound.size + pause.size
            shown.append(whole)
        return np.concatenate(sounds[:-1]), times, " | ".join(shown)


def tidy(sound, rate: int, times: list[float]):
    """Same loudness everywhere, and almost no silence at both ends."""
    import numpy as np

    step = rate // 100
    frames = sound[: len(sound) // step * step].reshape(-1, step)
    level = np.sqrt((frames**2).mean(axis=1))
    loud = np.flatnonzero(level > level.max() * 0.02)
    begin = max(0, loud[0] * step - int(0.06 * rate))
    end = min(len(sound), (loud[-1] + 1) * step + int(0.18 * rate))
    speech = level[level > level.max() * 0.1]
    gain = min(0.09 / np.sqrt((speech**2).mean()), 0.85 / np.abs(sound).max())
    sound = sound[begin:end] * gain
    fade = int(0.01 * rate)
    sound[:fade] *= np.linspace(0, 1, fade)
    sound[-fade:] *= np.linspace(1, 0, fade)
    return sound, [max(0.0, time - begin / rate) for time in times]


def name_of(text: str, language: str) -> str:
    said = "\n".join([str(VERSION), language, KOKORO_VOICES.get(language, "thorsten"), repr(FIX.get(language)), " ".join(spoken(w, language) for w in words_of(text))])
    return hashlib.sha256(said.encode()).hexdigest()[:12]


def write(sound, rate: int, path: Path) -> None:
    import numpy as np

    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes()
    command = ["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-"]
    subprocess.run([*command, "-ar", "24000", "-c:a", "libmp3lame", "-b:a", "48k", str(path)], input=pcm, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", type=Path, help="folder that holds the downloaded models")
    parser.add_argument("--lang", choices=LANGUAGES, action="append")
    parser.add_argument("--check", action="store_true", help="only say what is out of date")
    parser.add_argument("--show", action="store_true", help="print the phonemes")
    args = parser.parse_args()

    stale = 0
    voices: dict[type, Kokoro | Piper] = {}
    for language in args.lang or LANGUAGES:
        book = LINES / f"{language}.json"
        known = json.loads(book.read_text("utf8")) if book.exists() else {}
        entries = {}
        for key, text in translations(language).items():
            name = name_of(text, language)
            path = SOUNDS / language / f"{name}.mp3"
            if known.get(key, {}).get("file") == name and known[key]["text"] == text and path.exists():
                entries[key] = known[key]
                continue
            stale += 1
            if args.check:
                print(f"{language}: {text}")
                continue
            kind = Piper if language == "de" else Kokoro
            voice = voices.setdefault(kind, None) or kind(args.models)
            voices[kind] = voice
            sound, times, shown = voice.say(text, language)
            sound, times = tidy(sound, voice.rate, times)
            assert len(times) == len(words_of(text)) and times == sorted(times)
            write(sound, voice.rate, path)
            entries[key] = {"file": name, "text": text, "at": [round(time, 3) for time in times], "end": round(len(sound) / voice.rate, 3)}
            print(f"{language} {name} {entries[key]['end']:5.1f} s  {text}" + (f"\n   {shown}" if args.show else ""), flush=True)
        if not args.check:
            LINES.mkdir(parents=True, exist_ok=True)
            book.write_text(json.dumps(entries, ensure_ascii=False, indent=1) + "\n", "utf8")
            used = {entry["file"] for entry in entries.values()}
            for path in (SOUNDS / language).glob("*.mp3"):
                if path.stem not in used:
                    path.unlink()
    if args.check and stale:
        raise SystemExit(f"{stale} sentences to record")


if __name__ == "__main__":
    main()
