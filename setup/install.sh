#!/usr/bin/env bash
# Installs the files that couldn't be written remotely: Claude Code config (.claude/) and the Makefile.
# Run once from the repo root:  bash setup/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .claude
cp -r setup/claude-config/. .claude/
cp setup/Makefile.txt Makefile
chmod +x db/002_test_db.sh
echo "Installed .claude/ (commands: /step /gate /review /status, agent: spec-reviewer) and Makefile."
echo "Next: git init -b main && git add -A && git commit -m 'step 0: docs and scaffold'"
