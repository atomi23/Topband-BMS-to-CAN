#include <cassert>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <string>

class String {
  std::string value;

 public:
  String(const char *s) : value(s) {}
  String(int n) : value(std::to_string(n)) {}
  String(float n, int digits) {
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%.*f", digits, n);
    value = buf;
  }
  const char *c_str() const { return value.c_str(); }
  unsigned int length() const { return value.size(); }
  String &operator+=(const String &s) { value += s.value; return *this; }
  friend String operator+(String a, const String &b) { return a += b; }
};

enum Failure { NONE, STATUS, HEADER, PAYLOAD };
struct {
  bool stopped = false;
  void stop() { stopped = true; }
} espClient;

struct Mqtt {
  unsigned int bufferSize = 0;
  unsigned int attempts = 0;
  unsigned int expected = 0;
  unsigned int sent = 0;
  Failure fail = NONE;
  std::string payload;

  void setBufferSize(unsigned int size) { bufferSize = size; }
  bool connected() { return !espClient.stopped; }
  bool publish(const char *topic, const char *body, bool retained = false) {
    if (std::string(topic) == "victron/status") {
      assert(retained && std::string(body) == "online");
      return fail != STATUS;
    }
    assert(std::string(topic) == "victron/data" && !retained);
    ++attempts;
    // PubSubClient reserves 5 header bytes and 2 bytes for topic length.
    if (bufferSize < 5 + 2 + std::string(topic).size() + std::string(body).size()) {
      std::cout << "rejected " << std::string(body).size() << " B (buffer "
                << bufferSize << " B)\n";
      return false;
    }
    payload = body;
    ++sent;
    return true;
  }
  bool beginPublish(const char *topic, unsigned int length, bool retained) {
    assert(std::string(topic) == "victron/data" && !retained);
    ++attempts;
    expected = length;
    return fail != HEADER;
  }
  size_t write(const uint8_t *bytes, size_t length) {
    assert(!espClient.stopped && fail != HEADER);
    if (fail == PAYLOAD) --length;
    payload.append(reinterpret_cast<const char *>(bytes), length);
    return length;
  }
  int endPublish() {
    assert(payload.size() == expected);
    ++sent;
    return 1;
  }
} mqtt;

bool g_mqtt_enable = true, g_mqtt_full = true;
String sys_error_msg = "OK";
unsigned long millis() { return 1000; }
std::string error;
void addToLog(String msg, bool isError) {
  assert(isError);
  error = msg.c_str();
}

#include "mqtt_full_data_paths.h"

int main(int argc, char **argv) {
  assert(argc == 2);
  std::string scenario = argv[1];
  configureBuffer();
  for (int i = 0; i < MAX_BMS; ++i) {
    bms[i].valid = true;
    bms[i].soc = 100;
    bms[i].soh = 100;
    bms[i].current = -42.5;
    bms[i].voltage = 51.2;
    bms[i].minCellV = 3.2;
    bms[i].maxCellV = 3.3;
    for (auto &cell : bms[i].cells) cell = 3.2;
    bms[i].cell_count = sizeof(bms[i].cells) / sizeof(bms[i].cells[0]);
    if (scenario == "24") bms[i].cell_count = 24;
  }
  victronData.activePacks = MAX_BMS;
  if (scenario == "summary") g_mqtt_full = false;
  if (scenario == "header") mqtt.fail = HEADER;
  if (scenario == "payload") mqtt.fail = PAYLOAD;
  if (scenario == "status") mqtt.fail = STATUS;

  sendMqttData();

  if (mqtt.fail != NONE) {
    const std::string topic = mqtt.fail == STATUS ? "victron/status" : "victron/data";
    assert(mqtt.attempts == (mqtt.fail == STATUS ? 0u : 1u));
    assert(mqtt.sent == 0 && espClient.stopped && error.find(topic) != std::string::npos);
    std::cout << error << '\n';
  } else if (mqtt.sent == 1 && !espClient.stopped && error.empty()) {
    std::cout << mqtt.payload << '\n';
  } else {
    return 1;
  }
}
