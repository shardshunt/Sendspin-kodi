#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_STYLE_CHECKS=true
CHECK_STAGED_PATHS=false
RUN_CONTAINER_CHECKS=true
REBUILD_BACKENDS=true

show_help() {
  cat <<'EOF'
Usage: scripts/full_test_suite.sh [--skip-style] [--commit-hook]

Run the deterministic suite: Python unit tests, repository style checks, Kodi
API scenarios, and native backend checks. Hardware-dependent playback checks
are not included.

Options:
  --skip-style  Skip repository-wide pre-commit checks (used by the commit hook,
                which has already run the staged-file checks).
  --commit-hook Selectively skip container checks when staged files do not touch
                Kodi runtime, native backend, or container test/build inputs.
                For runtime changes, run the Kodi API scenarios plus only the
                x86_64 backend smoke in Ubuntu. The default suite checks both
                architectures in both Ubuntu and Fedora.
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
  REBUILD_BACKENDS=false
  while IFS= read -r path; do
    case "$path" in
      *.md|docs/*)
        continue
        ;;
      native/*|Containerfile.native-build*|scripts/build_native_backends_all.sh)
        RUN_CONTAINER_CHECKS=true
        REBUILD_BACKENDS=true
        break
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
    echo "=== x86_64 native backend smoke: Ubuntu ==="
    distro_smoke_args=(--skip-kodi --arch x86_64 --image ubuntu:24.04)
    if [[ "$REBUILD_BACKENDS" == false ]]; then
      backend="$ROOT_DIR/service.sendspin/resources/bin/x86_64/sendspin-kodi-backend"
      if [[ -x "$backend" ]]; then
        echo "Reusing existing x86_64 backend; native sources are unchanged."
        distro_smoke_args+=(--skip-build)
      else
        echo "No existing x86_64 backend; building it for the smoke check."
      fi
    fi
    tests/kodi/distro_smoke.sh "${distro_smoke_args[@]}"
  else
    echo "=== Native backend distro smoke checks ==="
    tests/kodi/distro_smoke.sh --skip-kodi
  fi

  echo "Full deterministic test suite passed."
else
  echo "Skipping Kodi and distro container checks; staged files do not affect runtime or container test/build inputs."
  echo "Commit checks passed."
fi
