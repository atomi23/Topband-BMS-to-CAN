#!/usr/bin/env python3
import hashlib
import pathlib
import re
import subprocess
import sys
import tempfile


root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_04_*.ino"))

# SHA-256 of sorted topic/payload/retain records captured from 0d5b455 (V2.03).
baseline = {
    "clear": "9c39ff03becdaa8d9708029dc908873cc11a8ecdc75c89fe5f29699709ffde94",
    "summary": "18c97a2111ab29ee03d44fb281ac49d53c45df6b67c3b9687ddffaa095923ff1",
    "three": "10fcf0d4d89b0bdc3302607a44888f47006956e9cd6d17ca65ad98a95634d482",
    "full": "3ef0ecad2b8073f3940c3899b8d5f2d272b918212d91735ec355f247accdbdc5",
}


def check(source, build):
    text = source.read_text()
    version = re.search(r'^const char \*FW_VERSION = "([^"]+)";', text, re.M)
    model = f'"mdl":"V{version.group(1)}"'.encode("ascii")
    parts = [
        re.search(r"^#define MAX_BMS \d+", text, re.M).group(),
        re.search(r"^#define MQTT_RETRY_MS \d+", text, re.M).group(),
        version.group(),
        re.search(r"^struct BMSData \{.*?^BMSData bms\[MAX_BMS\];", text, re.M | re.S).group(),
        re.search(r"^struct VictronType \{.*?^} victronData;", text, re.M | re.S).group(),
        re.search(r"^(?:static bool publishHaDiscovery|bool sendHaDiscovery)\(.*?"
                  r"(?=^void handleHaDiscoverySend\()", text, re.M | re.S).group(),
        re.search(r"^void mqttReconnect\(\) \{.*?^}", text, re.M | re.S).group(),
        re.search(r"^void sendMqttData\(\) \{.*?^}", text, re.M | re.S).group(),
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
        assert all(payload.count(model) == 1 for _, payload, _ in fields if payload), (source.name, scenario)
        lines = [b"\t".join((topic, payload.replace(model, b'"mdl":"V2.03"', 1), retained)) + b"\n"
                 for topic, payload, retained in fields]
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

    def connect(mac):
        client_id, on_connect, on_telemetry, data_topic, discovery = run("connect", mac).split(b"\n", 4)
        assert on_connect == on_telemetry == b"victron/status\tonline\t1", source.name
        assert data_topic == b"victron/data\t0", source.name
        assert check_records(discovery, "three", 26) == clear_topics
        return client_id.decode("ascii")

    macs = ("000101234567", "010101234567", "000101234568")
    client_ids = [connect(mac) for mac in macs]
    assert len(set(client_ids)) == len(macs), f"{source.name}: expected distinct client IDs, got {client_ids}"
    assert all(re.fullmatch(r"[a-zA-Z0-9]{1,23}", client_id) for client_id in client_ids), client_ids
    assert connect(macs[0]) == client_ids[0], source.name
    print(f"PASS {source.name}: stable, distinct client IDs {', '.join(client_ids)}; "
          "status and telemetry topics unchanged")

    print(f"PASS {source.name}: publish and clear match the same 104 baseline topics; "
          "firmware model version verified; other payload bytes, retain flags and failure paths unchanged")


with tempfile.TemporaryDirectory(prefix="mqtt-discovery-") as directory:
    for source in sources:
        check(source, pathlib.Path(directory))
