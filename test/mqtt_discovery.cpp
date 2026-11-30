#include <cassert>
#include <iostream>

#include "arduino_string.h"

struct Mqtt {
  bool online = true;
  bool failFirst = false;
  int publishCount = 0;

  bool connected() const { return online; }

  bool publish(const char *topic, const char *payload, bool retained) {
    assert(topic && payload);
    std::cout << topic << '\t' << payload << '\t' << retained << '\n';
    ++publishCount;
    return !failFirst || publishCount != 1;
  }
};

Mqtt mqtt;
bool g_mqtt_full = true;
int g_bms_count = 3;

#include "mqtt_discovery_paths.h"

int main(int argc, char **argv) {
  assert(argc == 3);
  const std::string operation = argv[1];
  const std::string scenario = argv[2];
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
