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

## Fix a known bug

`tests/test_known_bugs.py` holds confirmed bugs as strict expected failures. When
your fix works, the suite fails because the test now passes. Remove its
`@known_bug` marker in the same pull request.

## Open a pull request

- Keep it to one change, with a test for the new behavior.
- Check placements with `find_problems` from `tests/packing_checker.py`.
- Add a line to `CHANGELOG.md` under "Unreleased" if users will notice it.

## Release (maintainers)

1. Set `version` in `pyproject.toml` and date the section in `CHANGELOG.md`.
2. Merge to `master`.
3. Push a tag with the same version, such as `v1.2.0`.

The release workflow runs CI, checks that the tag matches the version and
publishes to PyPI. It rejects development versions such as `1.2.0.dev0`.

It needs a one-time setup before the first tag:

- On GitHub, create the environment `pypi`, limit it to `v*` tags and add a required
  reviewer. Without this, any matching tag publishes.
- On PyPI, add a trusted publisher for this repository with workflow `release.yml`
  and environment `pypi`.
