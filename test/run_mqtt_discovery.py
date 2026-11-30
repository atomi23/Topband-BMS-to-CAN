#!/usr/bin/env python3
import hashlib
import pathlib
import re
import subprocess
import sys
import tempfile


root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_03_*.ino"))

# SHA-256 of sorted topic/payload/retain records captured from 0d5b455.
baseline = {
    "clear": "9c39ff03becdaa8d9708029dc908873cc11a8ecdc75c89fe5f29699709ffde94",
    "summary": "18c97a2111ab29ee03d44fb281ac49d53c45df6b67c3b9687ddffaa095923ff1",
    "three": "10fcf0d4d89b0bdc3302607a44888f47006956e9cd6d17ca65ad98a95634d482",
    "full": "3ef0ecad2b8073f3940c3899b8d5f2d272b918212d91735ec355f247accdbdc5",
}


def check(source, build):
    text = source.read_text()
    parts = [
        re.search(r"^#define MAX_BMS \d+", text, re.M).group(),
        re.search(r"^const char \*FW_VERSION = .*;", text, re.M).group(),
        re.search(r"^(?:static bool publishHaDiscovery|bool sendHaDiscovery)\(.*?"
                  r"(?=^void handleHaDiscoverySend\()", text, re.M | re.S).group(),
    ]
    (build / "mqtt_discovery_paths.h").write_text("\n".join(parts))
    binary = build / "mqtt_discovery"
    subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                    "-I", str(build), str(root / "test/mqtt_discovery.cpp"),
                    "-o", str(binary)], check=True)

    def run(operation, scenario):
        return subprocess.check_output([str(binary), operation, scenario])

    def check_records(records, scenario, populated):
        lines = records.splitlines(keepends=True)
        fields = [line.rstrip(b"\n").split(b"\t") for line in lines]
        topics = {topic for topic, _, _ in fields}
        assert len(topics) == len(lines) == 104, (source.name, scenario, len(topics), len(lines))
        assert all(retained == b"1" for _, _, retained in fields), (source.name, scenario)
        assert sum(bool(payload) for _, payload, _ in fields) == populated, (source.name, scenario)
        digest = hashlib.sha256(b"".join(sorted(lines))).hexdigest()
        assert digest == baseline[scenario], (source.name, scenario, digest)
        return topics

    clear = run("clear", "three")
    clear_topics = check_records(clear, "clear", 0)
    for scenario, populated in (("summary", 8), ("three", 26), ("full", 104)):
        assert check_records(run("send", scenario), scenario, populated) == clear_topics

    for operation, expected in (("send", run("send", "three")), ("clear", clear)):
        assert run(operation, "offline") == b"", (source.name, operation)
        assert run(operation, "failed") == expected, (source.name, operation)

    print(f"PASS {source.name}: publish and clear match the same 104 baseline topics; "
          "payload bytes, retain flags and failure paths unchanged")


with tempfile.TemporaryDirectory(prefix="mqtt-discovery-") as directory:
    for source in sources:
        check(source, pathlib.Path(directory))
