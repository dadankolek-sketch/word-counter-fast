"""The 100 most frequent case-folded tokens of one UTF-8 text.

A token is a maximal run of characters whose ``str.isalnum()`` is true, folded
with ``str.casefold()``.  The bulk of a text is ASCII, and for ASCII the byte
table below already does the whole job: it lowercases ``A``-``Z`` (ASCII
casefold is ``lower``) and turns every other ASCII byte that is not a digit or
a letter into a space, so one ``bytes.translate`` and one ``split`` cut the
buffer into finished tokens in a single C pass.  Bytes 0x80 and up are left
alone: a UTF-8 continuation byte is never an ASCII separator, so a multi-byte
character is never cut in half.

Only the runs that hold a byte outside ASCII need real work, and only the
distinct ones among them: they are joined, decoded and folded once, and split
back on the space the join put between them, which is a separator and so can
never occur inside a run.  The ASCII tokens are counted by ``Counter``, whose
``_count_elements`` is C, and the folded non-ASCII tokens are merged into the
same counter.

The top 100 is chosen with the code-point tiebreak: ``Counter.most_common``
alone does not break ties by code point, so its 100th count is used as a
threshold and only the tokens at or above it are sorted.
"""

import os
import sys
from collections import Counter
from itertools import filterfalse

# One 256-byte table: 0x00-0x7f except [0-9A-Za-z] -> space, A-Z -> a-z, and
# 0x80-0xff -> themselves.  Written out as hex so that building it costs a
# single fromhex call at import.
_TABLE = bytes.fromhex(
    "20" * 48
    + "30313233343536373839"
    + "20" * 7
    + "6162636465666768696a6b6c6d6e6f707172737475767778797a"
    + "20" * 6
    + "6162636465666768696a6b6c6d6e6f707172737475767778797a"
    + "20" * 5
    + "808182838485868788898a8b8c8d8e8f909192939495969798999a9b9c9d9e9f"
    + "a0a1a2a3a4a5a6a7a8a9aaabacadaeafb0b1b2b3b4b5b6b7b8b9babbbcbdbebf"
    + "c0c1c2c3c4c5c6c7c8c9cacbcccdcecfd0d1d2d3d4d5d6d7d8d9dadbdcdddedf"
    + "e0e1e2e3e4e5e6e7e8e9eaebecedeeeff0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
)

_TOP = 100


def _pieces(s):
    """The maximal runs of ``str.isalnum()`` characters in ``s``."""
    out = []
    start = -1
    for i, ch in enumerate(s):
        if ch.isalnum():
            if start < 0:
                start = i
        elif start >= 0:
            out.append(s[start:i])
            start = -1
    if start >= 0:
        out.append(s[start:])
    return out


def counts_of(buf):
    """A Counter of the case-folded tokens of the UTF-8 bytes ``buf``."""
    counts = Counter(buf.translate(_TABLE).split())
    if buf.isascii():
        return counts
    # The distinct runs holding a byte outside ASCII: at most as many as there
    # are distinct tokens, and usually far fewer than the runs themselves.
    odd = list(filterfalse(bytes.isascii, counts))
    if not odd:
        return counts
    try:
        blob = b" ".join(odd).decode("utf-8")
    except UnicodeDecodeError:
        blob = b" ".join(odd).decode("utf-8", "replace")
    # Fold the lot in one pass and split it back on the join's space: a space
    # is a separator, so no run holds one and the pieces line up with ``odd``.
    raw = blob.split(" ")
    parts = blob.casefold().split(" ")
    if len(parts) != len(odd):
        # Only reachable if casefold invented a space; fall back per run.
        raw = [k.decode("utf-8", "replace") for k in odd]
        parts = [r.casefold() for r in raw]
    # The counter's keys stay bytes, and UTF-8 keeps code point order under a
    # byte comparison, so the tiebreak is the same either way.  One join, one
    # encode and one split turn the folded runs into keys together.
    keys = "\x00".join(parts).encode("utf-8").split(b"\x00")
    get = counts.get
    pop = counts.pop
    for key, run, part, folded in zip(odd, raw, parts, keys):
        n = pop(key)
        if run.isalnum():
            # Every character is a letter or digit: the run is one token, and
            # its fold is the one the bulk pass already made.
            counts[folded] = get(folded, 0) + n
        else:
            # The run holds a separator, so it is split before it is folded.
            for piece in _pieces(run):
                folded = piece.casefold().encode("utf-8")
                counts[folded] = get(folded, 0) + n
    return counts


def top(counts, n=_TOP):
    """The ``n`` busiest tokens as (-count, token), count first, then code point."""
    if len(counts) <= n:
        return sorted((-c, t) for t, c in counts.items())
    # The n-th busiest count; every token at or above it is a candidate for the
    # cut, and the sort below settles the ties by code point.
    cut = counts.most_common(n)[-1][1]
    best = [(-c, t) for t, c in counts.items() if c >= cut]
    best.sort()
    del best[n:]
    return best


def render(counts, n=_TOP):
    """The answer as bytes: ``token count`` lines, UTF-8, one write's worth."""
    return b"".join([b"%s %d\n" % (t, -c) for c, t in top(counts, n)])


def _single_file(directory):
    """The one regular file in ``directory``."""
    names = []
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        if os.path.isfile(path):
            names.append(path)
    if not names:
        raise FileNotFoundError("no regular file in %s" % directory)
    return names[0]


def _resolve(argv):
    """(input file, output file) from the arguments, the environment, or the defaults."""
    args = argv[1:]
    if len(args) >= 2:
        src, dst = args[0], args[1]
        out_is_dir = os.path.isdir(dst) or os.path.isdir(src) or dst.endswith(os.sep)
    else:
        src = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
        dst = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "output"
        )
        out_is_dir = True
    if os.path.isdir(src):
        src = _single_file(src)
        out_is_dir = True
    if out_is_dir:
        stem = os.path.basename(src)
        if stem.endswith(".in"):
            stem = stem[:-3]
        dst = os.path.join(dst, stem + ".out")
    return src, dst


def main(argv=None):
    argv = sys.argv if argv is None else argv
    try:
        src, dst = _resolve(argv)
        with open(src, "rb") as handle:
            buf = handle.read()
    except OSError as exc:
        sys.stderr.write("word-counter: %s\n" % exc)
        return 1
    data = render(counts_of(buf))
    parent = os.path.dirname(dst)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(dst, "wb") as handle:
        handle.write(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
