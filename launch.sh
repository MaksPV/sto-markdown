#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python="$project_dir/.venv/bin/python"
requirements="$project_dir/requirements-editor.txt"
stamp="$project_dir/.venv/.sto-requirements"
launch_dir=$(pwd)

if [ ! -x "$python" ]; then
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        printf '%s\n' 'Install Python 3.11 or newer and run this script again.' >&2
        exit 1
    fi
    python3 -m venv "$project_dir/.venv"
fi

if ! cmp -s "$requirements" "$stamp" ||
    [ "$project_dir/requirements.txt" -nt "$stamp" ]; then
    "$python" -m pip install -r "$requirements"
    cp "$requirements" "$stamp"
fi

if [ "$(uname -s)" = Darwin ] && command -v brew >/dev/null 2>&1; then
    brew_lib="$(brew --prefix)/lib"
    export DYLD_FALLBACK_LIBRARY_PATH="$brew_lib:${DYLD_FALLBACK_LIBRARY_PATH:-/usr/local/lib:/usr/lib}"
fi

if ! "$python" -c 'import weasyprint' >/dev/null; then
    printf '%s\n' "See $project_dir/README.md for system dependencies." >&2
    exit 1
fi

if [ "$#" -gt 0 ]; then
    case "$1" in
        /*) document="$1" ;;
        *) document="$launch_dir/$1" ;;
    esac
    exec "$python" "$project_dir/src/editor.py" "$document"
fi
cd "$project_dir"
exec "$python" "$project_dir/src/editor.py"
