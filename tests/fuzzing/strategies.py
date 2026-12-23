"""
Command lines for the fuzz tests: words an app knows (its flags, its commands, values of its types), the same words one
mistake away (a letter off, a dash too many, a value glued on or after `=`), and anything at all, mixed in any order.
Most bugs are a step from a valid line, so most words are near ones.
"""
from hypothesis import strategies as st

from .apps import SECRET_MARK


#* Text a user might type: no control characters (a terminal can't send them as a word) and no lone surrogates.
TEXT: st.SearchStrategy[str] = st.text(
    alphabet = st.characters(blacklist_categories = ("Cs", "Cc")),
    max_size = 8,
    )
#* A positional's word in brackets as it is typed, and mistyped: its items (some empty, some not of its type), without
#* the brackets or one of them, and split by the shell at a space (`[1,` then `2]`).
BRACKETED: st.SearchStrategy[str] = st.one_of(
    st.lists(st.sampled_from(["1", "-2", "", " ", "x", "low", "high", "a b", "S3CR3T"]), max_size = 4).flatmap(
        lambda items: st.sampled_from([
            f"[{','.join(items)}]", f"[{', '.join(items)}]", ",".join(items), f"[{','.join(items)}", f"{','.join(items)}]",
            ])
        ),
    st.sampled_from(["[", "]", "[]", "[,]", "[1,", "2]", "[1", "x]", ",", "[low,", "high]", "[[1]]"]),
    )
#* A value of every shape a command line meets: numbers (negative, float-like), words, dashes alone, empty, brackets.
VALUES: st.SearchStrategy[str] = st.one_of(
    st.integers(min_value = -1000, max_value = 1000).map(str),
    st.floats(allow_nan = False, allow_infinity = False, width = 32).map(lambda number: f"{number:g}"),
    st.sampled_from(["", "-", "--", "=", "x", "low", "high", "eu", "us", "a b", "-x", "--x", "1e3", "0x10", "nan"]),
    TEXT,
    BRACKETED,
    )
SECRETS: st.SearchStrategy[str] = st.sampled_from(["", "-", "1", "x="]).map(lambda tail: f"{SECRET_MARK}{tail}")


def _misspelled(word: str) -> st.SearchStrategy[str]:
    """A word with one mistake: a letter dropped, doubled or swapped, a dash added or taken off, `_` for `-`."""
    def mistakes(index: int) -> list[str]:
        letters = word[index:index + 1]
        found = [word[:index] + word[index + 1:], word[:index] + letters + word[index:], word.replace("-", "_", 1)]
        if index + 1 < len(word):
            found.append(word[:index] + word[index + 1] + word[index] + word[index + 2:])
        found += [f"-{word}", word[1:] if word.startswith("-") else word]
        return [mistake for mistake in found if mistake]

    return st.integers(min_value = 0, max_value = max(len(word) - 1, 0)).flatmap(
        lambda index: st.sampled_from(mistakes(index))
        )


def words_near(known: list[str]) -> st.SearchStrategy[str]:
    """
    A word of these, one of them misspelled, one with a value after `=` or glued on, or any word at all.

    Args:
        known (list[str]): The app's words: its flags and commands.
    """
    exact = st.sampled_from(known)
    return st.one_of(
        exact,
        exact,
        exact.flatmap(_misspelled),
        st.tuples(exact, VALUES).map(lambda pair: f"{pair[0]}={pair[1]}"),
        st.tuples(exact, VALUES).map(lambda pair: f"{pair[0]}{pair[1]}"),
        VALUES,
        SECRETS,
        )


def bundles(letters: str) -> st.SearchStrategy[str]:
    """
    A bundle of short flags (`-qn`, `-qn5`, `-nq=3`): two to four of these letters, maybe a value after.

    Args:
        letters (str): The app's short flags' letters.
    """
    return st.tuples(
        st.lists(st.sampled_from(list(letters)), min_size = 2, max_size = 4),
        st.sampled_from(["", "5", "=5", "=-1", "x", "=x=y"]),
        ).map(lambda parts: "-" + "".join(parts[0]) + parts[1])


def secret_pairs(forms: list[str]) -> st.SearchStrategy[list[str]]:
    """
    A secret flag (or its form one mistake away) and a secret, as two words or one (`--key S3CR3T`, `--ky=S3CR3T`,
    `-kS3CR3T`): typed often, so a secret written back is found by the lines made, not only by the examples.

    Args:
        forms (list[str]): The secret flags' forms (`--key`, `-k`).
    """
    form = st.sampled_from(forms).flatmap(lambda chosen: st.one_of(st.just(chosen), _misspelled(chosen)))
    return st.tuples(form, SECRETS, st.sampled_from(["apart", "=", "glued"])).map(
        lambda parts: [parts[0], parts[1]] if parts[2] == "apart"
        else [f"{parts[0]}={parts[1]}"] if parts[2] == "=" or parts[0].startswith("--")
        else [f"{parts[0]}{parts[1]}"]
        )


#* Anything a process can be given: any text (control characters too: `app $'a\nb'` sends one), and bytes that are no
#* UTF-8, as Python hands them over (`surrogateescape`).
WILD: st.SearchStrategy[str] = st.one_of(
    st.text(alphabet = st.characters(blacklist_characters = "\x00", blacklist_categories = ("Cs",)), max_size = 30),
    st.binary(max_size = 12)
    .filter(lambda raw: b"\x00" not in raw)
    .map(lambda raw: raw.decode("utf-8", "surrogateescape")),
    )


def argv_near(
    known: list[str],
    letters: str = "",
    secret_forms: list[str] | None = None,
    max_size: int = 8,
    ) -> st.SearchStrategy[list[str]]:
    """
    A command line of words near these (`words_near`), short-flag bundles of these letters, values, a secret flag and
    its secret now and then, and now and then a word from anywhere (`WILD`).

    Args:
        known (list[str]): The app's words: its flags and commands.
        letters (str): The letters of its short flags, for bundles.
        secret_forms (list[str] | None): Its secret flags' forms, for `secret_pairs`.
        max_size (int): The most words (a secret pair counts as one).
    """
    words: list[st.SearchStrategy[str]] = [words_near(known), VALUES, WILD]
    if letters:
        words.append(bundles(letters))
    chunk = st.one_of(*words).map(lambda word: [word])
    if secret_forms:
        chunk = st.one_of(chunk, chunk, secret_pairs(secret_forms))
    return st.lists(chunk, max_size = max_size).map(lambda chunks: [word for words_of in chunks for word in words_of])


#* A long line, for what only a long one shows (a fix line rebuilt from hundreds of words).
LONG_ARGV: st.SearchStrategy[list[str]] = st.lists(
    st.sampled_from(["a", "-q", "--tims", "1", "x=y", "--"]),
    min_size = 100,
    max_size = 400,
    )
