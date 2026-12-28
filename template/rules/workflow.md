# From an idea to merged work

1. **Spec.** The manager writes down what is wanted and how one can tell it is there (`briefs/worker-brief.md`).
2. **Build.** A worker does it on its own branch, in its own worktree, by `rules/karpathy.md`.
3. **Test.** The tests come with the change and pass on the committed state.
4. **Critic.** `python3 tools/review.py <branch> --brief <file>` asks a fresh `claude` that has seen nothing but the
   brief and the diff. It answers PASS, FIX or STOP.
5. **Merge.** `python3 tools/merge.py <branch>` merges only when the tests pass on that exact commit and the critic
   passed that exact commit.
6. **Live check.** Look at the result where it is used. Green tests are not the same as working.
7. **Way back.** Every step can be undone: here `git revert -m 1 <merge commit>`. If there is no way back, ask first.

## Lean review

- **One full review per change.** No second critic to be sure.
- **Only serious findings block:** a security hole, lost data, money, a message to a person, no way back, failing
  tests, or not what the brief asked for. Everything else goes on a follow-up list that someone owns.
- **After a fix, the next round looks at the fix.** An old line blocks only if it is serious.
- **Loops stop by a budget.** A branch has a fixed number of rounds (`tools/gate.json`). When they are used up, the
  job is parked and reported. A new branch name for the same work is a trick, not a way out.
