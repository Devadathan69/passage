#!/bin/sh
# Install the reviewed Linux compiler distribution in a build-only directory.
set -eu
pin=$(cat "$1")
dest=$2
[ "$pin" = leanprover/lean4:v4.19.0 ] || { echo "Unrecognized Lean toolchain pin" >&2; exit 1; }
case "$(uname -m)" in
    x86_64) platform=linux; checksum=6fe3ce97a58f44e2b3567d455b994eacec5bfe9ae7774f2a573444480ba813fe ;;
    aarch64|arm64) platform=linux_aarch64; checksum=f19136d56bc3a5dc9af21edc88e64256c192d3f42c3e872dbeb30e392d7ad206 ;;
    *) echo "Unsupported verifier build architecture" >&2; exit 1 ;;
esac
asset="lean-4.19.0-${platform}.tar.zst"
archive=$(mktemp)
trap 'rm -f "$archive"' EXIT
curl --fail --location --silent --show-error --retry 3 \
    "https://github.com/leanprover/lean4/releases/download/v4.19.0/$asset" --output "$archive"
printf '%s  %s\n' "$checksum" "$archive" | sha256sum -c -
mkdir -p "$dest"
tar --zstd --extract --file="$archive" --directory="$dest" --strip-components=1
"$dest/bin/lean" --version
