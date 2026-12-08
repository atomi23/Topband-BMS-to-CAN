#include <cstdio>
#include <map>
#include <set>
#include <vector>

#include "arduino_string.h"

struct File {
  std::vector<std::string> entries;
  std::string basename;
  size_t index = 0;
  bool directory = false;

  File openNextFile() {
    File file;
    if (index < entries.size()) file.basename = entries[index++];
    return file;
  }
  explicit operator bool() const { return directory || !basename.empty(); }
  const char *name() const { return basename.c_str(); }
  bool isDirectory() const { return directory; }
  void close() {}
};

static struct Card {
  std::set<std::string> files;
  std::set<std::string> directories;
  std::set<std::string> removeFailures;

  File open(const char *path) const {
    File file;
    if (std::string(path) == "/") {
      file.directory = true;
      for (const auto &entry : files) {
        if (entry.find('/', 1) == std::string::npos) file.entries.push_back(entry.substr(1));
      }
      for (const auto &entry : directories) file.entries.push_back(entry.substr(1));
    } else if (directories.count(path) || files.count(path)) {
      file.basename = path + 1;
      file.directory = directories.count(path) != 0;
    }
    return file;
  }
  bool exists(const String &path) const {
    return files.count(path.bytes()) || directories.count(path.bytes());
  }
  bool remove(const String &path) {
    if (removeFailures.count(path.bytes())) return false;
    return files.erase(path.bytes()) || directories.erase(path.bytes());
  }
} SD;

static struct Server {
  std::map<std::string, String> args;
  int status = 0;

  bool hasArg(const char *key) const { return args.count(key) != 0; }
  String arg(const char *key) const { return args.at(key); }
  void send(int code, const char *, const char *) { status = code; }
} server;

static bool sd_ok = true;

#include "sd_delete_paths.h"

int main(int argc, char **argv) {
  const char *source = argc > 1 ? argv[1] : "sketch";
  bool passed = true;
  const auto check = [&](bool condition, const char *message) {
    if (!condition) {
      std::fprintf(stderr, "FAIL %s: %s\n", source, message);
      passed = false;
    }
  };

  server.args = {{"all", "1"}};
  SD.files = {"/log.csv", "/spy.txt", "/notes.txt", "/log-backup.csv", "/backup/log.csv"};
  handleSDDelete();
  check(server.status == 200, "bulk wipe did not return HTTP 200");
  check(!SD.exists("/log.csv") && !SD.exists("/spy.txt"), "bulk wipe left firmware logs");
  check(SD.exists("/notes.txt"), "bulk wipe deleted unrelated root file /notes.txt");
  check(SD.exists("/log-backup.csv"), "bulk wipe deleted unrelated root file /log-backup.csv");
  check(SD.exists("/backup/log.csv"), "bulk wipe deleted nested /backup/log.csv");

  SD.files.clear();
  server.status = 0;
  handleSDDelete();
  check(server.status == 200 && SD.files.empty(), "empty SD wipe did not succeed");

  SD.directories = {"/log.csv"};
  handleSDDelete();
  check(SD.directories.count("/log.csv") == 1, "bulk wipe deleted a directory named /log.csv");
  SD.directories.clear();

  sd_ok = false;
  SD.files = {"/log.csv"};
  handleSDDelete();
  check(server.status == 500 && SD.exists("/log.csv"), "unmounted SD wipe did not return HTTP 500 without deleting");

  sd_ok = true;
  server.args.clear();
  handleSDDelete();
  check(server.status == 400 && SD.exists("/log.csv"), "missing arguments did not return HTTP 400 without deleting");

  SD.files.insert("/notes.txt");
  server.args = {{"file", "/notes.txt"}, {"all", "1"}};
  handleSDDelete();
  check(server.status == 200 && !SD.exists("/notes.txt") && SD.exists("/log.csv"),
        "explicit file deletion did not take precedence over the bulk wipe");

  SD.removeFailures = {"/log.csv"};
  server.args = {{"file", "/log.csv"}};
  handleSDDelete();
  if (server.status != 500) std::fprintf(stderr, "Single delete returned HTTP %d\n", server.status);
  check(server.status == 500 && SD.exists("/log.csv"),
        "failed single-file removal did not return HTTP 500 with the log still on disk");

  SD.files.insert("/spy.txt");
  server.args = {{"all", "1"}};
  handleSDDelete();
  if (server.status != 500) std::fprintf(stderr, "Partial bulk delete returned HTTP %d\n", server.status);
  check(server.status == 500 && SD.exists("/log.csv") && !SD.exists("/spy.txt"),
        "partial bulk removal did not attempt both logs and return HTTP 500");

  if (passed) std::printf("PASS %s: bulk wipe removes only firmware logs; empty, error and single-file cases OK\n", source);
  return !passed;
}
