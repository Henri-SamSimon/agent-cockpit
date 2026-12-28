# Four rules for writing code

After Andrej Karpathy's notes on how coding agents go wrong, collected in
[multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) (MIT).
The wording here is our own. For a trivial edit, use judgment.

1. **Think first.** Say what you assume. When a request can mean two things, name both and say which you take.
   When there is a simpler way than the one asked for, say so.
2. **Simplest code that works.** No feature, option or layer nobody asked for, no handling of errors that cannot
   happen. If 200 lines could be 50, write 50.
3. **Surgical changes.** Every changed line comes from the request. Keep the style that is there. Remove only what
   your own change left unused; report other dead code instead of removing it.
4. **A check for every goal.** A bug: first a test that shows it, then the fix. A rework: the tests pass before and
   after. Several steps: one check per step. Go on until the checks pass.
