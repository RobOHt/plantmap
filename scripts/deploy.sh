#!/bin/sh
# Build the dashboard and put it on GitHub Pages (the gh-pages branch).
set -e
cd "$(dirname "$0")/.."
uv run python scripts/build_site.py
remote=$(git remote get-url origin)
name=$(git config user.name); email=$(git config user.email)
out=$(mktemp -d)
cp -R dist/index.html dist/data "$out/"
touch "$out/.nojekyll"
cd "$out"
git init -q -b gh-pages
git config user.name "$name"; git config user.email "$email"
git add -A
git commit -qm "Deploy the dashboard"
git push -qf "$remote" gh-pages
