# Brief: <name of the job>

A worker knows only what stands here and in the files it names. Write it in full.

- **Goal:** what is true when the job is done, and why someone wants it.
- **Context:** what was tried, what is decided, where to look (files, with paths).
- **Scope:** the files it may change. Everything else is read only.
- **Walls:** what it must not do, beyond the rules of the folder.
- **Done when:** the check that shows it (a test, a command and its expected output).
- **Branch:** `job/<name>`, in its own worktree. Keep the change under about 40 KB of diff; split bigger work.
- **Report to:** <manager>, in the format of `rules/report-format.md`, only when done or blocked.
