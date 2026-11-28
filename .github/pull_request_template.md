## What does this change?

<!-- One or two sentences. Link the issue if there is one: "Fixes #123". -->

## How was it tested?

<!-- Commands you ran, OSes you tried it on. -->

## Checklist

- [ ] `ruff check src tests` and `ruff format --check src tests` pass
- [ ] `mypy --platform darwin` and `mypy --platform win32` pass
- [ ] `pytest` passes, and new behaviour has tests
- [ ] Still never deletes or overwrites a file, and every move is recorded in the ledger
- [ ] README / CHANGELOG updated if users will notice the change
