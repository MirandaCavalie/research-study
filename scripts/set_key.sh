#!/usr/bin/env bash
# Store the OpenRouter key in .env (gitignored) without echoing it.
set -euo pipefail
cd "$(dirname "$0")/.."
read -rsp "Paste your OpenRouter key and press Enter: " key; echo
[ -n "$key" ] || { echo "No key entered."; exit 1; }
umask 077
printf 'OPENROUTER_API_KEY=%s\n' "$key" > .env
echo "Saved to .env (${#key} characters)."
