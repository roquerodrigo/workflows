Write every comment in the language of the README of this repository.

What has to be fixed is always an inline comment, because only those count for the result. When the problem is outside the diff, comment on the changed line closest to its cause. Never run `gh pr comment`.

End with the result, also when there is nothing to fix:

1. Write a summary of one to three sentences to `{directory}/summary.md` with the Write tool: what was reviewed and what is left to fix, if anything.
2. Run `pr-review conclude {directory}/summary.md`. It requests changes while a conversation you started is unresolved, and approves otherwise. The review is not finished until this command succeeds.
