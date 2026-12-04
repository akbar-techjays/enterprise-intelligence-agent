# Example: what Phase E does after a merge

A simulated merge into the notification service adds bulk sending through Kafka
([the-change.diff](the-change.diff)). The repository is a scratch copy; the real `data/` repository was not
changed.

1. `changes.py plan` found 3 changed files (all cited by the card), a new dependency (`kafka-python`), new
   infrastructure (`kafka`), a new endpoint and two new settings. Its decision was **update**.
2. The update step (`/capture-system --update --auto`, run by an agent standing in for the CI job):
   - moved 5 citations whose lines had shifted;
   - narrowed the summary, which had become false ("tracks each message's delivery status" is no longer true
     for bulk messages);
   - added a bulk flow, a Kafka decision with its "why" not recorded, settings, and 4 limits;
   - found that the new code's own docstring promises a consumer that does not exist (drift).
3. `card.py render` passed: 119 evidence spans, all matching.
4. `changes.py pr-body` wrote [the pull request description](pull-request.md). It covers what changed and
   what the card now says, and lists 9 questions for the owner, the most important first: *what consumes the
   bulk topic?*

[The card after the update](system-card-after.md). Its doc evidence points at `project_documents/`, as in the
reference card.
