"""PreToolUse hook for Bash: refuse the commands that go around the gates or cannot be undone.

It reads the command as text. That catches mistakes, not a determined way around it (a script that runs git,
an alias): the merge gate and the branch protection of your host are the walls, this is the seatbelt.
"""
import json
import os
import re
import shlex
import sys

PROTECTED = {"main", "master", "HEAD", "@"}      # HEAD may be main; name the branch instead
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "$"}
# commands that run another command: {name: the options that take a value}
WRAPPERS = {"env": {"-u", "-C", "--unset", "--chdir"}, "nice": {"-n"}, "time": {"-o", "-f"}, "caffeinate": {"-t", "-w"},
            "xargs": {"-n", "-P", "-I", "-L", "-d", "-E", "-s", "-a", "-J", "-R"}, "timeout": {"-s", "-k", "--signal", "--kill-after"},
            "exec": {"-a"}, "command": set(), "nohup": set()}
HEREDOC = re.compile(r"<<(-?)[ \t]*(\\?)(['\"]?)([A-Za-z_]\w*)\3")
SHELL = re.compile(r"(?:^|[\s|;&(/])(?:ba|z|da)?sh(?![\w./-])")


def split(command):
    """(the command without the text of its here-documents, the commands inside $(...) and backticks).

    A here-document stays when its line starts a shell: then its text is run. Quotes decide what counts:
    in single quotes nothing is run, in double quotes only $(...) and backticks are.
    """
    kept, inner, stack, waiting, at, line = "", [], [], [], 0, 0
    while at < len(command):
        char, top = command[at], stack[-1][0] if stack else ""
        step = 1
        if top == "'":
            if char == "'":
                stack.pop()
        elif char == "\\":
            step = 2
        elif char == "`" and top == "`" or char == ")" and top == "(" or char == '"' and top == '"':
            _, start = stack.pop()
            if start is not None:
                inner.append(kept[start:])
        elif command.startswith("$(", at):
            stack.append(("(", len(kept) + 2))
            step = 2
        elif char == "`":
            stack.append(("`", len(kept) + 1))
        elif top != '"':
            doc = HEREDOC.match(command, at) if char == "<" and command[at - 1:at] != "<" else None
            if char in "'\"(":
                stack.append((char, None))
            elif doc:
                waiting.append(doc)
                step = len(doc.group())
            elif char == "#" and command[at - 1:at] in ("", " ", "\t", "\n", ";"):
                step = (command + "\n").index("\n", at) - at
        kept += command[at:at + step]
        at += step
        if char == "\n" and top not in ("'", '"'):
            run = SHELL.search(kept[line:-1])
            for doc in waiting:
                end = re.compile(("^\t*" if doc[1] else "^") + doc[4] + "$", re.M).search(command, at)
                if not end or run:      # no end, or a shell reads it: it stays and is checked as commands
                    continue
                if not doc[2] and not doc[3]:      # without quotes the shell runs what $(...) in the text says
                    inner += split('"' + command[at:end.start()].replace('"', " ") + '"')[1]
                at = end.end() + 1
            waiting, line = [], len(kept)
    return kept, inner


def check(command):
    """Why the command is refused, or None."""
    command, inner = split(command)
    reason = next(filter(None, map(check, inner)), None)
    if reason:
        return reason
    text = command.replace("\\\n", " ").replace("\n", " ; ").replace("`", " ; ")
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""      # the lines are joined: a "#" must not hide what follows it
        tokens = list(lexer)
    except ValueError:      # quotes that do not close: read it word by word
        tokens = text.split()
    words, target = [], False
    for token in [*tokens, ";"]:
        operator = bool(token) and set(token) <= set("();<>|&")
        if operator and set(token) & set("<>") and "(" not in token:      # a redirect does not end the command
            target = True
            if words and words[-1].isdigit():
                words.pop()
        elif target and not operator:
            target = False      # the file of the redirect
        elif operator:
            target = False
            reason = _one(words)
            if reason:
                return reason
            words = []
        else:
            words.append(token)
    return None


def _one(words):
    """One simple command."""
    while words:
        first = os.path.basename(words[0])
        if first in KEYWORDS or words[0].startswith("-") or "=" in words[0].split("/")[0]:
            words = words[1:]
        elif first in WRAPPERS:
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2 if words[0] in WRAPPERS[first] else 1:]
            if first == "timeout":
                words = words[1:]      # how long
        else:
            break
    if not words:
        return None
    name, rest = os.path.basename(words[0]), words[1:]
    short = "".join(w[1:] for w in rest if w.startswith("-") and not w.startswith("--"))
    if name in ("sudo", "doas"):
        return "no sudo: a session does not act as the administrator"
    if name in ("sh", "bash", "zsh"):
        return next((check(rest[i + 1]) for i, w in enumerate(rest[:-1]) if w.startswith("-") and w.endswith("c")), None)
    if name == "eval":
        return check(" ".join(rest))
    if name == "rm" and ("r" in short or "R" in short or "--recursive" in rest) and ("f" in short or "--force" in rest):
        return "no rm -rf: move it to _to_delete/ instead"
    if name == "find":
        return next((_one(rest[i + 1:]) for i, w in enumerate(rest) if w in ("-exec", "-execdir")), None)
    if name == "gh":
        plain = [w for i, w in enumerate(rest) if not w.startswith(("-R", "--repo")) and rest[i - 1:i] not in (["-R"], ["--repo"])]
        if plain[:2] == ["pr", "merge"] or plain[:1] == ["api"] and any("/merge" in w for w in plain):
            return "no merge by hand: use tools/merge.py"
    if name == "git":
        return _git(rest)
    return None


def _git(words):
    while words and words[0].startswith("-"):      # git's own options before the subcommand
        words = words[2:] if words[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else words[1:]
    if not words:
        return None
    sub, rest = words[0], words[1:]
    if sub == "merge" and "--abort" not in rest:
        return "no merge by hand: use tools/merge.py (to bring a branch up to date: git rebase main)"
    if sub != "push":
        return None
    short = "".join(w[1:] for w in rest if w.startswith("-") and not w.startswith("--"))
    named = [w for w in rest if not w.startswith("-")]      # the remote, then the branches
    if "f" in short or any(w.startswith("--force") or w == "--mirror" for w in rest) or any(w.startswith("+") for w in named):
        return "no force push: it can destroy what others wrote"
    if "--all" in rest or "--branches" in rest or len(named) < 2:
        return "name the branch: git push <remote> <branch>"
    for spec in named[1:]:
        if spec.split(":")[-1].removeprefix("refs/").removeprefix("heads/") in PROTECTED:
            return "no push to the main branch: push a branch and let tools/merge.py bring it in"
    return None


def main():
    try:
        event = json.load(sys.stdin)
        command = event["tool_input"]["command"] if event.get("tool_name") == "Bash" else ""
        reason = check(command)
    except Exception as error:      # what cannot be read is not let through
        reason = f"the guard could not read the call ({type(error).__name__})"
    if reason:
        print(f"Refused by hooks/guard.py: {reason}", file=sys.stderr)
        return 2      # exit code 2 blocks the tool call
    return 0


if __name__ == "__main__":
    sys.exit(main())
