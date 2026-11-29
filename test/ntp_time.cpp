#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <iostream>
#include <map>
#include <string>
#include <type_traits>
#include <vector>
#include <sys/time.h>

#define constrain(amt, low, high) ((amt) < (low) ? (low) : ((amt) > (high) ? (high) : (amt)))

namespace sketch {

struct String {
  std::string value;
  String(const char *text = "") : value(text) {}
  String(const std::string &text) : value(text) {}
  template <class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
  String(T number) : value(std::to_string(number)) {}
  const char *c_str() const { return value.c_str(); }
  unsigned int length() const { return value.size(); }
  void trim() {
    value.erase(0, value.find_first_not_of(" \t\r\n"));
    value.erase(value.find_last_not_of(" \t\r\n") + 1);
  }
  bool operator==(const char *other) const { return value == other; }
  bool operator!=(const char *other) const { return value != other; }
  String operator+(const String &other) const { return value + other.value; }
  friend String operator+(const char *left, const String &right) { return String(left) + right; }
};

uint32_t fake_millis = 0;
time_t fake_epoch = 0;
int fake_usec = 0;
uint32_t millis() { return fake_millis; }
void delay(uint32_t ms) { fake_millis += ms; }
time_t time(time_t *out) {
  if (out) *out = fake_epoch;
  return fake_epoch;
}
int gettimeofday(struct timeval *out, decltype(nullptr)) {
  out->tv_sec = fake_epoch;
  out->tv_usec = fake_usec;
  return 0;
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

long configured_offset = 0;
std::string configured_server;
int configure_calls = 0;
void configTime(long gmt_offset, int daylight_offset, const char *server) {
  configured_offset = gmt_offset;
  configured_server = server;
  ++configure_calls;
}

enum { WL_CONNECTED = 3, WIFI_STA = 1 };
struct WiFiManager {
  void setAPCallback(void (*)(WiFiManager *)) {}
  void setConnectTimeout(int) {}
  void setConfigPortalTimeout(int) {}
  bool autoConnect(const char *) { return true; }
};
struct {
  void setHostname(const char *) {}
  void mode(int) {}
  void setAutoReconnect(bool) {}
  void persistent(bool) {}
  void disconnect(bool, bool) {}
  void begin(const char *, const char *) {}
  int status() { return WL_CONNECTED; }
} WiFi;
struct {
  bool begin(const char *) { return true; }
  void addService(const char *, const char *, int) {}
} MDNS;
struct {
  void println(const char *) {}
} Serial;
struct {
  std::map<std::string, String> strings{{"ntp", "de.pool.ntp.org"}};
  std::map<std::string, int> ints{{"tz", 2}};
  void begin(const char *, bool) {}
  void end() {}
  int getInt(const char *key, int fallback) { return ints.count(key) ? ints[key] : fallback; }
  float getFloat(const char *, float fallback) { return fallback; }
  bool getBool(const char *, bool fallback) { return fallback; }
  uint32_t getULong(const char *, uint32_t fallback) { return fallback; }
  String getString(const char *key, const char *fallback) { return strings.count(key) ? strings[key] : String(fallback); }
} preferences;

const char *FIXED_SSID = "";
const char *FIXED_PASS = "";
const char *HOSTNAME = "Topband-Gateway";
void configModeCallback(WiFiManager *) {}
void setLed(int, int, int) {}

struct { double totalPower = 0; } victronData;
struct {
  std::map<std::string, float> floats;
  std::map<std::string, int> ints;
  std::map<std::string, std::vector<char>> blobs;
  void begin(const char *, bool) {}
  void end() {}
  float getFloat(const char *key, float fallback) { return floats.count(key) ? floats.at(key) : fallback; }
  void putFloat(const char *key, float value) { floats[key] = value; }
  int getInt(const char *key, int fallback) { return ints.count(key) ? ints.at(key) : fallback; }
  void putInt(const char *key, int value) { ints[key] = value; }
  size_t getBytesLength(const char *key) { return blobs.count(key) ? blobs.at(key).size() : 0; }
  size_t getBytes(const char *key, void *data, size_t len) {
    size_t size = getBytesLength(key);
    if (!size || size > len) return 0;
    std::memcpy(data, blobs.at(key).data(), size);
    return size;
  }
  void putBytes(const char *key, const void *data, size_t len) {
    const char *first = static_cast<const char *>(data);
    blobs[key].assign(first, first + len);
  }
  bool isKey(const char *key) { return ints.count(key) != 0; }
} histStore;
constexpr int HISTORY_LEN = 2;
int16_t powerHistory[HISTORY_LEN];
int historyIdx = 0;
void addToLog(String, bool) {}
#include "ntp_time_paths.h"

#ifdef DATED_ENERGY
auto &daily_in = daily_energy.in;
auto &daily_out = daily_energy.out;
int historyDay() { return daily_energy.day; }
#else
int historyDay() { return current_day; }
#endif

}  // namespace sketch

using namespace sketch;

int failures = 0;

void expect(bool ok, const std::string &what) {
  std::cout << (ok ? "ok   " : "FAIL ") << what << '\n';
  if (!ok) ++failures;
}

template <class F>
uint32_t elapsed(F run) {
  uint32_t start = fake_millis;
  run();
  return fake_millis - start;
}

void rebootEnergy() {
  fake_epoch = 0;
  fake_usec = 0;
  fake_millis = 1000;
  last_energy_calc = 0;
#ifdef DATED_ENERGY
  energy_sampled = energy_clock_valid = false;
#else
  last_flash_save = 0;
  current_day = -1;
#endif
  victronData.totalPower = 0;
  loadHistory();
}

void checkDailyEnergy() {
  setenv("TZ", "UTC-2", 1);
  tzset();
  constexpr time_t midnight = 1798754400;  // 2027-01-01 00:00:00 local, 2026-12-31 22:00:00 UTC
  histStore = {};
  rebootEnergy();
  fake_epoch = midnight - 1;
  calculateEnergy();
  fake_millis += 1;
  calculateEnergy();
  victronData.totalPower = 3600;
  fake_epoch += 2;
  fake_millis += 2000;
  calculateEnergy();
  expect(std::abs(daily_in[0] - 0.001) < 1e-7 && std::abs(daily_in[1] - 0.001) < 1e-7,
         "local midnight splits a 3.6 kW interval (today=" + std::to_string(daily_in[0]) +
             ", yesterday=" + std::to_string(daily_in[1]) + " kWh)");

  histStore = {};
  rebootEnergy();
  fake_epoch = midnight - 1;
  fake_usec = 750000;
  calculateEnergy();
  fake_millis += 1;
  calculateEnergy();
  fake_epoch = midnight;
  fake_usec = 250000;
  fake_millis += 500;
  victronData.totalPower = -3600;
  calculateEnergy();
  expect(std::abs(daily_out[0] - 0.00025) < 1e-7 && std::abs(daily_out[1] - 0.00025) < 1e-7,
         "subsecond midnight split works for discharge");

  histStore = {};
  rebootEnergy();
  fake_epoch = midnight - 1;
  calculateEnergy();
  calculateEnergy();
  daily_in[0] = 12;
  daily_out[0] = 8;
  saveHistory(false);
  const auto saved = histStore;
  for (int days : {0, 1, 2, 8}) {
    histStore = saved;
    rebootEnergy();
    calculateEnergy();
    expect(daily_in[0] == 12 && daily_out[0] == 8, "unsynced reboot leaves the saved history alone");
    fake_epoch = midnight - 1 + days * 86400;
    calculateEnergy();
    bool correctly_aged = true;
    for (int i = 0; i < 7; ++i) {
      correctly_aged &= daily_in[i] == (i == days ? 12 : 0) && daily_out[i] == (i == days ? 8 : 0);
    }
    expect(correctly_aged, "first sync after " + std::to_string(days) +
         " day(s) ages both counters (today=" + std::to_string(daily_in[0]) +
         ", yesterday=" + std::to_string(daily_in[1]) + " kWh)");
  }

  histStore = {};
  histStore.putFloat("i0", 5);
  histStore.putFloat("o1", 3);
  rebootEnergy();
  fake_epoch = midnight;
  calculateEnergy();
  calculateEnergy();
  expect(daily_in[0] == 5 && daily_out[1] == 3, "undated legacy history is adopted without shifting");
}

int main() {
  setenv("TZ", "UTC", 1);
  tzset();

  bootNetworkAndSettings();
  expect(configure_calls == 1 && configured_server == "de.pool.ntp.org" && configured_offset == 2 * 3600,
         "boot: configTime uses saved NTP settings (got " + configured_server + ", " +
             std::to_string(configured_offset) + " s, " + std::to_string(configure_calls) + " call)");
  preferences.strings["ntp"] = "  ";
  bootNetworkAndSettings();
  expect(configure_calls == 2 && configured_server == "pool.ntp.org",
         "boot: blank saved NTP server falls back to pool.ntp.org (got \"" + configured_server + "\")");

  fake_millis = 1000;
  calculateEnergy();
  fake_epoch = 0;
  std::string unsynced;
  unsigned long unsynced_ts = 1;
  uint32_t str_ms = elapsed([&] { unsynced = getTimeStr().value; });
  uint32_t data_ms = elapsed([&] { unsynced_ts = dataTimestamp(); });
  uint32_t energy_ms = elapsed([] { calculateEnergy(); });
  expect(str_ms == 0 && unsynced == "1s", "unsynced getTimeStr: " + std::to_string(str_ms) + " ms, \"" + unsynced + "\"");
  expect(data_ms == 0 && unsynced_ts == 0, "unsynced /data timestamp: " + std::to_string(data_ms) + " ms, ts=" + std::to_string(unsynced_ts));
  expect(energy_ms == 0 && historyDay() == -1, "unsynced calculateEnergy: " + std::to_string(energy_ms) + " ms");

  fake_epoch = 1795422896;  // 2026-11-23 08:34:56 UTC
  std::string synced;
  unsigned long synced_ts = 0;
  str_ms = elapsed([&] { synced = getTimeStr().value; });
  data_ms = elapsed([&] { synced_ts = dataTimestamp(); });
  energy_ms = elapsed([] { calculateEnergy(); });
  expect(str_ms == 0 && synced == "08:34:56", "synced getTimeStr: " + std::to_string(str_ms) + " ms, \"" + synced + "\"");
  expect(data_ms == 0 && synced_ts == 1795422896UL, "synced /data timestamp: " + std::to_string(data_ms) + " ms, ts=" + std::to_string(synced_ts));
  struct tm local;
  expect(energy_ms == 0 && historyDay() != -1 && readLocalTime(&local) && local.tm_mday == 23,
         "synced calculateEnergy: local clock is on day 23");
  const int synced_day = historyDay();
  daily_in[0] = 1;
  fake_epoch += 24 * 3600;
  calculateEnergy();
  expect(historyDay() == synced_day + 1 && daily_in[1] == 1 && daily_in[0] == 0, "day change shifts energy history once");

  checkDailyEnergy();

  if (failures) {
    std::cout << "FAIL: " << failures << " NTP/time and daily energy cases\n";
    return 1;
  }
  std::cout << "PASS: saved NTP settings applied at boot; time reads never wait; daily energy follows local dates\n";
}
