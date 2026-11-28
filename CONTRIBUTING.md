# Contributing to Review Sorter

Thanks for helping out! Bug reports, ideas and pull requests are all welcome.

## Quick setup

```bash
git clone https://github.com/riteshb01/Review-Sorter.git
cd Review-Sorter
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

You need Python 3.10 or newer. There are no runtime dependencies on 3.11+.

## Before you open a pull request

Run the same checks CI runs:

```bash
ruff check src tests
ruff format --check src tests        # or `ruff format src tests` to fix
mypy --platform darwin
mypy --platform win32
pytest --cov
```

CI runs the tests on macOS, Windows and Ubuntu, for Python 3.10 and 3.13.

## Ground rules

Review Sorter moves people's files, so safety comes first:

- **Never delete and never overwrite.** New code must keep this guarantee. Name
  clashes get a new name such as `file (1).iso`.
- **Every move must be undoable.** Anything that moves a file must record it in
  the ledger.
- **Keep OS-specific code in `platforms/`.** The engine, scanner and rules should
  only talk to the `Platform` interface.
- **Tests must not touch real files.** Use the `FakePlatform` fixture in
  `tests/conftest.py`, which works inside a temp folder.
- **No new runtime dependencies** unless there is a very good reason.

## Commit messages

Use short [Conventional Commit](https://www.conventionalcommits.org/) prefixes:
`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `build:`, `style:`, `chore:`.

## Reporting bugs

Open an issue using the **Bug report** template. Include your OS, Python version,
the output of `review-sorter --version` and `review-sorter doctor`, and any
relevant lines from the log file (its path is printed by `review-sorter doctor`).

## Security

Please don't report security problems in a public issue. See [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
