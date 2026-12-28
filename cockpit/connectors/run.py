"""One way to run another program: a list of words, a time limit, no shell, no input."""
import os
import subprocess


class RunError(RuntimeError):
    """The program is missing, too slow, or ended with an error. The text says which."""

    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


def run(words, limit=10, cwd=None, **env):
    """What the program printed. `env` adds to the environment, for example LC_ALL="C" for a text that is read by its words."""
    try:
        done = subprocess.run(words, capture_output=True, text=True, errors="replace", timeout=limit, cwd=cwd, stdin=subprocess.DEVNULL,
                              env=dict(os.environ, **env))
    except FileNotFoundError:
        raise RunError(f"{words[0]} was not found") from None
    except subprocess.TimeoutExpired:
        raise RunError(f"{os.path.basename(words[0])} gave no answer in {limit} seconds") from None
    except OSError as error:
        raise RunError(f"{words[0]}: {error.strerror}") from None
    if done.returncode:
        last = (done.stderr.strip().splitlines() or [""])[-1]
        raise RunError(f"{os.path.basename(words[0])} ended with {done.returncode}" + (f": {last}" if last else ""), done.returncode)
    return done.stdout
