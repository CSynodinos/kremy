"""
Each shell's completion script, for a command name: what `KREMY_COMPLETE=<shell> mycli` prints.

On TAB, a script runs the command once with `KREMY_COMPLETE=<shell>_complete` and `_KREMY_COMPLETE_WORDS` (the words
after the command's name through the word being completed, one a line), both set for that call only, and turns each
`kind<TAB>value<TAB>description` line it prints into the shell's own candidate: `plain` as it is, quoted as the shell
needs; `file` and `dir` the shell's own listing of the word being completed. Nothing printed, nothing offered.
"""
from typing import Final


__all__ = [
    "script_for",
    ]


_BASH: Final = r"""@FUNCTION@() {
    local IFS=$'\n' line=${COMP_LINE:0:COMP_POINT} word kind value raw current listing= open= head= cut= quote=1 i
    local -a words=()
    COMPREPLY=()
    #* COMP_WORDS splits a word at `=` and `:`: a piece with no blank before it in the line belongs to the word before
    line=${line#*"${COMP_WORDS[0]}"}
    for (( i = 1; i <= COMP_CWORD; i++ )); do
        word=${COMP_WORDS[i]}
        #* The word being completed ends at the cursor, which may be inside it
        (( i < COMP_CWORD )) || word=${line#"${line%%[![:blank:]]*}"}
        if [[ $line == [[:blank:]]* || ${#words[@]} -eq 0 ]]; then
            words+=("$word")
        else
            words[${#words[@]}-1]+=$word
        fi
        line=${line#"${line%%[![:blank:]]*}"}
        line=${line#"$word"}
    done
    raw=${words[${#words[@]}-1]}
    #* What readline replaces starts after the last `=` or `:`, or after a quote left open: a candidate loses what
    #* comes before it (`head`)
    [[ $word == *[!"$COMP_WORDBREAKS"]* ]] || word=
    #* At an `@` it starts with the `@` itself
    [[ ${raw%"$word"} != *@ ]] || word=@$word
    for (( i = 0; i < ${#word}; i++ )); do
        case $open${word:i:1} in
            \\ | \"\\) i=$(( i + 1 )) ;;
            \' | \") open=${word:i:1} head=${word:0:i} ;;
            \'\' | \"\") open= head=$cut ;;
            #* bash 3.2, macOS's, leaves the word whole in COMP_WORDS; readline replaces the same part of it
            [=:@])
                if (( BASH_VERSINFO < 4 )) && [[ $COMP_WORDBREAKS == *"${word:i:1}"* ]]; then
                    cut=${word:0:i+1}
                    [[ $cut != *@ ]] || cut=${word:0:i}
                    head=$cut
                fi ;;
        esac
    done
    words+=("${raw%"$word"}$head")
    #* A quoted or escaped word is read as the shell reads it, unless reading it could run something
    for i in "${!words[@]}"; do
        word=${words[i]}
        if [[ $word == *[\'\"\\]* && $word != *[\$\`\(\)\;\&\|\<\>]* ]]; then
            eval "words[i]=$word" 2> /dev/null ||
                eval "words[i]=$word\"" 2> /dev/null ||
                eval "words[i]=$word'" 2> /dev/null
        fi
    done
    head=${words[${#words[@]}-1]}
    unset "words[${#words[@]}-1]"
    current=${words[${#words[@]}-1]}
    while read -r line; do
        kind=${line%%$'\t'*} line=${line#*$'\t'} value=${line%%$'\t'*}
        case $kind in
            plain) COMPREPLY+=("${value#"$head"}") ;;
            file) listing=-f ;;
            dir) listing=-d ;;
        esac
    done < <(_KREMY_COMPLETE_WORDS="${words[*]}" KREMY_COMPLETE=bash_complete @COMMAND@ 2> /dev/null)
    if [[ $listing ]]; then
        compopt -o filenames 2> /dev/null && quote=0
        while read -r value; do
            #* What `filenames` does, where there is no compopt (bash 3.2): a folder ends in `/`
            (( ! quote )) || [[ ! -d $value ]] || value+=/
            COMPREPLY+=("${value#"$head"}")
        done < <(compgen $listing -- "$current")
    fi
    if (( quote )); then
        for i in "${!COMPREPLY[@]}"; do
            value=${COMPREPLY[i]}
            case $open in
                \') value=${value//\'/\'\\\'\'} ;;
                \") value=${value//\\/\\\\} value=${value//\"/\\\"} value=${value//\$/\\\$} value=${value//\`/\\\`} ;;
                *) printf -v value '%q' "$value" ;;
            esac
            COMPREPLY[i]=$value
        done
    fi
}

complete -o nosort -F @FUNCTION@ @COMMAND@ 2> /dev/null || complete -F @FUNCTION@ @COMMAND@
"""

_ZSH: Final = r"""#compdef @NAME@

@FUNCTION@() {
    #* The word being completed ends at the cursor, which may be inside it: $PREFIX
    local -a asked=("${(@Q)words[2,CURRENT-1]}" "${(Q)PREFIX}")
    local line listing joined="${(pj:\n:)asked}"
    local -a parts described plain
    for line in "${(@f)$(_KREMY_COMPLETE_WORDS=$joined KREMY_COMPLETE=zsh_complete @COMMAND@ 2> /dev/null)}"; do
        parts=("${(@ps:\t:)line}")
        case $parts[1] in
            plain)
                #* `_describe` reads `value:description`: a `:` in the value is escaped
                if [[ -n $parts[3] ]]; then
                    described+=("${parts[2]//:/\\:}:$parts[3]")
                else
                    plain+=("$parts[2]")
                fi ;;
            file) listing=file ;;
            dir) listing=dir ;;
        esac
    done
    (( $#described )) && _describe -V values described
    (( $#plain )) && compadd -V values -a plain
    [[ $listing == file ]] && _files
    [[ $listing == dir ]] && _files -/
    return 0
}

if [[ $zsh_eval_context[-1] == loadautofunc ]]; then
    @FUNCTION@ "$@"
else
    compdef @FUNCTION@ @COMMAND@
fi
"""

_FISH: Final = r"""function @FUNCTION@
    set -l current (commandline -ct | string unescape)
    set -l joined ''
    for word in (commandline -opc)[2..-1]
        set joined "$joined$word"\n
    end
    for line in (_KREMY_COMPLETE_WORDS="$joined$current" KREMY_COMPLETE=fish_complete @COMMAND@ 2> /dev/null)
        set -l parts (string split \t -- $line)
        switch $parts[1]
            case plain
                printf '%s\t%s\n' $parts[2] $parts[3]
            case file
                __fish_complete_path "$current"
            case dir
                __fish_complete_directories "$current"
        end
    end
end

complete -c @COMMAND@ -f -a '(@FUNCTION@)'
"""

_SCRIPTS: Final = {"bash": _BASH, "zsh": _ZSH, "fish": _FISH}


def _quote_for_posix(text: str) -> str:
    """`text` in single quotes, for bash and zsh: a quote inside is closed, escaped and opened again."""
    return "'" + text.replace("'", "'\\''") + "'"


def _quote_for_fish(text: str) -> str:
    """`text` in single quotes, for fish: a backslash and a quote inside are escaped."""
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


_QUOTE: Final = {"bash": _quote_for_posix, "zsh": _quote_for_posix, "fish": _quote_for_fish}


def script_for(shell: str, command: str) -> str:
    """
    The script that completes `command` in `shell`, to be read by `eval` or `source`.

    Args:
        shell (str): `bash`, `zsh` or `fish`; another raises `KeyError`.
        command (str): The command's name as the user types it (`mycli`), quoted in the script, never refused.
    """
    if shell not in _SCRIPTS:
        raise KeyError(f"no completion script for the shell {shell!r}: bash, zsh or fish")
    #* The function's name is the command's, made a name every shell accepts and, short of one that spells the code
    #* out, no other command's: a character it can't hold is its code (`my-cli` gives `_my_2d_cli_kremy_complete`).
    function = "_" + "".join(
        char if char.isascii() and (char.isalnum() or char == "_") else f"_{ord(char):x}_" for char in command
        )
    return (
        _SCRIPTS[shell]
        .replace("@FUNCTION@", function + "_kremy_complete")
        .replace("@NAME@", command)
        .replace("@COMMAND@", _QUOTE[shell](command))
        )
