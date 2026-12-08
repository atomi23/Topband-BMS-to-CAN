#include <cassert>
#include <cstdint>
#include <iostream>

#include "arduino_string.h"

struct {
  uint64_t mac = 0;
  uint64_t getEfuseMac() const { return mac; }
} ESP;

struct {
  void stop() { assert(false); }
} espClient;

struct Mqtt {
  bool online = true;
  bool failFirst = false;
  int publishCount = 0;

  bool connected() const { return online; }

  bool connect(const char *id, const char *, const char *) {
    std::cout << id << '\n';
    online = true;
    return true;
  }

  bool publish(const char *topic, const char *payload, bool retained) {
    assert(topic && payload);
    std::cout << topic << '\t' << payload << '\t' << retained << '\n';
    ++publishCount;
    return !failFirst || publishCount != 1;
  }

  bool beginPublish(const char *topic, unsigned int, bool retained) {
    std::cout << topic << '\t' << retained << '\n';
    return true;
  }
  size_t write(const uint8_t *, size_t length) { return length; }
  bool endPublish() { return true; }
};

Mqtt mqtt;
bool g_mqtt_enable = true;
bool g_mqtt_full = true;
bool g_ha_enable = true;
int g_bms_count = 3;
std::string g_mqtt_server = "broker";
String g_mqtt_user, g_mqtt_pass, sys_error_msg;
unsigned long millis() { return 10000; }
void addToLog(const String &, bool) { assert(false); }

#include "mqtt_discovery_paths.h"

int main(int argc, char **argv) {
  assert(argc == 3);
  const std::string operation = argv[1];
  const std::string scenario = argv[2];
  if (operation == "connect") {
    ESP.mac = std::stoull(scenario, nullptr, 16);
    mqtt.online = false;
    mqttReconnect();
    assert(mqtt.connected());
    sendMqttData();
    assert(sendHaDiscovery());
    return 0;
  }
  assert(operation == "send" || operation == "clear");
  assert(scenario == "three" || scenario == "full" || scenario == "summary" ||
         scenario == "offline" || scenario == "failed");

  if (scenario == "full") g_bms_count = MAX_BMS;
  g_mqtt_full = scenario != "summary";
  mqtt.online = scenario != "offline";
  mqtt.failFirst = scenario == "failed";
  const bool ok = operation == "send" ? sendHaDiscovery() : clearHaDiscovery();
  assert(ok == (mqtt.online && !mqtt.failFirst));
}
