# This repository's own recipes: the environment its suite runs in.
#
# qwark refuses a bare `uv`, so every uv repository runs uv through a recipe.
# The interpreter is `.python-version`'s, 3.14, the one python the machine
# declares. `requires-python` is 3.14 too, the floor every uv repository
# declares; petstore needs it, and only the suite imports it. The 3.12 floor an
# adopter runs the checkers with is the scripts' own (NFR-7), held by ruff's
# per-file target and the suite, not by this environment.
#
# `just/base.just` is not imported. It is the recipe set adopters link, and its
# `checks` runs common-quality without `--definitions toolbox`, which this
# repository needs to gate its own checkers (docs/PROJECT.md, "The gate").

# resolve the dependencies and rewrite uv.lock; `just lock --upgrade` catches up
lock *flags:
    uv lock {{ flags }}

# build .venv from uv.lock exactly, changing no file
sync:
    uv sync --locked
