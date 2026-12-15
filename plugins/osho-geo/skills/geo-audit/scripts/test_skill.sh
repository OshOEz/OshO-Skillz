#!/usr/bin/env bash
# Checks the four osho-geo skills and the page auditor agent: every scripts/ and references/ path they cite
# exists in geo-audit (the folder they share as G), each frontmatter name matches its folder, every
# osho-geo:<name> they call exists, and no third-party audit API is mentioned.
#   bash test_skill.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
skill=$(dirname "$here")
skills=$(dirname "$skill")
plugin=$(dirname "$skills")
agent="$plugin/agents/geo-page-auditor.md"
fail() { echo "FAIL: $*" >&2; exit 1; }

[ -f "$agent" ] || fail "agent missing: $agent"
files="$agent"
for name in geo-audit geo-pages geo-moteurs geo-rapport; do
  f="$skills/$name/SKILL.md"
  [ -f "$f" ] || fail "skill missing: $name"
  grep -qx "name: $name" "$f" || fail "$name/SKILL.md must carry name: $name"
  grep -q '^description: .*[a-z]' "$f" || fail "$name/SKILL.md has no description"
  files="$files $f"
done

paths=$(grep -ohE '(scripts|references)/[A-Za-z0-9_./*-]*[A-Za-z0-9_*]' $files | sort -u)
[ -n "$paths" ] || fail "no scripts/ or references/ path found"
for p in $paths; do
  # A glob (references/schema/*.json) must match at least one file.
  set -- $skill/$p
  [ -e "$1" ] || fail "cited path does not exist: $p"
done

for ref in $(grep -ohE 'osho-geo:[a-z-]+' $files | sort -u); do
  n=${ref#osho-geo:}
  [ -f "$skills/$n/SKILL.md" ] || [ -f "$plugin/agents/$n.md" ] || fail "unknown skill or agent: $ref"
done
grep -q 'osho-geo:geo-page-auditor' "$skills/geo-pages/SKILL.md" || fail "geo-pages must launch the page auditor"
for n in geo-pages geo-moteurs geo-rapport; do
  grep -q "osho-geo:$n" "$skill/SKILL.md" || fail "geo-audit must call osho-geo:$n"
done
[ "$(wc -l < "$skill/SKILL.md")" -lt 70 ] || fail "geo-audit/SKILL.md must stay under 70 lines"

grep -qx 'model: opus' "$agent" || fail "agent must carry model: opus"
if hits=$(grep -rniE 'ayrank\.com/api|firecrawl|tavily' $files "$skill/references"); then
  echo "$hits" >&2
  fail "third-party audit API mentioned"
fi
echo OK
