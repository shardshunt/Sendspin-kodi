#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CONTAINER_ENGINE="${CONTAINER_ENGINE:-podman}"
BUILD_BACKENDS=true
RUN_KODI_SMOKE=true
ARCHES=(x86_64 i386)
IMAGES=(ubuntu:24.04 fedora:latest)
ARCHES_OVERRIDDEN=false
IMAGES_OVERRIDDEN=false

show_help() {
  cat <<'EOF'
Usage: tests/kodi/distro_smoke.sh [--skip-build] [--skip-kodi] [--arch ARCH]... [--image IMAGE]...

Build the x86_64 and i386 native backends, run the Kodi add-on smoke test,
then check backend startup and virtual ALSA playback in Ubuntu and Fedora
containers.

Options:
  --skip-build  Reuse existing backend binaries for the selected architectures.
  --skip-kodi   Skip the basic Kodi smoke; useful after api_scenarios.sh.
  --arch ARCH   Build/check only this architecture (repeatable; default: x86_64, i386).
  --image IMAGE Run the container smoke on this image (repeatable; default: Ubuntu, Fedora).
  -h, --help    Show this help.

Environment:
  CONTAINER_ENGINE  Container engine to use (default: podman).
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-build)
      BUILD_BACKENDS=false
      shift
      ;;
    --skip-kodi)
      RUN_KODI_SMOKE=false
      shift
      ;;
    --arch)
      [[ $# -ge 2 ]] || { echo "--arch requires an argument" >&2; exit 2; }
      case "$2" in
        x86_64|i386|aarch64|armv7) ;;
        *) echo "Unsupported architecture: $2" >&2; exit 2 ;;
      esac
      if [[ "$ARCHES_OVERRIDDEN" == false ]]; then
        ARCHES=()
        ARCHES_OVERRIDDEN=true
      fi
      ARCHES+=("$2")
      shift 2
      ;;
    --image)
      [[ $# -ge 2 ]] || { echo "--image requires an argument" >&2; exit 2; }
      if [[ "$IMAGES_OVERRIDDEN" == false ]]; then
        IMAGES=()
        IMAGES_OVERRIDDEN=true
      fi
      IMAGES+=("$2")
      shift 2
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

command -v "$CONTAINER_ENGINE" >/dev/null 2>&1 || {
  echo "Container engine not found: $CONTAINER_ENGINE" >&2
  exit 1
}

if [[ "$BUILD_BACKENDS" == true ]]; then
  build_args=()
  for arch in "${ARCHES[@]}"; do
    build_args+=(--arch "$arch")
  done
  CONTAINER_ENGINE="$CONTAINER_ENGINE" \
    "$ROOT_DIR/scripts/build_native_backends_all.sh" "${build_args[@]}" --serial --no-record-matrix
fi

for arch in "${ARCHES[@]}"; do
  backend="$ROOT_DIR/service.sendspin/resources/bin/$arch/sendspin-kodi-backend"
  [[ -x "$backend" ]] || {
    echo "Missing executable $arch backend: $backend" >&2
    echo "Build the selected backend or omit --skip-build." >&2
    exit 1
  }
done

if [[ "$RUN_KODI_SMOKE" == true ]]; then
  echo "=== Headless Kodi add-on smoke ==="
  if [[ "$CONTAINER_ENGINE" == podman ]]; then
    SENDSPIN_KODI_RUNTIME=podman CONTAINER_ENGINE="$CONTAINER_ENGINE" \
      "$ROOT_DIR/tests/kodi/smoke.sh"
  else
    SENDSPIN_KODI_RUNTIME=compose CONTAINER_ENGINE="$CONTAINER_ENGINE" \
      "$ROOT_DIR/tests/kodi/smoke.sh"
  fi
fi

for image in "${IMAGES[@]}"; do
  echo "=== Native backend and virtual ALSA smoke: $image ==="
  "$CONTAINER_ENGINE" run --rm \
    --volume "$ROOT_DIR/service.sendspin/resources/bin:/backend:ro,z" \
    --volume "$ROOT_DIR/tests/kodi/native_container_smoke.sh:/smoke.sh:ro,z" \
    "$image" bash /smoke.sh
done
