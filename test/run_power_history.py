#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import tempfile


root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_06_*.ino"))


def check(source, build):
    text = source.read_text()
    parts = [
        re.search(r"^#define HISTORY_LEN\s+\d+", text, re.M).group(),
        re.search(r"^\s+int\d+_t powerHistory\[HISTORY_LEN\]; int historyIdx = 0;\n  int historyCount = 0;\n  unsigned long historyLastTs = 0;", text, re.M).group(),
        re.search(r"^  struct DailyEnergy \{.*?^  \} daily_energy = [^\n]*;$", text, re.M | re.S).group(),
        re.search(r"^void loadHistory\(\) \{.*?^}", text, re.M | re.S).group(),
        re.search(r"^void saveHistory\(bool includeGraph\) \{.*?^}", text, re.M | re.S).group(),
        re.search(r"^void updateHistory\(\) \{.*?^}", text, re.M | re.S).group(),
    ]
    (build / "power_history_sketch.h").write_text("\n".join(parts) + "\n")
    binary = build / "power_history"
    subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                    "-I", str(build), str(root / "test/power_history.cpp"), "-o", str(binary)], check=True)
    return subprocess.run([str(binary), source.name]).returncode == 0


with tempfile.TemporaryDirectory(prefix="power-history-") as directory:
    sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
