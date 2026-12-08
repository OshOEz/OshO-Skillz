#!/usr/bin/env bash
# Checks SKILL.md and the page auditor agent: every scripts/ and references/ path they cite exists,
# the frontmatter names are right, and no third-party audit API is mentioned.
#   bash test_skill.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
skill=$(dirname "$here")
agent="$(dirname "$(dirname "$skill")")/agents/geo-page-auditor.md"
fail() { echo "FAIL: $*" >&2; exit 1; }

[ -f "$skill/SKILL.md" ] || fail "SKILL.md missing"
[ -f "$agent" ] || fail "agent missing: $agent"

paths=$(grep -ohE '(scripts|references)/[A-Za-z0-9_./*-]*[A-Za-z0-9_*]' "$skill/SKILL.md" "$agent" | sort -u)
[ -n "$paths" ] || fail "no scripts/ or references/ path found"
for p in $paths; do
  # A glob (references/schema/*.json) must match at least one file.
  set -- $skill/$p
  [ -e "$1" ] || fail "cited path does not exist: $p"
done

grep -qx 'name: geo-audit' "$skill/SKILL.md" || fail "SKILL.md must carry name: geo-audit"
grep -qx 'model: opus' "$agent" || fail "agent must carry model: opus"
if hits=$(grep -rniE 'ayrank\.com/api|firecrawl|tavily' "$skill/SKILL.md" "$skill/references"); then
  echo "$hits" >&2
  fail "third-party audit API mentioned"
fi
echo OK
