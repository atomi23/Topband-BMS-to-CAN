#include <cassert>
#include <functional>
#include <iostream>
#include <map>
#include <memory>

#include "arduino_string.h"

bool operator!=(const String &left, const String &right) { return left.bytes() != right.bytes(); }

enum HTTPMethod { HTTP_ANY, HTTP_GET, HTTP_POST };
enum HTTPAuthMethod { BASIC_AUTH };
struct {
  const char *softAPIP() const { return "192.168.4.1"; }
} WiFi;

struct Middleware {
  using Callback = std::function<bool()>;
  using Function = std::function<bool(struct WebServer &, Callback)>;
};
struct WebServer {
  using THandlerFunction = std::function<void()>;
  std::map<std::pair<std::string, HTTPMethod>, THandlerFunction> routes;
  std::map<std::pair<std::string, HTTPMethod>, THandlerFunction> uploads;
  Middleware::Function middleware;
  std::map<std::string, String> args;
  std::string user, password, challenge, localAddress = WiFi.softAPIP();
  String host = "gateway.test";
  String origin;
  HTTPMethod verb;
  int status;
  int calls = 0;
  int authChecks = 0;

  void on(const char *path, HTTPMethod method, THandlerFunction handler) {
    assert(routes.emplace(std::make_pair(path, method), handler).second);
  }
  void on(const char *path, THandlerFunction handler) { on(path, HTTP_ANY, handler); }
  void on(const char *path, HTTPMethod method, THandlerFunction handler, THandlerFunction upload) {
    if (routes.emplace(std::make_pair(path, method), handler).second) {
      uploads.emplace(std::make_pair(path, method), upload);
    }
  }
  void addMiddleware(Middleware::Function fn) { middleware = fn; }
  void collectHeaders(const char *keys[], size_t size) {
    assert(size == 1 && std::string(keys[0]) == "Origin");
  }
  void send(int code, const char * = nullptr, const char * = nullptr) { status = code; }
  bool authenticate(const char *name, const char *pass) {
    ++authChecks;
    return user == name && password == pass;
  }
  void requestAuthentication(HTTPAuthMethod method, const char *realm) {
    assert(method == BASIC_AUTH);
    challenge = realm;
    send(401);
  }
  HTTPMethod method() const { return verb; }
  WebServer &client() { return *this; }
  const std::string &localIP() const { return localAddress; }
  String hostHeader() const { return host; }
  String header(const char *name) const { return std::string(name) == "Origin" ? origin : String(); }
  bool hasArg(const char *name) const { return args.count(name); }
  String arg(const char *name) const { return hasArg(name) ? args.at(name) : String(); }

  void request(const char *path, HTTPMethod method, const char *name = "", const char *pass = "") {
    verb = method;
    user = name;
    password = pass;
    status = authChecks = 0;
    challenge.clear();
    auto handler = routes.find({path, method});
    if (handler == routes.end()) handler = routes.find({path, HTTP_ANY});
    assert(handler != routes.end());
    auto upload = uploads.find({path, method});
    if (upload != uploads.end()) upload->second();
    if (middleware) middleware(*this, [&handler]() { handler->second(); return true; });
    else handler->second();
  }
} server;

struct {
  std::map<std::string, String> store;
  bool writable = true;
  bool begin(const char *, bool) { return true; }
  void end() {}
  bool remove(const char *key) { return writable && store.erase(key); }
  int putString(const char *key, const String &value) {
    if (!writable) return 0;
    store[key] = value;
    return value.length();
  }
  String getString(const char *key, const char *fallback) {
    return store.count(key) ? store.at(key) : String(fallback);
  }
} preferences;

class WiFiManager {
public:
  std::unique_ptr<WebServer> server;
  int uploadCalls = 0;

  void startPortal() {
    server.reset(new WebServer());
    if (createServer) createServer();
    for (const char *path : {"/", "/wifi", "/wifisave", "/restart", "/erase", "/update"}) {
      server->on(path, [this]() { ++server->calls; server->send(200); });
    }
    server->on("/generate_204", [this]() { server->send(302); });
    server->on("/u", HTTP_POST, [this]() { handleUpdateDone(); }, [this]() { handleUpdating(); });
  }

protected:
  void setWebServerCallback(std::function<void()> callback) { createServer = callback; }
  void handleUpdating() { ++uploadCalls; }
  void handleUpdateDone() { ++server->calls; server->send(200); }

private:
  std::function<void()> createServer;
};

#include "web_ui_login_sketch.h"

void checkPortal(bool enabled, const char *password) {
  GatewayWiFiManager wm;
  wm.protectPortal();
  wm.startPortal();
  const std::pair<const char *, HTTPMethod> requests[] = {
    {"/", HTTP_GET}, {"/wifi", HTTP_GET}, {"/wifisave", HTTP_POST},
    {"/restart", HTTP_GET}, {"/erase", HTTP_GET}, {"/update", HTTP_GET}, {"/u", HTTP_POST},
  };
  wm.server->host = "connectivitycheck.example";
  wm.server->request("/generate_204", HTTP_GET);
  assert(wm.server->status == 302 && wm.server->authChecks == 0 && wm.server->challenge.empty());
  for (const auto &route : requests) {
    wm.server->localAddress = WiFi.softAPIP();
    const int before = wm.server->calls;
    const int uploads = wm.uploadCalls;
    const int expectedUploads = std::string(route.first) == "/u" ? 1 : 0;
    wm.server->request(route.first, route.second);
    assert(wm.server->status == 200 && wm.server->calls == before + 1);
    assert(wm.server->authChecks == 0 && wm.server->challenge.empty());
    assert(wm.uploadCalls == uploads + expectedUploads);

    wm.server->localAddress = "192.168.1.12";
    if (enabled) {
      wm.server->request(route.first, route.second);
      assert(wm.server->status == 401 && wm.server->challenge == "Topband");
      assert(wm.server->calls == before + 1 && wm.uploadCalls == uploads + expectedUploads);
      wm.server->request(route.first, route.second, "admin", "wrong");
      assert(wm.server->status == 401 && wm.server->challenge == "Topband");
      assert(wm.server->calls == before + 1 && wm.uploadCalls == uploads + expectedUploads);
    }
    wm.server->request(route.first, route.second, enabled ? "admin" : "", password);
    assert(wm.server->status == 200 && wm.server->calls == before + 2);
    assert(wm.uploadCalls == uploads + 2 * expectedUploads);
  }
}

int main() {
  registerRoutes();
  const char *first = "web-ui-fixture-pass";
  const char *replacement = "replacement-fixture-pass";
  const std::pair<const char *, HTTPMethod> requests[] = {
    {"/", HTTP_GET}, {"/data", HTTP_GET}, {"/sim", HTTP_GET}, {"/save", HTTP_POST},
    {"/svc/bms", HTTP_GET}, {"/svc/bms/time", HTTP_GET}, {"/svc/bms/time/set", HTTP_GET},
    {"/svc/autocfg/apply", HTTP_GET}, {"/ha/discovery/send", HTTP_GET},
    {"/ha/discovery/clear", HTTP_GET}, {"/sd/download", HTTP_GET}, {"/sd/spy", HTTP_GET},
    {"/sd/clear", HTTP_GET}, {"/sd/list", HTTP_GET},
  };
  assert(server.routes.size() == sizeof(requests) / sizeof(requests[0]));
  loadPassword();
  checkPortal(false, "");
  for (const auto &route : requests) {
    server.request(route.first, route.second);
    assert(server.status == (std::string(route.first) == "/save" ? 303 : 200));
    assert(server.authChecks == 0 && server.challenge.empty());
  }
  std::cout << "PASS all 14 routes open by default without an auth check\n";

  server.args = {{"web_pw", first}};
  server.request("/save", HTTP_GET);
  assert(server.status == 303 && preferences.store.empty());
  server.origin = "http://elsewhere.test";
  server.request("/save", HTTP_POST);
  assert(server.status == 403 && preferences.store.empty());
  server.origin = "http://gateway.test";
  server.request("/save", HTTP_POST);
  assert(server.status == 303 && preferences.store.at("web_pw").bytes() == first);
  loadPassword();
  checkPortal(true, first);
  server.args.clear();
  for (const auto &route : requests) {
    const int before = server.calls;
    for (const auto &credentials : {std::make_pair("", ""), std::make_pair("admin", "wrong"),
                                    std::make_pair("wrong", first)}) {
      server.request(route.first, route.second, credentials.first, credentials.second);
      assert(server.status == 401 && server.challenge == "Topband" && server.calls == before);
    }
    server.request(route.first, route.second, "admin", first);
    assert(server.status == (std::string(route.first) == "/save" ? 303 : 200));
    assert(server.challenge.empty() && server.calls == before + 1);
  }
  std::cout << "PASS all 14 routes challenge missing/wrong credentials and dispatch only with admin login\n";
  std::cout << "PASS setup hotspot does not challenge or interrupt captive redirects; station portal protects routes and OTA upload writes\n";

  server.args = {{"web_pw", ""}};
  server.request("/save", HTTP_POST, "admin", first);
  assert(server.status == 303 && preferences.store.at("web_pw").bytes() == first);
  server.args = {{"web_pw", replacement}};
  preferences.writable = false;
  server.request("/save", HTTP_POST, "admin", first);
  assert(server.status == 500 && preferences.store.at("web_pw").bytes() == first);
  preferences.writable = true;
  server.request("/save", HTTP_POST, "admin", first);
  assert(server.status == 303 && preferences.store.at("web_pw").bytes() == replacement);
  loadPassword();
  server.request("/data", HTTP_GET, "admin", first);
  assert(server.status == 401);
  server.args = {{"web_pw", first}, {"web_pw_clear", "on"}};
  server.request("/save", HTTP_GET, "admin", replacement);
  assert(server.status == 303 && preferences.store.at("web_pw").bytes() == replacement);
  server.request("/save", HTTP_POST);
  assert(server.status == 401 && preferences.store.at("web_pw").bytes() == replacement);
  server.origin = "http://elsewhere.test";
  server.request("/save", HTTP_POST, "admin", replacement);
  assert(server.status == 403 && preferences.store.at("web_pw").bytes() == replacement);
  server.origin = "http://gateway.test";
  server.request("/save", HTTP_POST, "admin", replacement);
  assert(server.status == 303 && !preferences.store.count("web_pw"));
  loadPassword();
  server.request("/data", HTTP_GET);
  assert(server.status == 200 && server.authChecks == 0);
  std::cout << "PASS blank preserves, replace rotates, explicit clear disables after reload; GET and cross-origin forms cannot manage the password\n";

  std::string accented;
  for (int i = 0; i < 91; ++i) accented += "\xc3\xa9";
  for (const std::string &tooLong : {std::string(181, 'a'), accented}) {
    server.args = {{"web_pw", tooLong.c_str()}};
    server.request("/save", HTTP_POST);
    assert(server.status == 400 && !preferences.store.count("web_pw"));
  }
  const std::string accentedMax = accented.substr(2);
  server.args = {{"web_pw", accentedMax.c_str()}};
  server.request("/save", HTTP_POST);
  assert(server.status == 303 && preferences.store.at("web_pw").bytes() == accentedMax);
  loadPassword();
  const std::string asciiMax(180, 'a');
  server.args = {{"web_pw", asciiMax.c_str()}};
  server.request("/save", HTTP_POST, "admin", accentedMax.c_str());
  assert(server.status == 303 && preferences.store.at("web_pw").bytes() == asciiMax);
  std::cout << "PASS server rejects passwords over 180 UTF-8 bytes (181 ASCII, 91 x U+00E9) and accepts exactly 180\n";
}
