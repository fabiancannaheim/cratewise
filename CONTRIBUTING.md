# Contributing

Reports from real libraries and real players help most: which player read the stick, which file was judged wrongly,
which page was confusing. Use the [forms for problems and ideas](https://github.com/fabiancannaheim/cratewise/issues/new/choose).
Please never attach music.

## Code

1. For anything bigger than a fix, open an issue first, so nobody works for nothing.
2. Set up as in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Python runs through [uv](https://docs.astral.sh/uv/) only.
3. Branch from `next` and open the pull request against `next`. `main` holds the published version.
4. Add tests. `uv run pytest`, `uv run ruff check`, `uv run mypy src` and, in `ui`, `npm run check` must pass. GitHub runs
   everything on Windows, macOS and Linux.
5. A decision about the design gets an entry in [docs/DECISIONS.md](docs/DECISIONS.md).

**One rule has no exceptions:** nothing may touch a person's music files outside the quarantine and undo system
([docs/CLEANUP.md](docs/CLEANUP.md)). Develop with the generated test files, never with a real library.

## Working with AI

Cratewise is developed with AI, and contributions made with AI are welcome. The same bar holds for all code: you have
read it, tested it and can explain it. The rules the AI works by are in [CLAUDE.md](CLAUDE.md).
