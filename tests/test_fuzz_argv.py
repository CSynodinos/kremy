"""
Any command line at all, near valid or not, ends in the app's result or a usage error in kremy's shape: never a
traceback, the same outcome twice, a secret never written back, every `write:` line one that reads clean
(`fuzzing.oracles`). The apps are `fuzzing.apps`: a function app with a value of every kind, one whose positionals are
typed in brackets, a class app with a group in a group.
"""
import pytest

pytest.importorskip("hypothesis")

from hypothesis import example, given, strategies as st

from kremy import Main
from fuzzing.apps import Shop, lists, tool
from fuzzing.oracles import SecretSpots, check_run
from fuzzing.strategies import LONG_ARGV, SECRETS, argv_near, words_near


TOOL = Main(tool)
SHOP = Main(Shop)
LISTS = Main(lists)

TOOL_WORDS = [
    "--target", "--count", "--name", "--level", "--tags", "--ratio", "--verbose", "--key", "-k", "--vault", "-n", "-q",
    "--help", "--",
    ]
TOOL_SECRETS = SecretSpots(flags = ("--key", "--vault"), pairs = ("--vault",), short = "k", switches = "q")
LISTS_WORDS = ["--names", "--modes", "--counts", "--point", "-q", "--help", "--"]
SHOP_WORDS = [
    "status", "deploy", "run", "rollback", "canary", "promote", "--region", "--loud", "-l", "--token", "--dry-run",
    "--percent", "--target", "--replicas", "--version", "--step", "unlock", "--signing-key", "--tries", "--help",
    "--help-all", "--", "scale", "--sizes", "--pair",
    ]
SHOP_SECRETS = SecretSpots(
    flags = ("--token", "--signing-key"),
    short = "k",
    switches = "l",
    positional_after = ("deploy", "unlock"),
    valued = ("--region", "--token", "--signing-key", "-k", "--percent", "--tries"),
    unvalued = ("--loud", "-l", "--dry-run"),
    )
#* Lines that reach `deploy unlock`, its password among flags (the app's before the path or after it, the group's and
#* the command's after it, misspelled now and then) and words near the app's: where a positional secret may leak.
UNLOCK_ARGV = st.tuples(
    argv_near(["--loud", "-l", "--region", "eu", "--regin"], max_size = 2),
    st.lists(st.one_of(
        st.sampled_from(["--tries", "2", "--tris", "--dry-run", "--dryrun", "-l", "--loud", "--", "x"]),
        words_near(SHOP_WORDS),
        ), max_size = 4),
    st.integers(min_value = 0, max_value = 4),
    SECRETS,
    ).map(lambda parts: [*parts[0], "deploy", "unlock", *parts[1][:parts[2]], parts[3], *parts[1][parts[2]:]])


@pytest.mark.fuzz
@given(argv = argv_near(TOOL_WORDS, letters = "nqk", secret_forms = ["--key", "-k", "--vault"]))
@example(argv = ["--key", "S3CR3T", "--tims", "2"])
@example(argv = ["a", "-qnS3CR3T"])
@example(argv = ["--ky", "S3CR3T"])
@example(argv = ["-qn5=3"])
@example(argv = ["--", "--"])
@example(argv = ["a", "-qk=S3CR3T", "--tims", "2"])
@example(argv = ["a", "--vault", "S3CR3T"])
@example(argv = ["a", "--vault", "db=S3CR3T", "--nme", "x"])
@example(argv = ["a", "--tags"])
@example(argv = ["--target", "--count", "--key", "--", "--target"])         # -- is no value of --key: never masked
def test_any_line_of_a_function_app(argv: list[str]) -> None:
    check_run(TOOL, argv, program = "app", secrets = TOOL_SECRETS)


@pytest.mark.fuzz
@given(argv = argv_near(SHOP_WORDS, letters = "lk", secret_forms = ["--token", "--signing-key", "-k"]))
@example(argv = ["--token", "S3CR3T", "deploy", "rn"])
@example(argv = ["deploy", "run", "--token=S3CR3T", "--regin", "us"])
@example(argv = ["deploy", "canary"])
@example(argv = ["-ll", "status"])
@example(argv = ["dploy", "unlock", "S3CR3T"])
@example(argv = ["deploy", "unlck", "S3CR3T", "--tris", "2"])
@example(argv = ["dploy", "run", "x", "--signing-key", "S3CR3T"])
@example(argv = ["status", "-kS3CR3T"])                                      # glued to another command's secret flag
@example(argv = ["-kS3CR3T", "deploy", "run", "x"])
@example(argv = ["status", "-lkS3CR3T"])
@example(argv = ["SAS", "--token", "status"])                               # the secret's text is a command's too
@example(argv = ["--", "--token", "S3CR3T"])                                # after --, no flag: no secret
@example(argv = ["deploy", "scale", "1,,2", "--pair", "3,x", "--loud"])
@example(argv = ["--region", "eu", "deploy", "scale", "[1,", "2]", "--pair=[3,", "x]"])
@example(argv = ["deploy", "scale", "[1,x]", "[a,b]"])
def test_any_line_of_a_class_app(argv: list[str]) -> None:
    check_run(SHOP, argv, program = "shop", secrets = SHOP_SECRETS)


@pytest.mark.fuzz
@given(argv = UNLOCK_ARGV)
@example(argv = ["--loud", "deploy", "unlock", "S3CR3T", "--tris", "2"])
@example(argv = ["deploy", "unlock", "--tries", "2", "S3CR3T", "x"])
@example(argv = ["deploy", "unlock", "S3CR3T", "--PAR"])                    # --password guessed, with no value
@example(argv = ["deploy", "unlock", "S3CR3T", "--PAR", "2"])               # --password guessed, with a value
def test_a_secret_positional_is_never_written_back(argv: list[str]) -> None:
    check_run(SHOP, argv, program = "shop", secrets = SHOP_SECRETS)


@pytest.mark.fuzz
@given(argv = LONG_ARGV)
def test_a_long_line(argv: list[str]) -> None:
    check_run(TOOL, argv, program = "app", secrets = TOOL_SECRETS)


@pytest.mark.fuzz
@given(argv = argv_near(LISTS_WORDS, letters = "q"))
@example(argv = ["a", "[1,x]"])
@example(argv = ["[1,,x]", "[1,a]"])
@example(argv = ["1,,2", "1,a"])
@example(argv = ["[1,", "2]", "[3,", "a]", "--names", "[a,", "b]"])
@example(argv = ["[1,", "2]", "3,a", "--names=[a,,b]"])
@example(argv = ["[]", "[1,a]", "--modes", "low,,high"])
def test_any_line_of_an_app_typed_in_brackets(argv: list[str]) -> None:
    check_run(LISTS, argv, program = "app")
