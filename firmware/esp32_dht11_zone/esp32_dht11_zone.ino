/*
 * DHT11 zone node. HTTP to the dashboard (no MQTT broker).
 * Serial every 5 s. POST every 60 s, and immediately on query.
 * +  -> 3V3,  out -> GPIO4,  - -> GND
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <Preferences.h>
#include "secrets.h"

#ifndef ZONE_ID
#define ZONE_ID 1
#endif
#ifndef DHT_PIN
#define DHT_PIN 4
#endif
#ifndef DHTTYPE
#define DHTTYPE DHT11
#endif
#ifndef SAMPLE_MS
#define SAMPLE_MS 5000
#endif
#ifndef REPORT_PERIOD_MS
#define REPORT_PERIOD_MS 60000
#endif
#ifndef GATEWAY_PORT
#define GATEWAY_PORT 8080
#endif

DHT dht(DHT_PIN, DHTTYPE);
Preferences prefs;
uint32_t seq = 0;
uint32_t boot_id = 0;
unsigned long lastSampleMs = 0;
unsigned long lastReportMs = 0;
unsigned long lastWifiTry = 0;
unsigned long lastCmdPoll = 0;
bool query_pending = false;
uint32_t query_qid = 0;

bool postJson(const char *path, const char *body) {
  if (WiFi.status() != WL_CONNECTED) return false;
  HTTPClient http;
  String url = String("http://") + GATEWAY_HOST + ":" + GATEWAY_PORT + path;
  http.begin(url);
  http.addHeader("Content-Type", "application/json");
  http.setTimeout(2000);
  int code = http.POST((uint8_t *)body, strlen(body));
  http.end();
  return code > 0 && code < 300;
}

void emitSample(const char *cause, uint32_t qid, bool do_post) {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  bool ok = !(isnan(t) || isnan(h));
  StaticJsonDocument<320> doc;
  doc["zone_id"] = ZONE_ID;
  doc["seq"] = seq++;
  doc["boot_id"] = boot_id;
  doc["T"] = ok ? t : -999;
  doc["RH"] = ok ? h : -999;
  doc["ts_ms"] = millis();
  doc["read_ok"] = ok ? 1 : 0;
  doc["sensor"] = "DHT11";
  doc["rssi"] = (WiFi.status() == WL_CONNECTED) ? WiFi.RSSI() : 0;
  doc["cause"] = cause;
  if (qid) doc["qid"] = qid;
  char buf[320];
  serializeJson(doc, buf);
  bool sent = false;
  if (do_post) sent = postJson("/api/telemetry", buf);
  Serial.print(do_post ? (sent ? "TX " : "TX_SKIP ") : "SAMPLE ");
  Serial.println(buf);
}

void pollCmd() {
  if (WiFi.status() != WL_CONNECTED) return;
  HTTPClient http;
  String url = String("http://") + GATEWAY_HOST + ":" + GATEWAY_PORT + "/api/cmd?zone=" + ZONE_ID;
  http.begin(url);
  http.setTimeout(1500);
  if (http.GET() == 200) {
    String payload = http.getString();
    StaticJsonDocument<512> doc;
    DeserializationError err = deserializeJson(doc, payload);
    if (err) {
      Serial.print("CMD_JSON_ERR ");
      Serial.print(err.c_str());
      Serial.print(" len=");
      Serial.println(payload.length());
    } else if (strcmp(doc["cmd"] | "", "query") == 0) {
      query_qid = doc["qid"] | 0;
      query_pending = true;
    }
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  prefs.begin("isie", false);
  boot_id = prefs.getUInt("boots", 0) + 1;
  prefs.putUInt("boots", boot_id);
  prefs.end();
  dht.begin();
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("ZONE ");
  Serial.print(ZONE_ID);
  Serial.print(" boot ");
  Serial.println(boot_id);
  lastSampleMs = millis();
  lastReportMs = millis();
}

void loop() {
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED && now - lastWifiTry > 5000) {
    lastWifiTry = now;
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  }
  if (!query_pending && now - lastCmdPoll > 2000) {
    lastCmdPoll = now;
    pollCmd();
  }
  if (query_pending) {
    uint32_t qid = query_qid;
    query_pending = false;
    emitSample("query", qid, true);
    lastSampleMs = millis();
    lastReportMs = lastSampleMs;
    return;
  }
  if (now - lastSampleMs < SAMPLE_MS) return;
  lastSampleMs = now;
  bool due = now - lastReportMs >= REPORT_PERIOD_MS;
  if (due) {
    lastReportMs = now;
    // Held-out nights: one POST per minute so 30% loss can open the Query gate.
    emitSample("periodic", 0, true);
  } else {
    // Serial-only between reports (no HTTP) — keeps Serial Monitor live.
    emitSample("sample", 0, false);
  }
}

