"""
Valid command lines for the fuzz apps (`apps.tool`, `apps.lists`, `apps.Shop`), with what the function must get from
each: values of every kind, a positional's items in brackets, each flag in a spelling it can be typed in, the flags in
any order among the positionals. Shared by the round trip (the line as it is) and the fix lines (the line one mistake
away).
"""
from .strategies import TEXT
from hypothesis import strategies as st
from kremy._scan import looks_like_flag


#* A word typed by place: anything that doesn't read as a flag (a negative number does not).
PLACED = TEXT.filter(lambda text: not looks_like_flag(text))
RATIOS = st.integers(min_value = -400, max_value = 400).map(lambda quarters: quarters / 4)


#* An item of a bracketed word: text with no comma or bracket in it, and no space around it (an item is read without).
ITEM = TEXT.filter(lambda text: text != "" and text == text.strip() and not any(char in text for char in ",[]"))


def bracketed_word(draw: st.DrawFn, items: list[str]) -> str:
    """Items written as one word in brackets, split by commas, a space after each now and then (`[1, 2]`)."""
    return "[" + "".join(
        f"{item}{draw(st.sampled_from([',', ', ']))}" if index < len(items) - 1 else item
        for index, item in enumerate(items)
        ) + "]"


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


@st.composite
def shop_lines(draw: st.DrawFn) -> tuple[list[str], tuple[str, dict[str, object]], str]:
    """
    A valid line for the class app (`apps.Shop`): a command's path, its values, the flags of every layer on the path
    after it in any order (the app's before the path too), what the command must be given, and what it prints.
    """
    region, loud, token = draw(st.sampled_from(["eu", "us"])), draw(st.booleans()), draw(TEXT)
    app_flags: list[list[str]] = [draw(_valued("--region", region))]
    if loud:
        app_flags.append([draw(st.sampled_from(["--loud", "-l"]))])
    app_flags.append(draw(_valued("--token", token)))
    path = draw(st.sampled_from([
        "status", "deploy run", "deploy rollback", "deploy unlock", "deploy scale", "deploy canary promote",
        ]))
    placed: list[str] = []
    flags: list[list[str]] = []
    printed, dry_run = "", False
    expected: dict[str, object] = {"region": region, "loud": loud, "token": token}
    if path == "status":
        printed = f"status of {region}\n"
    else:
        dry_run = draw(st.booleans())
        if dry_run:
            flags.append(["--dry-run"])
        flags.append(draw(_valued("--signing-key", draw(TEXT))))
    if path == "deploy run":
        target, replicas = draw(PLACED), draw(st.integers(min_value = -9, max_value = 99))
        placed = [target, str(replicas)]
        expected = {"target": target, "replicas": replicas, "dry_run": dry_run}
    elif path == "deploy rollback":
        version = draw(st.integers(min_value = -9, max_value = 99))
        #* By place, or by name (a plain positional may be): a negative number by place reads as a flag.
        by_name = version < 0 or draw(st.booleans())
        flags += [draw(_valued("--version", str(version)))] if by_name else []
        placed = [] if by_name else [str(version)]
        expected = {"version": version}
    elif path == "deploy unlock":
        password, tries = draw(PLACED), draw(st.integers(min_value = -9, max_value = 99))
        placed = [password]
        flags.append(draw(_valued("--tries", str(tries))))
        expected = {"password": password, "tries": tries}
    elif path == "deploy scale":
        sizes = draw(st.lists(st.integers(min_value = -9, max_value = 99), max_size = 3))
        placed = [bracketed_word(draw, [str(size) for size in sizes])]
        expected = {"sizes": sizes, "pair": (0, "none")}
        if draw(st.booleans()):
            number, name = draw(st.integers(min_value = -9, max_value = 99)), draw(ITEM)
            expected["pair"] = (number, name)
            word = bracketed_word(draw, [str(number), name])
            #* By place or by name.
            if draw(st.booleans()):
                placed.append(word)
            else:
                flags.append(draw(_valued("--pair", word)))
    elif path == "deploy canary promote":
        percent, step = draw(st.integers(min_value = 0, max_value = 100)), draw(st.integers(min_value = 0, max_value = 9))
        placed = [str(step)]
        flags.append(draw(_valued("--percent", str(percent))))
        expected = {"percent": percent, "step": step}
    #* The app's flags before the path or after the command, each; the rest after it, in any order.
    before = [chunk for chunk in app_flags if draw(st.booleans())]
    flags += [chunk for chunk in app_flags if chunk not in before]
    after = draw(st.permutations(flags))
    argv = [*[word for chunk in before for word in chunk], *path.split(), *placed]
    argv += [word for chunk in after for word in chunk]
    return argv, (path, expected), printed



@st.composite
def lists_lines(draw: st.DrawFn) -> tuple[list[list[str]], dict[str, object]]:
    """
    A valid line for `lists`, as its units (a positional's word, or a flag and its value) and what `lists` must be
    given: each positional's items in brackets, `names` and `modes` by place or by name (after `=` or apart).
    """
    counts = draw(st.lists(st.integers(min_value = -99, max_value = 99), max_size = 4))
    number, text = draw(st.integers(min_value = -99, max_value = 99)), draw(ITEM)
    expected: dict[str, object] = {
        "counts": counts, "point": (number, text), "names": set[str](), "modes": (), "q": False,
        }
    units: list[list[str]] = [
        [bracketed_word(draw, [str(count) for count in counts])],
        [bracketed_word(draw, [str(number), text])],
        ]
    named: list[list[str]] = []
    names_by_place = False
    if draw(st.booleans()):
        names = draw(st.lists(ITEM, max_size = 3))
        expected["names"] = set(names)
        word = bracketed_word(draw, names)
        names_by_place = draw(st.booleans())
        (units if names_by_place else named).append([word] if names_by_place else draw(_valued("--names", word)))
    if draw(st.booleans()):
        modes = draw(st.lists(st.sampled_from(["low", "high"]), max_size = 3))
        expected["modes"] = tuple(modes)
        word = bracketed_word(draw, modes)
        #* By place only after names by place: Python fills the positionals in order.
        by_place = names_by_place and draw(st.booleans())
        (units if by_place else named).append([word] if by_place else draw(_valued("--modes", word)))
    if draw(st.booleans()):
        expected["q"] = True
        named.append(["-q"])
    for chunk in draw(st.permutations(named)):
        units.insert(draw(st.integers(min_value = 0, max_value = len(units))), chunk)
    return units, expected
