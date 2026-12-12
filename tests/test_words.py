"""Tests for the word counter.

The oracle here is deliberately naive: it walks the text one character at a
time and folds each token on its own, which is the slowest possible reading of
the contract but the one least likely to share a mistake with ``main.py``.
"""

import os
import random
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import main  # noqa: E402


def naive(text):
    """The 100 busiest tokens of ``text``, as (-count, token), by the letter."""
    counts = {}
    cur = []
    for ch in text:
        if ch.isalnum():
            cur.append(ch)
        elif cur:
            tok = "".join(cur).casefold()
            counts[tok] = counts.get(tok, 0) + 1
            cur = []
    if cur:
        tok = "".join(cur).casefold()
        counts[tok] = counts.get(tok, 0) + 1
    return sorted((-c, t) for t, c in counts.items())[:100]


def expected(text):
    """The exact bytes the program must write for ``text``."""
    return b"".join([b"%s %d\n" % (t.encode("utf-8"), -c) for c, t in naive(text)])


def answer(text):
    """What the program writes for ``text``."""
    return main.render(main.counts_of(text.encode("utf-8")))


# Alphabets that exercise the folding rules the hidden texts are said to hold.
LATIN = "abcdefghijklmnopqrstuvwxyz"
GREEK = "αβγδεζηθικλμνξοπρστυφχψω"
GREEK_UP = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
CYRIL = "абвгдежзийклмнопрстуфхцчшщыэюя"
GEORG = "აბგდევზთიკლმნოპჟრსტუფქღყშჩცძწჭხჯჰ"
ARME = "աբգդեզէըթժիլխծկհձղճմյնշոչպջռսվտրցուփքևօֆ"
CJK = "示語本表文日日本語中文漢字東京都大阪府"
VIET = "aăâbcdđeêghiklmnoôơpqrstuưvxyáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệ"
ODD = "ßẞςſµﬁﬂϐϑǰ"
DIGITS = "0123456789" + "٠١٢٣٤٥٦٧٨٩" + "۰۱۲۳۴۵۶۷۸۹" + "०१२३४५६७८९"
SEPS = " \t\n\r\u00a0.,;:!?—–-()[]{}«»“”‘’…、。‽·\u200b\ufeff😀🎉\x00\x01"


def corpus(rng, size):
    """A random text of about ``size`` bytes over a wide alphabet."""
    words = []
    total = 0
    while total < size:
        alpha = rng.choice(
            [LATIN, LATIN, LATIN, GREEK, GREEK_UP, CYRIL, GEORG, ARME, CJK, VIET]
        )
        n = rng.choice([1, 2, 3, 4, 5, 6, 8, 12, 20])
        word = "".join(rng.choice(alpha) for _ in range(n))
        if rng.random() < 0.05:
            word += rng.choice(ODD)
        if rng.random() < 0.05:
            word = rng.choice(ODD) + word
        if rng.random() < 0.05:
            word += rng.choice(DIGITS)
        words.append(word)
        total += len(word.encode("utf-8")) + 1
    out = []
    for word in words:
        out.append(word)
        out.append(rng.choice(SEPS))
    return "".join(out)


class FoldTest(unittest.TestCase):
    def test_casefold_not_lower(self):
        for text, token in [
            ("Straße", "strasse"),
            ("STRASSE", "strasse"),
            ("STRAẞE", "strasse"),
            ("ſtraſſe", "strasse"),
            ("ﬁrst", "first"),
            ("ΚΟΣΜΟΣ", "κοσμοσ"),
            ("κοσμος", "κοσμοσ"),
            ("µ", "μ"),
        ]:
            self.assertEqual(answer(text), b"%s 1\n" % token.encode("utf-8"))

    def test_all_spellings_merge(self):
        text = "Straße STRASSE STRAẞE ſtraſſe straße"
        self.assertEqual(answer(text), b"strasse 5\n")

    def test_final_sigma_folds(self):
        # Final sigma folds to sigma, so both spellings are the same token.
        self.assertEqual(answer("ΟΔΟΣ οδος"), "οδοσ 2\n".encode("utf-8"))

    def test_georgian_capitals_fold(self):
        # Georgian has no case in the usual sense; the capitals fold down.
        self.assertEqual(answer("ᲐᲑᲒ"), "აბგ 1\n".encode("utf-8"))

    def test_digits_are_tokens(self):
        self.assertEqual(answer("1 2 2 10"), b"2 2\n1 1\n10 1\n")


class SeparatorTest(unittest.TestCase):
    def test_apostrophe_and_hyphen_split(self):
        self.assertEqual(answer("didn't"), b"didn 1\nt 1\n")

    def test_underscore_splits(self):
        self.assertEqual(answer("a_b"), b"a 1\nb 1\n")

    def test_curly_quotes_and_dashes_split(self):
        self.assertEqual(answer("a’b—c"), b"a 1\nb 1\nc 1\n")

    def test_bom_is_a_separator(self):
        self.assertEqual(answer("\ufeffthe the"), b"the 2\n")

    def test_emoji_split(self):
        self.assertEqual(answer("a😀b🎉c"), b"a 1\nb 1\nc 1\n")

    def test_non_ascii_punctuation_splits(self):
        self.assertEqual(answer("αβ。γδ、ε"), "αβ 1\nγδ 1\nε 1\n".encode("utf-8"))

    def test_long_run_splits_too(self):
        # Longer than the loop's cutoff, so this goes through the C pass.
        a = "α" * 200
        b = "β" * 200
        text = a + "。" + b + "、" + a
        self.assertEqual(
            answer(text), ("%s 2\n%s 1\n" % (a, b)).encode("utf-8")
        )

    def test_long_run_with_rare_and_leading_separators(self):
        a = "γ" * 100
        b = "δ" * 100
        text = "‽" + a + "😀" + b + "\u3000" + a + "。"
        self.assertEqual(
            answer(text), ("%s 2\n%s 1\n" % (a, b)).encode("utf-8")
        )

    def test_long_run_of_separators_only(self):
        self.assertEqual(answer("。" * 500), b"")

    def test_empty_and_separators_only(self):
        for text in ["", " ", "\n\t", ".,;:!?---", "\ufeff", "😀🎉", "\x00\x01"]:
            self.assertEqual(answer(text), b"", repr(text))


class OrderTest(unittest.TestCase):
    def test_count_then_code_point(self):
        text = "b b a a c"
        self.assertEqual(answer(text), b"a 2\nb 2\nc 1\n")

    def test_digits_before_letters(self):
        self.assertEqual(answer("z 9 10"), b"10 1\n9 1\nz 1\n")

    def test_latin_before_greek_before_cyrillic(self):
        self.assertEqual(answer("я α z"), "z 1\nα 1\nя 1\n".encode("utf-8"))

    def test_exactly_one_hundred(self):
        text = " ".join("w%03d" % i for i in range(100))
        out = answer(text).splitlines()
        self.assertEqual(len(out), 100)
        self.assertEqual(out[0], b"w000 1")
        self.assertEqual(out[-1], b"w099 1")

    def test_one_hundred_and_one_drops_the_last_code_point(self):
        text = " ".join("w%03d" % i for i in range(101))
        out = answer(text).splitlines()
        self.assertEqual(len(out), 100)
        self.assertEqual(out[-1], b"w099 1")

    def test_tie_at_the_cut_breaks_by_code_point(self):
        text = " ".join(["aa"] * 5 + ["bb"] * 5 + ["cc"] * 3 + ["zz"] * 3)
        self.assertEqual(answer(text), b"aa 5\nbb 5\ncc 3\nzz 3\n")

    def test_big_count(self):
        self.assertEqual(answer("z " * 65536), b"z 65536\n")


class RandomTest(unittest.TestCase):
    def test_random_texts(self):
        rng = random.Random(20261212)
        for i in range(120):
            text = corpus(rng, rng.choice([0, 1, 7, 60, 400, 3000]))
            with self.subTest(i=i, size=len(text)):
                self.assertEqual(answer(text), expected(text))

    def test_random_latin_only(self):
        rng = random.Random(7)
        for i in range(40):
            text = corpus(rng, rng.choice([10, 500, 5000]))
            text = text.encode("ascii", "ignore").decode("ascii")
            with self.subTest(i=i):
                self.assertEqual(answer(text), expected(text))

    def test_many_distinct(self):
        rng = random.Random(99)
        text = " ".join("k%06d" % i for i in range(50000))
        text += " " + " ".join("k%06d" % rng.randrange(50000) for _ in range(2000))
        self.assertEqual(answer(text), expected(text))


class FileTest(unittest.TestCase):
    """The input/output contract, exercised through the real command line."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(self._clean)
        self.script = os.path.join(ROOT, "main.py")

    def _clean(self):
        for base, dirs, files in os.walk(self.tmp, topdown=False):
            for name in files:
                os.unlink(os.path.join(base, name))
            for name in dirs:
                os.rmdir(os.path.join(base, name))
        os.rmdir(self.tmp)

    def write(self, name, data):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def run_main(self, args, env=None):
        base = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        if env:
            base.update(env)
        return subprocess.run(
            [sys.executable, self.script] + args,
            capture_output=True,
            env=base,
        )

    def test_positional_arguments(self):
        src = self.write("a.in", b"x x y")
        dst = os.path.join(self.tmp, "a.out")
        done = self.run_main([src, dst])
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(dst, "rb") as f:
            self.assertEqual(f.read(), b"x 2\ny 1\n")

    def test_environment_variables(self):
        self.write("in/one.in", b"p q q")
        out = os.path.join(self.tmp, "out")
        done = self.run_main(
            [],
            {
                "MAKEFUN_INPUT_DIR": os.path.join(self.tmp, "in"),
                "MAKEFUN_OUTPUT_DIR": out,
            },
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(out, "one.out"), "rb") as f:
            self.assertEqual(f.read(), b"q 2\np 1\n")

    def test_input_directory(self):
        self.write("d/only.in", b"m m m")
        out = os.path.join(self.tmp, "o")
        done = self.run_main([os.path.join(self.tmp, "d"), out])
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(out, "only.out"), "rb") as f:
            self.assertEqual(f.read(), b"m 3\n")

    def test_output_directory_is_created(self):
        src = self.write("b.in", b"z")
        out = os.path.join(self.tmp, "deep", "deeper")
        done = self.run_main([src, os.path.join(out, "b.out")])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(os.path.isfile(os.path.join(out, "b.out")))

    def test_empty_input_writes_empty_output(self):
        src = self.write("e.in", b"")
        dst = os.path.join(self.tmp, "e.out")
        done = self.run_main([src, dst])
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(dst, "rb") as f:
            self.assertEqual(f.read(), b"")

    def test_missing_input_fails_loudly(self):
        dst = os.path.join(self.tmp, "n.out")
        done = self.run_main([os.path.join(self.tmp, "nope.in"), dst])
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(done.stderr.strip())

    def test_import_does_not_run(self):
        done = subprocess.run(
            [sys.executable, "-c", "import main"],
            cwd=ROOT,
            capture_output=True,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, b"")


if __name__ == "__main__":
    unittest.main()
