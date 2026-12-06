#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <iostream>
#include <map>
#include <string>
#include <vector>

namespace sketch {

const int HEX = 16;

struct String {
  std::string value;
  String(const char *text = "") : value(text) {}
  String(const std::string &text) : value(text) {}
  String(int number, int base = 10) {
    char buf[16];
    std::snprintf(buf, sizeof(buf), base == HEX ? "%x" : "%d", number);
    value = buf;
  }
  int toInt() const { return std::atoi(value.c_str()); }
  String operator+(const String &other) const { return value + other.value; }
  friend String operator+(const char *left, const String &right) { return String(left) + right; }
  void operator+=(const String &other) { value += other.value; }
};

uint32_t fake_millis = 0;
time_t fake_epoch = 0;
uint32_t millis() { return fake_millis; }
void delay(uint32_t ms) { fake_millis += ms; }
time_t time(time_t *out) {
  if (out) *out = fake_epoch;
  return fake_epoch;
}

// Copy of getLocalTime() from arduino-esp32 3.3.12 cores/esp32/esp32-hal-time.c
bool getLocalTime(struct tm *info, uint32_t ms = 5000) {
  uint32_t start = millis();
  time_t now;
  while ((millis() - start) <= ms) {
    time(&now);
    localtime_r(&now, info);
    if (info->tm_year > (2016 - 1900)) {
      return true;
    }
    delay(10);
  }
  return false;
}

struct {
  std::map<std::string, String> args;
  int status = 0;
  std::string body;
  bool hasArg(const char *key) const { return args.count(key) != 0; }
  String arg(const char *key) const { return hasArg(key) ? args.at(key) : String(); }
  void send(int code, const char *, const String &content) { status = code; body = content.value; }
} server;

struct TBFrame { uint8_t cid2; };
std::vector<std::vector<uint8_t>> sent_frames;
bool tbRequestFrame(uint8_t, uint8_t, const uint8_t *info, size_t len, TBFrame &reply, String &, bool) {
  sent_frames.emplace_back(info, info + len);
  reply.cid2 = 0x00;
  return true;
}
String jsonEscape(const String &in) { return in; }

const int MAX_BMS = 16;
int g_bms_count = 1;

#include "bms_time_set_paths.h"

}  // namespace sketch

using namespace sketch;

int failures = 0;

void expect(bool ok, const std::string &what) {
  std::cout << (ok ? "ok   " : "FAIL ") << what << '\n';
  if (!ok) ++failures;
}

uint32_t request(std::map<std::string, String> args) {
  server.args = args;
  server.status = 0;
  server.body.clear();
  sent_frames.clear();
  const uint32_t start = fake_millis;
  handleServiceBmsTimeSet();
  return fake_millis - start;
}

int main() {
  setenv("TZ", "UTC", 1);
  tzset();
  fake_millis = 1000;

  fake_epoch = 0;
  uint32_t ms = request({{"id", "0"}});
  expect(ms == 0 && server.status == 500 && server.body.find("gateway time unavailable") != std::string::npos &&
             sent_frames.empty(),
         "unsynced gateway clock: " + std::to_string(ms) + " ms, HTTP " + std::to_string(server.status) +
             ", " + std::to_string(sent_frames.size()) + " BMS frame(s)");

  fake_epoch = 1795422896;  // 2026-11-23 08:34:56 UTC
  ms = request({{"id", "0"}});
  const std::vector<uint8_t> synced{0x07, 0xEA, 11, 23, 8, 34, 56};
  expect(ms == 0 && server.status == 200 && sent_frames.size() == 1 && sent_frames[0] == synced,
         "synced gateway clock: " + std::to_string(ms) + " ms, HTTP " + std::to_string(server.status) +
             ", sends 2026-11-23 08:34:56");

  fake_epoch = 0;
  ms = request({{"id", "0"}, {"year", "2025"}, {"month", "2"}, {"day", "3"},
                {"hour", "4"}, {"minute", "5"}, {"second", "6"}});
  const std::vector<uint8_t> manual{0x07, 0xE9, 2, 3, 4, 5, 6};
  expect(ms == 0 && server.status == 200 && sent_frames.size() == 1 && sent_frames[0] == manual,
         "explicit date while unsynced: HTTP " + std::to_string(server.status) + ", sends 2025-02-03 04:05:06");

  if (failures) {
    std::cout << "FAIL: " << failures << " BMS clock-set cases\n";
    return 1;
  }
  std::cout << "PASS: BMS clock-set never waits for NTP\n";
}
