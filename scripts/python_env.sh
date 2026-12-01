export PYTHONUTF8="${PYTHONUTF8:-1}"
if [[ -x .venv/bin/python ]]; then
    python_bin=.venv/bin/python
elif [[ -x .venv/Scripts/python.exe ]]; then
    python_bin=.venv/Scripts/python.exe
else
    printf '%s\n' '[ERROR] No project virtual environment found. Run bash start.sh first.' >&2
    exit 1
fi
