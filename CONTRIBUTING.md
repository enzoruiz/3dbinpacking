# Contributing

## Set up

You need Python 3.11 or newer and pip 25.1 or newer.

```
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --editable . --group dev
```

## Check your change

CI runs the same commands:

```
ruff check .
ruff format --check .
mypy
pytest
```

To run the linters on every commit, install [pre-commit](https://pre-commit.com/)
and run `pre-commit install`. Commit with the virtual environment active.

## Open a pull request

- Keep it to one change, with a test for the new behavior.
- Check placements with `find_problems` from `tests/packing_checker.py`.
- If users will notice the change, add one short, plain line to the top version in
  `CHANGELOG.md`. Say what it means for them, not how it works. Do not wrap the
  line: the text is reused in the GitHub release, which shows every line break.

## Release (maintainers)

1. Set `version` in `pyproject.toml` and replace "not released yet" with the date in
   `CHANGELOG.md`.
2. Merge to `master`.
3. Push a tag with the same version, such as `v1.2.0`.

The release workflow runs CI, checks that the tag matches the version and
publishes to PyPI. Then it creates the GitHub release with the changelog section of
that version. It rejects development versions such as `1.2.0.dev0`, and versions
without a dated section in the changelog.

It needs a one-time setup before the first tag:

- On GitHub, create the environment `pypi`, limit it to `v*` tags and add a required
  reviewer. Without this, any matching tag publishes.
- On PyPI, add a trusted publisher for this repository with workflow `release.yml`
  and environment `pypi`.
