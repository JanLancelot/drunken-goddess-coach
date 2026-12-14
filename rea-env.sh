# Source this file in Bash to use the project's REA toolchain.
export JAVA_HOME="$HOME/.local/share/jdk-25"
export GHIDRA_INSTALL_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/.rea-tools/ghidra_12.2_PUBLIC"
if [[ :$PATH: != *":$JAVA_HOME/bin:"* ]]; then
    export PATH="$JAVA_HOME/bin:$PATH"
fi
