#!/usr/bin/env bash
# Run in WSL. An optional first argument supplies the official ZIP offline.
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/rea-env.sh"

tools=${GHIDRA_INSTALL_DIR%/*}
name=ghidra_12.2_PUBLIC_20261016.zip
url="https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/$name"
sha256=2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67

"$JAVA_HOME/bin/java" -version
"$JAVA_HOME/bin/javac" -version
command -v rea >/dev/null || { echo 'REA is missing from PATH.' >&2; exit 1; }

if [[ ! -d "$GHIDRA_INSTALL_DIR" ]]; then
    mkdir -p "$tools"
    stage=$(mktemp -d "$tools/install.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    archive=${1:-}
    if [[ -z "$archive" ]]; then
        for candidate in "$tools/$name" "$HOME/Downloads/$name" "/mnt/c/Users/$USER/Downloads/$name"; do
            if [[ -f "$candidate" ]]; then
                archive=$candidate
                break
            fi
        done
    fi
    if [[ -z "$archive" ]]; then
        archive="$stage/$name"
        curl --fail --location --proto '=https' --retry 2 --show-error --progress-bar \
            --output "$archive" "$url"
    else
        cp -- "$archive" "$stage/$name"
        archive="$stage/$name"
    fi
    printf '%s  %s\n' "$sha256" "$archive" | sha256sum --check -
    unzip -q "$archive" -d "$stage"
    mv -T -- "$stage/ghidra_12.2_PUBLIC" "$GHIDRA_INSTALL_DIR"
fi

game='/mnt/c/Program Files (x86)/Steam/steamapps/common/PUKEY_GODDESS_SHOT_TRICK/PUKEY_GODDESS_SHOT_TRICK/Binaries/Win64/PUKEY_GODDESS_SHOT_TRICK-Win64-Shipping.exe'
rea doctor --provider ghidra --target "$game"

# Save only after REA accepts the toolchain. Leave other provider settings intact.
rea config --set "JAVA_HOME=$JAVA_HOME" --set "GHIDRA_INSTALL_DIR=$GHIDRA_INSTALL_DIR"
