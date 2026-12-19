"""
Valid command lines for the function app (`apps.tool`), with what the function must get from each: values of every
kind, each flag in a spelling it can be typed in, the flags in any order among the positionals. Shared by the round
trip (the line as it is) and the fix lines (the line one mistake away).
"""
from .strategies import TEXT
from hypothesis import strategies as st
from kremy._scan import looks_like_flag


#* A word typed by place: anything that doesn't read as a flag (a negative number does not).
PLACED = TEXT.filter(lambda text: not looks_like_flag(text))
RATIOS = st.integers(min_value = -400, max_value = 400).map(lambda quarters: quarters / 4)


def _valued(form: str, value: str) -> st.SearchStrategy[list[str]]:
    """A flag and its value, as two words, or as one after `=`; one word when the value looks like a flag."""
    if looks_like_flag(value) or value == "":
        return st.just([f"{form}={value}"])
    return st.sampled_from([[form, value], [f"{form}={value}"]])


def _short_int(value: int) -> st.SearchStrategy[list[str]]:
    """`-n` and an int: apart, after `=`, or glued to its digits (`-n5`; not a negative one, which reads as a flag)."""
    spellings = [["-n", str(value)], [f"-n={value}"]]
    if value >= 0:
        spellings.append([f"-n{value}"])
    return st.sampled_from(spellings)


@st.composite
def tool_lines(draw: st.DrawFn, secrets: bool = True) -> tuple[list[list[str]], dict[str, object]]:
    """
    A valid line for `tool`, as its units (a positional's word, or a flag and its value: what a mistake is made in),
    and what `tool` must be given.

    Args:
        draw (st.DrawFn): Hypothesis's.
        secrets (bool): Whether the line may type the secret flags (`--key`, `--vault`).
    """
    expected: dict[str, object] = {
        "target": draw(PLACED), "count": 1, "rest": (), "name": "anon", "level": "low", "tags": [], "ratio": 0.5,
        "verbose": False, "key": "none", "vault": {}, "n": 0, "q": False,
        }
    placed = [expected["target"]]
    rest = draw(st.lists(PLACED, max_size = 3))
    if rest or draw(st.booleans()):
        expected["count"] = draw(st.integers(min_value = -50, max_value = 50))
        expected["rest"] = tuple(rest)
        placed += [str(expected["count"]), *rest]
    chunks: list[list[str]] = []
    if draw(st.booleans()):
        expected["name"] = draw(TEXT)
        chunks.append(draw(_valued("--name", str(expected["name"]))))
    if secrets and draw(st.booleans()):
        #* The secret by its long form or its short one, apart or after `=` (glued is for a one-letter int only: `-n5`).
        expected["key"] = draw(TEXT)
        key = str(expected["key"])
        chunks.append(draw(st.sampled_from([draw(_valued("--key", key)), draw(_valued("-k", key))])))
    if draw(st.booleans()):
        expected["level"] = draw(st.sampled_from(["low", "high"]))
        chunks.append(draw(_valued("--level", str(expected["level"]))))
    if draw(st.booleans()):
        expected["ratio"] = draw(RATIOS)
        chunks.append(draw(_valued("--ratio", str(expected["ratio"]))))
    #* A dict's pairs: a key (some text, no `=` in it: KEY=VALUE splits at the first, each once), its value anything.
    pairs = [] if not secrets else draw(st.lists(
        st.tuples(TEXT.filter(lambda key: key != "" and "=" not in key), TEXT),
        max_size = 3,
        unique_by = lambda pair: pair[0],                   # a key given twice is refused
        ))
    expected["vault"] = dict(pairs)
    chunks += [draw(_valued("--vault", f"{key}={value}")) for key, value in pairs]
    tags = draw(st.lists(TEXT, max_size = 3))
    expected["tags"] = tags
    chunks += [draw(_valued("--tags", tag)) for tag in tags]
    if draw(st.booleans()):
        expected["n"] = draw(st.integers(min_value = -99, max_value = 99))
        chunks.append(draw(_short_int(int(str(expected["n"])))))
    for name, word in (("verbose", "--verbose"), ("q", "-q")):
        if draw(st.booleans()):
            expected[name] = True
            chunks.append([word])
    #* The flags in any order, each put somewhere among the positionals (which keep theirs), never inside another.
    chunks = draw(st.permutations(chunks))
    units: list[list[str]] = [[str(word)] for word in placed]
    for chunk in chunks:
        units.insert(draw(st.integers(min_value = 0, max_value = len(units))), chunk)
    expected["tags"] = [unit[-1].removeprefix("--tags=") for unit in units if unit[0].startswith("--tags")]
    return units, expected
