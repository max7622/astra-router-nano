#!/usr/bin/env bash
set -euo pipefail
PROFILE=${1:-cake}
case "$PROFILE" in cake|fq) ;; *) echo 'Use cake or fq'; exit 2;; esac
[[ "$(uname -m)" == x86_64 && "$(uname -s)" == Linux ]] || { echo 'Requires x86_64 Linux build host'; exit 2; }
ROOT=$(cd -- "$(dirname -- "$0")" && pwd)
SRC="$ROOT/work-$PROFILE"
OUT="$ROOT/output-$PROFILE"
PIN=44e2dab65eb2ad78bea78a2adce7040fd8a3d22a
[[ ! -e "$SRC" && ! -e "$OUT" ]] || { echo 'Use a fresh work/output directory; refusing overwrite'; exit 2; }
mkdir -p "$ROOT/logs"
git init "$SRC"
git -C "$SRC" remote add origin https://github.com/TW641/padavan-ng.git
git -C "$SRC" fetch --depth=1 origin "$PIN"
git -C "$SRC" checkout --detach FETCH_HEAD
python3 "$ROOT/nano.py" prepare "$SRC" --profile "$PROFILE"
# Build pinned toolchain sources instead of downloading mutable "latest" binaries.
# External source archives are still subject to the upstream toolchain's checks.
(cd "$SRC/toolchain" && ./build_toolchain.sh) 2>&1 | tee "$ROOT/logs/toolchain-$PROFILE.log"
(cd "$SRC/trunk" && ./build_firmware.sh) 2>&1 | tee "$ROOT/logs/firmware-$PROFILE.log"
python3 "$ROOT/nano.py" verify "$SRC" --profile "$PROFILE" --out "$OUT"
