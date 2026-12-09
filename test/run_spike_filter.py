#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_04_*.ino"))
patterns = [
    r"^#define MAX_BMS\s+\d+",
    r"^unsigned long stat_rx_count = [^;]+;",
    r"int g_force_cell_count = [^;]+; int g_detected_cells = [^;]+;",
    r"^int g_soc_source_mode = [^;]+;",
    r"^struct BMSData \{.*?^};\nBMSData bms\[MAX_BMS\];",
    r"^uint16_t get_u16\(.*?^uint8_t parse_hex\([^\n]+",
    r"^int tbSelectSocValue\([^\n]+\{.*?^}",
    r"^void parseTopband\([^\n]+\{.*?^}",
]

with tempfile.TemporaryDirectory(prefix="spike-filter-") as directory:
    build = pathlib.Path(directory)
    binary = build / "spike_filter"
    failed = False
    for source in sources:
        text = source.read_text()
        parts = [re.search(pattern, text, re.M | re.S).group() for pattern in patterns]
        (build / "spike_filter_paths.h").write_text("\n".join(parts) + "\n")
        subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(build), str(root / "test/spike_filter.cpp"),
                        "-o", str(binary)], check=True)
        failed |= subprocess.run([str(binary), source.name]).returncode != 0
    sys.exit(failed)
