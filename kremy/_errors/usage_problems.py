"""
A usage problem worded: its sentence by its kind (`--lod is not a flag of greet.py`), and its fix as a whole command
line (`fixes`).
"""
from .error_displays import RunContext, WordedProblem
from .fixes import (
    Edit,
    Fix,
    apply_edits,
    node_reached,
    positional_in_place,
    replace_value,
    replace_word,
    shell_line,
    split_list_is_read,
    word_index,
    )
from .hidden_secrets import (
    SECRET_PLACEHOLDER,
    Placeholder,
    fix_with_secrets_hidden,
    problem_word_with_secret_hidden,
    words_with_secrets_hidden,
    )
from .._spec import (
    REQUIRED,
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    Node,
    displayed_only,
    flag_form,
    forms_of,
    joined_with_and,
    without_trailing_underscore,
    )
from .._scan import UsageProblem, flag_table, is_switch, looks_like_flag, split_flag_word
from .._help import named_aliases, type_wording
from .._run.program import program_file_name


__all__ = [
    "command_name",
    "missing_flags_words",
    "sentence_and_fix",
    "usage_problem_line",
    ]


def usage_problem_line(problem: UsageProblem, context: RunContext) -> WordedProblem:
    """
    A usage problem worded (`--lod is not a flag of greet.py`), with its fix as a whole command line: the line typed,
    its word replaced (a value typed after `=` kept); a placeholder where the value is the user's to choose
    (`<name>`). None where which one was meant is the user's to say (`given_twice`), and none that would not read
    clean.
    """
    text, fix = sentence_and_fix(problem, context, alone = True)
    if fix.whole_line is not None:
        words: list[str] | None = list(fix.whole_line)
    else:
        words = apply_edits(context.argv, list(fix.edits)) if fix.edits else None
    node = node_reached(context, words, problem.node) if words is not None else None
    shown = (
        fix_with_secrets_hidden(context, problem.node, node, words)
        if words is not None and node is not None else None
        )
    if shown is None:
        return WordedProblem(text)
    typed = words_with_secrets_hidden(context, problem.node, list(context.argv), read_positionals = False)
    return WordedProblem(text, shell_line(context, shown), shell_line(context, typed))


def _bundle_words(fix: str) -> list[str]:
    """
    A bundle's fix as its words: the flags (`-q`, `-n`, or `-n=-x`), then the value as typed, one word even with spaces
    in it (`-q -n my file` is `-q`, `-n`, `my file`).
    """
    written: list[str] = []
    rest = fix
    while rest:
        head, _, tail = rest.partition(" ")
        if not (head.startswith("-") and (len(head) == 2 or head[2:3] == "=")):
            written.append(rest)
            break
        written.append(head)
        rest = tail
    return written


def sentence_and_fix(problem: UsageProblem, context: RunContext, *, alone: bool = False) -> tuple[str, Fix]:
    """
    A usage problem's sentence, by its kind, and its fix. `alone`: it is the line's only problem, so what is missing
    can be told whole, the required flags with the positionals.
    """
    spec, word, fix, start = problem.node, problem.word, problem.fix, problem.start
    command = command_name(context, spec)
    form = split_flag_word(word)[0] if word.startswith("-") else word
    #* The word in a sentence, a secret in it hidden: a flag's as typed (`-dry_run`), a value after `=` left out.
    whole = problem_word_with_secret_hidden(problem, context, word_index(problem, context))
    shown = whole.partition("=")[0] if whole.startswith("-") else whole
    match problem.kind:
        case "unknown_flag":
            text = f"{shown} is not a flag of {command}"
            if not fix:
                return text, Fix()
            #* No "did you mean": the fix line names the flag, and it is the line that is copied.
            written = _keep_value(spec, word, fix)
            return text, replace_word(problem, context, written, *_value_to_choose(problem, context, written))
        case "negated_switch":
            #* --no-verbose for the switch --verbose: the word is left out, never turned into its opposite.
            return f"{fix} is a switch, off unless typed: leave it out", replace_word(problem, context)
        case "dash_count":
            one_letter = not fix.startswith("--")
            rule = "has one letter, so it takes one dash" if one_letter else "is a word, so it takes two dashes"
            return f"{shown} {rule}", replace_word(problem, context, fix)
        case "bundled_value":
            #* -qn 3, -qn5, -qn=5: the switches are words of their own, and the value flag keeps its value after it.
            written = _bundle_words(fix)
            value_flag = next(word for word in reversed(written) if word.startswith("-") and word[1:2].isalpha())
            text = f"{whole}: {value_flag[:2]} takes a value, so it is a word of its own"
            if whole != word and not _holds_secrets(spec, value_flag[:2]):
                return text, Fix()                      # what was typed for a secret starts as a flag does: no fix shows it
            glued = written[-1] if written[-1] != value_flag else ""
            if glued and _holds_secrets(spec, value_flag[:2]) and _are_switches(glued, spec):
                return text, Fix()                      # -qpv x: as for a glued value, x may be the secret
            if written[-1] == value_flag:                   # -qn with no value after it: the value's placeholder
                written += _value_to_choose(problem, context, value_flag)
            return text, replace_word(problem, context, *written)
        case "glued_value":
            #* The value as typed, one word, even with spaces in it: never split again.
            flag_word, _, value = fix.partition(" ")
            replacement = (flag_word, value) if value else (flag_word,)
            text = f"{whole}: a flag's value is a word of its own"
            if whole != word and not _holds_secrets(spec, flag_word[:2]):
                return text, Fix()
            if value and _holds_secrets(spec, flag_word[:2]) and _are_switches(value, spec):
                #* -pq x: is q the secret, or a switch and x the secret? A fix line would show x in the second case.
                return text, Fix()
            return text, replace_word(problem, context, *replacement)
        case "switch_value":
            return (
                f"{shown} is a switch: typing it sets it, so it takes no value",
                replace_word(problem, context, fix),
                )
        case "help_value":
            return f"{shown} takes no value", replace_word(problem, context, form)
        case "missing_value":
            entry = flag_table(spec).get(form)
            aliases = named_aliases(spec)
            kind = type_wording(entry.annotation, short = True, aliases = aliases) if entry else "value"
            return f"{shown} needs a value", replace_word(problem, context, word, Placeholder(f"<{kind}>"))
        case "count_too_high":
            #* -lvvvv: the run of one letter is cut to three; the rest of the word stays.
            return f"{word}: -{problem.value} counts to three at most", replace_word(problem, context, fix)
        case "given_twice":
            entry = flag_table(spec).get(form)
            if isinstance(entry, Flag) and entry.kind == "count" and entry.short:
                return f"{shown} is typed twice: type it once, as -{entry.short * 2} to count two", Fix()
            return f"{shown} is typed twice: type it once", Fix()
        case "pair_no_equals":
            if _holds_secrets(spec, form):
                #* What was typed may be the key or the value: neither is written back, the pair left to the user.
                return f'{shown} needs KEY=VALUE: "{SECRET_PLACEHOLDER}" has no =', replace_value(
                    problem, context, Placeholder("<KEY=secret>"),
                    )
            return (
                f'{shown} needs KEY=VALUE: "{problem.value}" has no =',
                replace_value(problem, context, f"{problem.value}=VALUE"),
                )
        case "pair_no_key":
            if _holds_secrets(spec, form):
                return f'{shown} needs a key before the =: "={SECRET_PLACEHOLDER}"', replace_value(
                    problem, context, Placeholder("<KEY=secret>"),
                    )
            return (
                f'{shown} needs a key before the =: "{problem.value}"',
                replace_value(problem, context, f"KEY{problem.value}"),
                )
        case "pair_key_twice":
            return f'"{problem.value}" is typed twice for {shown}: type it once', Fix()
        case "too_few":
            names = fix.split()
            edits = [Edit(len(context.argv), 0, tuple(map(Placeholder, names)))]
            if alone:
                missing = missing_flags_words(spec, _required_flags_not_typed(spec, context.argv))
                names = [*names, *(" ".join(words) for words in missing)]
                end = context.argv.index("--") if "--" in context.argv else len(context.argv)
                edits.append(Edit(end, 0, tuple(word for words in missing for word in words), last = True))
            return f"{command} needs {joined_with_and(names)}", Fix(tuple(edits))
        case "too_many":
            fixed_positionals = [p for p in spec.positionals if not p.variadic]
            if not fixed_positionals:
                return f'{command} takes no arguments: "{whole}" is one too many', Fix()
            names = ", ".join(f"<{without_trailing_underscore(p.name)}>" for p in fixed_positionals)
            plural = "argument" if len(fixed_positionals) == 1 else "arguments"
            takes = f"takes at most {len(fixed_positionals)} {plural} ({names})"
            return f'{command} {takes}: "{whole}" is one too many', Fix()
        case "split_list":
            #* Its pieces made one word again; a secret's never shown (the fix line hides its place).
            secret = isinstance(spec, CommandSpec) and _is_secret_positional(spec, problem.value)
            shown_list = "the value typed" if secret else f'"{word}"'
            return (
                f"the shell split {shown_list} at its spaces: write it without them, or in quotes",
                Fix((Edit(problem.at, problem.moved, (fix,)),)) if split_list_is_read(spec, problem) else Fix(),
                )
        case "positional_as_flag":
            #* As the scanner found it: the name typed, with either number of dashes, is a positional's.
            assert isinstance(spec, CommandSpec)
            typed_name = form.lstrip("-")
            positional = next(p for p in spec.positionals if flag_form(p.name).lstrip("-") == typed_name)
            return (
                f"<{without_trailing_underscore(positional.name)}> is typed by place, never by name",
                Fix(whole_line = tuple(positional_in_place(
                    context = context,
                    spec = spec,
                    word = word,
                    positional = positional,
                    start = start,
                    ))),
                )
        case "flag_too_early":
            #* The flag (and its value) moved after the command, before any `--`: two edits, so it can be made with
            #* others; a problem made by hand has only the scanner's line.
            if problem.moved <= 0:
                return f"{shown} must come after the command", Fix(whole_line = problem.line)
            at = problem.at
            end = context.argv.index("--") if "--" in context.argv else len(context.argv)
            moved = tuple(context.argv[at:at + problem.moved])
            if problem.fix:
                #* A bundle (`-qn5`) moves as its flags, a word each (`-q -n 5`).
                moved = (*_bundle_words(problem.fix), *moved[1:])
            edits = (Edit(at, problem.moved), Edit(end, 0, moved, last = True))
            return f"{shown} must come after the command", Fix(edits)
        case "foreign_flag":
            #* Which command was meant is the user's to say: no fix line.
            owners = joined_with_and([command_name(context, path = tuple(owner.split())) for owner in problem.owners])
            return f"{shown} is a flag of {owners}, not of {command}", Fix()
        case "unknown_command":
            text = f'"{whole}" is not a command of {command}'
            return text, (Fix((Edit(problem.at, 1, (fix,)),)) if fix else Fix())
        case "disabled_plugin":
            #* Disabled, so nothing to type instead: the sentence (the scanner's) ends with what to fix.
            return fix, Fix()
        case "missing_command":
            #* The choice is the user's: the line with a placeholder where the command goes, as too_few has.
            names = ", ".join(displayed_only(spec.children)) if isinstance(spec, AppSpec | GroupSpec) else ""
            if not names:
                #* An app made only of plugins, every one disabled: nothing to choose from, and the help says why.
                return f"{command} has no command to run: every plugin is broken and disabled. See {command} --help", Fix()
            return f"{command} needs a command: {names}", Fix((Edit(problem.at, 0, (Placeholder(fix),)),))
        case "private_command":
            return f'"{word}" is a private method of {command}: it can\'t be run from the command line', Fix()


def missing_flags_words(node: Node, missing: list[Flag]) -> list[tuple[str, Placeholder]]:
    """What to type for flags that must be typed and weren't: each its form and its value's placeholder."""
    aliases = named_aliases(node)
    return [
        (flag.form, Placeholder(f"<{type_wording(flag.annotation, short = True, aliases = aliases)}>"))
        for flag in missing
        ]


def _required_flags_not_typed(node: Node, argv: tuple[str, ...]) -> list[Flag]:
    """The required flags no word of a line types, alone, with a value after `=`, or glued to one (`-n5`)."""
    words = [word for word in argv[:argv.index("--") if "--" in argv else len(argv)] if looks_like_flag(word)]
    typed = {split_flag_word(word)[0] for word in words} | {word[:2] for word in words}
    return [flag for flag in node.flags if flag.default is REQUIRED and typed.isdisjoint(forms_of(flag))]


def command_name(context: RunContext, node: Node | None = None, *, path: tuple[str, ...] | None = None) -> str:
    """
    The command as a sentence names it: the program's file name alone (`greet.py` for `python3 examples/greet.py`);
    for a group or a command of a class app, with its path, quoted (`"mycli deploy run"`).

    Args:
        context (RunContext): The run.
        node (Node | None): What the line reached (its path).
        path (tuple[str, ...] | None): A path given instead of `node`.
    """
    name = program_file_name(context.program)
    words = path if path is not None else (node.path if node is not None else ())
    return f'"{name} {" ".join(words)}"' if words else name


def _holds_secrets(node: Node, form: str) -> bool:
    """Whether the flag typed as `form` holds secrets (`dict[str, SecretStr]`)."""
    from .._values.bind import is_secret

    entry = flag_table(node).get(form)
    return entry is not None and is_secret(entry.annotation)


def _are_switches(letters: str, node: Node) -> bool:
    """Whether every letter is a switch's short name (`qv` of `-pqv`)."""
    table = flag_table(node)
    return all((entry := table.get(f"-{letter}")) is not None and is_switch(entry) for letter in letters)


def _is_secret_positional(spec: CommandSpec, name: str) -> bool:
    """Whether the positional named `name` holds a secret (`list[SecretStr]`)."""
    from .._values.bind import is_secret

    return any(positional.name == name and is_secret(positional.annotation) for positional in spec.positionals)


def _value_to_choose(problem: UsageProblem, context: RunContext, written: str) -> tuple[str, ...]:
    """
    The placeholder for the value of a flag a fix writes (in place of an unknown one, or out of a bundle: `-qn`), when
    none was typed with it: the line ended there, or the next word is no value (`--tims --name x`). Without it, whatever
    a fix line put next (another fix's `<name>`) would be read as its value.
    """
    entry = flag_table(problem.node).get(written)
    if entry is None or is_switch(entry) or "=" in written:
        return ()
    if problem.at >= 0:
        at = problem.at
    else:
        at = context.argv.index(problem.word) if problem.word in context.argv else -1
    following = context.argv[at + 1] if 0 <= at < len(context.argv) - 1 else None
    if following is not None and not looks_like_flag(following):
        return ()
    kind = type_wording(entry.annotation, short = True, aliases = named_aliases(problem.node))
    return (Placeholder(f"<{kind}>"),)


def _keep_value(node: Node, word: str, spelling: str) -> str:
    """A flag's spelling with the value typed after `=` kept (`--regoin=eu` is `--region=eu`), unless it is a switch."""
    _, equals, value = word.partition("=")
    entry = flag_table(node).get(spelling)
    if not equals or entry is None or is_switch(entry):
        return spelling
    return f"{spelling}={value}"
