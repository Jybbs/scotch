require_match() {
  local found
  (($#)) || return 0
  found="$(
    suite_files vitest.config.ts "$@" && suite_files vitest.scripts.config.ts "$@"
  )" || return
  [[ -n $found ]] || {
    echo "No test file in either suite matches: $*" >&2
    return 1
  }
}

suite_files() {
  local config="$1"
  shift
  bun --bun --no-orphans run ./node_modules/.bin/vitest list \
    --config ".vitepress/config/$config" \
    --filesOnly \
    "$@"
}
