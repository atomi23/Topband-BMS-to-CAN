#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <map>
#include <string>
#include <vector>

class String {
  std::string value;

 public:
  explicit String(int n) : value(std::to_string(n)) {}
  const char *c_str() const { return value.c_str(); }
  friend String operator+(const char *prefix, String s) {
    s.value.insert(0, prefix);
    return s;
  }
};

struct {
  std::map<std::string, std::vector<unsigned char>> blobs;
  int idx = -1;
  int count = -1;
  bool readError = false;

  void begin(const char *, bool) {}
  void end() {}
  float getFloat(const char *key, float fallback) {
    return std::strcmp(key, "i0") == 0 ? 1.25f : fallback;
  }
  int getInt(const char *key, int fallback) const {
    const int value = std::strcmp(key, "hcount") == 0 ? count : idx;
    return value != -1 ? value : fallback;
  }
  void putInt(const char *key, int value) { (std::strcmp(key, "hcount") == 0 ? count : idx) = value; }
  size_t getBytesLength(const char *key) const { return blobs.count(key) ? blobs.at(key).size() : 0; }
  size_t getBytes(const char *key, void *dest, size_t len) const {
    const auto entry = blobs.find(key);
    if (entry == blobs.end() || (readError && std::strcmp(key, "hdat") == 0)) return 0;
    const auto &blob = entry->second;
    if (blob.empty() || len < blob.size()) return 0;
    std::memcpy(dest, blob.data(), blob.size());
    return blob.size();
  }
  void putBytes(const char *key, const void *src, size_t len) {
    const auto *bytes = static_cast<const unsigned char *>(src);
    blobs[key].assign(bytes, bytes + len);
  }
} histStore;

struct { float totalPower; } victronData;
void addToLog(const char *, bool) {}
bool readLocalTime(struct tm *, time_t) { return false; }

#include "power_history_sketch.h"

bool check(bool condition, const char *what) {
  if (!condition) std::printf("FAIL: %s\n", what);
  return condition;
}

bool emptyHistory() {
  return historyIdx == 0 && historyCount == 0 && std::all_of(powerHistory, powerHistory + HISTORY_LEN,
                                       [](int32_t sample) { return sample == 0; });
}

int main(int argc, char **argv) {
  if (argc != 2) return 2;
  std::printf("%s\n", argv[1]);
  const int watts[] = {33600, -33600, 32000};
  bool ok = true;
  historyIdx = HISTORY_LEN - 1;
  historyCount = HISTORY_LEN - 1;
  for (int sample : watts) {
    const int idx = historyIdx;
    victronData.totalPower = sample;
    updateHistory();
    if (powerHistory[idx] != sample) {
      std::printf("FAIL: updateHistory stored %ld W for %+d W\n",
                  static_cast<long>(powerHistory[idx]), sample);
      ok = false;
    }
  }
  ok &= check(historyIdx == 2, "ring wraps after its last slot");
  ok &= check(historyCount == HISTORY_LEN, "sample count saturates when ring wraps");
  if (ok) std::puts("PASS: updateHistory preserves +33600/-33600/32000 W");

  int16_t legacy[HISTORY_LEN] = {};
  for (int i = 0; i < HISTORY_LEN; ++i) legacy[i] = (i % 2 == 0 ? 31000 : -31000) + i;
  legacy[1] = INT16_MIN;
  legacy[HISTORY_LEN - 1] = INT16_MAX;
  histStore.putBytes("hdat", legacy, sizeof(legacy));
  auto &blob = histStore.blobs.at("hdat");
  histStore.idx = 17;
  loadHistory();
  ok &= check(historyIdx == 17 && std::equal(legacy, legacy + HISTORY_LEN, powerHistory),
              "legacy ring preserves every signed sample and index");
  ok &= check(historyCount == HISTORY_LEN, "legacy rings with unknown count retain their entire history");
  ok &= check(daily_energy.in[0] == 1.25f, "daily energy still loads");
  saveHistory(false);
  ok &= check(blob.size() == sizeof(legacy), "energy-only save leaves the graph untouched");

  for (int sample : watts) {
    victronData.totalPower = sample;
    updateHistory();
  }
  saveHistory(true);
  ok &= check(blob.size() == HISTORY_LEN * sizeof(int32_t), "new graph has 32-bit samples");
  std::fill(powerHistory, powerHistory + HISTORY_LEN, 0);
  historyIdx = 0;
  loadHistory();
  ok &= check(historyIdx == 20 && std::equal(watts, watts + 3, powerHistory + 17) &&
              powerHistory[16] == legacy[16] && powerHistory[20] == legacy[20],
              "new graph reloads wide samples, legacy neighbors and the ring index");

  histStore.readError = true;
  loadHistory();
  ok &= check(emptyHistory(), "read failure clears the ring and resets the index");
  histStore.readError = false;
  histStore.idx = HISTORY_LEN;
  loadHistory();
  ok &= check(emptyHistory(), "out-of-range index clears the ring");
  histStore.idx = 17;
  blob.pop_back();
  loadHistory();
  ok &= check(emptyHistory(), "invalid blob size clears the ring");
  blob.clear();
  histStore.idx = -1;
  loadHistory();
  ok &= check(emptyHistory(), "no saved graph starts with an empty ring");
  for (int sample : {1200, 0, -800}) {
    victronData.totalPower = sample;
    updateHistory();
  }
  saveHistory(true);
  historyCount = 0;
  loadHistory();
  ok &= check(historyIdx == 3 && historyCount == 3 && powerHistory[1] == 0,
              "partial graph saves and restores its count, including measured zero");
  if (ok) std::puts("PASS: legacy migration, 32-bit save/reload, missing and invalid history");
  return !ok;
}
