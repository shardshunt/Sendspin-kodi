#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_STYLE_CHECKS=true
CHECK_STAGED_PATHS=false
RUN_CONTAINER_CHECKS=true

show_help() {
  cat <<'EOF'
Usage: scripts/full_test_suite.sh [--skip-style] [--commit-hook]

Run the deterministic suite: Python unit tests, repository style checks, Kodi
API scenarios, and native backend checks. Hardware-dependent playback checks
are not included.

Options:
  --skip-style  Skip repository-wide pre-commit checks (used by the commit hook,
                which has already run the staged-file checks).
  --commit-hook Run Kodi API scenarios only when staged files affect the
                runtime. Native backend build checks run in GitHub Actions.
  -h, --help    Show this help.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-style)
      RUN_STYLE_CHECKS=false
      shift
      ;;
    --commit-hook)
      CHECK_STAGED_PATHS=true
      shift
      ;;
    -h|--help)
      show_help
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      show_help >&2
      exit 2
      ;;
  esac
done

cd "$ROOT_DIR"

if [[ "$RUN_STYLE_CHECKS" == true ]]; then
  echo "=== Repository-wide pre-commit checks ==="
  SKIP="sendspin-full-suite${SKIP:+,$SKIP}" uv run pre-commit run --all-files
fi

echo "=== Python unit tests ==="
python3 -m unittest discover tests

if [[ "$CHECK_STAGED_PATHS" == true ]]; then
  RUN_CONTAINER_CHECKS=false
  while IFS= read -r path; do
    case "$path" in
      *.md|docs/*)
        continue
        ;;
      service.sendspin/*|tests/kodi/*|scripts/full_test_suite.sh)
        RUN_CONTAINER_CHECKS=true
        break
        ;;
    esac
  done < <(git diff --cached --name-only)
fi

if [[ "$RUN_CONTAINER_CHECKS" == true ]]; then
  echo "=== Kodi API scenarios ==="
  tests/kodi/api_scenarios.sh

  if [[ "$CHECK_STAGED_PATHS" == true ]]; then
    echo "Native backend build checks are delegated to GitHub Actions."
    echo "Commit checks passed."
  else
    echo "=== Native backend distro smoke checks ==="
    tests/kodi/distro_smoke.sh --skip-kodi
    echo "Full deterministic test suite passed."
  fi
else
  echo "Skipping Kodi and native backend container checks; staged files do not affect the runtime."
  echo "Commit checks passed."
fi
