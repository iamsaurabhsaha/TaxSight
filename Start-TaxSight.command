#!/bin/zsh
# Launch this checkout from Finder without changing a global Python environment.
set -eu
cd "${0:A:h}"
if [[ ! -x .venv/bin/taxsight ]]; then
  print "Install TaxSight in .venv first. See Quick start in README.md."
  exit 1
fi
exec .venv/bin/taxsight ui
