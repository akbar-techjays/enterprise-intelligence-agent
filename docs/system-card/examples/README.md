# Example system cards

| Card | Repository | How it was made |
|---|---|---|
| [notification-service](../../../data/github_repos/notification-service/.knowledge/system-card.md) | Synthetic (Project A) | Hand-written reference for the format (Phase A) |
| [storefront](../../../data/github_repos/storefront/.knowledge/system-card.md) | Synthetic (Project B) | `/capture-system --auto`, run by an agent that had not seen the repository (Phase B) |
| [dispatch](dispatch/system-card.md) | [Netflix Dispatch](https://github.com/Netflix/dispatch), public, Apache-2.0, commit `dd2837e8` | `/capture-system --auto` on about 1,060 code files (Phase C) |

The Dispatch card cites files in the Dispatch repository, so `card.py check` needs a clone of it at that
commit as the root:

```bash
git clone https://github.com/Netflix/dispatch && git -C dispatch checkout dd2837e82a0bf5565b1b4b4b91ea30b7262d4061
python3 skills/capture-system/scripts/card.py check docs/system-card/examples/dispatch/system-card.json --root dispatch
```
