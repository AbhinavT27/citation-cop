#!/usr/bin/env bash
# Build download/citation-cop.zip for the Claude app upload.
# The folder inside must be named exactly "citation-cop" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/citation-cop.zip && mkdir -p dist/stage/citation-cop download
cp -r SKILL.md LICENSE README.md scripts samples references dist/stage/citation-cop/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/citation-cop.zip citation-cop)
rm -rf dist
echo "built download/citation-cop.zip"
