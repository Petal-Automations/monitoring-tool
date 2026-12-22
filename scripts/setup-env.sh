#!/bin/sh
# Creates .env from .env.example with a random value for every empty entry.
set -eu
cd "$(dirname "$0")/.."
if [ -e .env ]; then
  echo ".env already exists. Nothing changed."
  exit 0
fi
umask 077
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    [A-Z]*=) printf '%s%s\n' "$line" "$(od -An -tx1 -N24 /dev/urandom | tr -d ' \n')" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < .env.example > .env
echo "Created .env"
