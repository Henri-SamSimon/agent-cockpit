# Reports from one agent to another

Line 1, under 300 characters:

    status: done|partial|failed|blocked | <what happened> | needs manager: no | yes (<a few words>)

Then:

- `result:` one fact per line.
- `evidence:` what ran, how many passed and failed, the first failure in full.
- `refs:` commits, branches, paths that outlive the sender.
- `open:` questions, assumptions, what was not done or not checked. `open: none` when empty.

Cut words, never facts. Keep numbers, paths, commands and error texts exactly. Keep every "not", "only" and
"except". Say how sure you are: verified, read but not run, or not verified.
