/*
 * ISIE 2027 — ESP32 + BME280 zone node.
 * Persistent boot_id via NVS; non-blocking Wi-Fi/MQTT.
 * Telemetry: zone/{ZONE_ID}/telemetry
 * Query downlink: zone/{ZONE_ID}/cmd  (payload JSON {"cmd":"query",...} or any non-empty)
 * On Query: publish one fresh sample immediately (cause=query).
 *
 * Duty cycle (S2+): sample + Serial every SAMPLE_MS (5 s ground truth);
 * MQTT publish every REPORT_PERIOD_MS (60 s) and immediately on Query.
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_BME280.h>
#include <Preferences.h>
#include "secrets.h"

#ifndef ZONE_ID
#define ZONE_ID 1
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef SAMPLE_MS
#define SAMPLE_MS 5000
#endif
#ifndef REPORT_PERIOD_MS
#define REPORT_PERIOD_MS 60000
#endif

Adafruit_BME280 bme;
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);
Preferences prefs;
char topicTelemetry[48];
char topicCmd[48];
uint32_t seq = 0;
uint32_t boot_id = 0;
uint32_t last_qid = 0;
unsigned long lastSampleMs = 0;
unsigned long lastReportMs = 0;
unsigned long lastWifiTry = 0;
unsigned long lastMqttTry = 0;
bool sensor_ok = false;
volatile bool query_pending = false;
volatile uint32_t query_qid = 0;

// Build JSON sample; always print to Serial; optionally publish MQTT.
void emitSample(const char *cause, uint32_t qid, bool do_mqtt) {
  unsigned long now = millis();
  float t = sensor_ok ? bme.readTemperature() : NAN;
  float h = sensor_ok ? bme.readHumidity() : NAN;
  bool ok = sensor_ok && !isnan(t) && !isnan(h);

  StaticJsonDocument<320> doc;
  doc["zone_id"] = ZONE_ID;
  doc["seq"] = seq++;
  doc["boot_id"] = boot_id;
  doc["T"] = ok ? t : -999;
  doc["RH"] = ok ? h : -999;
  doc["ts_ms"] = now;
  doc["read_ok"] = ok ? 1 : 0;
  doc["sensor"] = "BME280";
  doc["rssi"] = (WiFi.status() == WL_CONNECTED) ? WiFi.RSSI() : 0;
  doc["cause"] = cause;
  if (qid != 0) doc["qid"] = qid;

  char buf[320];
  size_t n = serializeJson(doc, buf);
  if (do_mqtt) {
    bool pub = mqtt.connected() && mqtt.publish(topicTelemetry, (uint8_t *)buf, n, false);
    Serial.print(pub ? "TX " : "TX_SKIP ");
  } else {
    Serial.print("SAMPLE ");
  }
  Serial.println(buf);
}

void onMqttMessage(char *topic, byte *payload, unsigned int length) {
  StaticJsonDocument<128> doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  const char *cmd = "query";
  uint32_t qid = 0;
  if (!err) {
    if (doc["cmd"].is<const char *>()) cmd = doc["cmd"];
    if (doc["qid"].is<uint32_t>()) qid = doc["qid"];
  }
  if (strcmp(cmd, "query") != 0 && length > 0) {
    // any non-empty payload still treated as query (simple test clients)
    cmd = "query";
  }
  if (strcmp(cmd, "query") == 0) {
    query_qid = qid;
    query_pending = true;
    Serial.print("CMD query qid=");
    Serial.println(qid);
  }
}

bool connectMqtt() {
  String cid = String("zone") + ZONE_ID + "-" + String(boot_id);
  if (!mqtt.connect(cid.c_str())) return false;
  mqtt.subscribe(topicCmd);
  Serial.print("SUB ");
  Serial.println(topicCmd);
  return true;
}

void ensureLinks(unsigned long now) {
  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastWifiTry > 5000) {
      lastWifiTry = now;
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }
    return;
  }
  if (!mqtt.connected() && now - lastMqttTry > 5000) {
    lastMqttTry = now;
    connectMqtt();
  }
}

void setup() {
  Serial.begin(115200);
  prefs.begin("isie", false);
  boot_id = prefs.getUInt("boots", 0) + 1;
  prefs.putUInt("boots", boot_id);
  prefs.end();

  Wire.begin(21, 22);
  sensor_ok = bme.begin(0x76);
  if (!sensor_ok) sensor_ok = bme.begin(0x77);

  snprintf(topicTelemetry, sizeof(topicTelemetry), "zone/%d/telemetry", ZONE_ID);
  snprintf(topicCmd, sizeof(topicCmd), "zone/%d/cmd", ZONE_ID);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setSocketTimeout(2);
  mqtt.setCallback(onMqttMessage);
  mqtt.setBufferSize(512);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("ZONE_ID=");
  Serial.print(ZONE_ID);
  Serial.print(" boot_id=");
  Serial.print(boot_id);
  Serial.print(" SAMPLE_MS=");
  Serial.print(SAMPLE_MS);
  Serial.print(" REPORT_PERIOD_MS=");
  Serial.print(REPORT_PERIOD_MS);
  Serial.print(" BME280=");
  Serial.println(sensor_ok ? "OK" : "FAIL");
  unsigned long t0 = millis();
  lastSampleMs = t0;
  lastReportMs = t0;
}

void loop() {
  unsigned long now = millis();
  ensureLinks(now);
  if (mqtt.connected()) mqtt.loop();

  if (query_pending) {
    noInterrupts();
    uint32_t qid = query_qid;
    query_pending = false;
    interrupts();
    last_qid = qid;
    emitSample("query", qid, true);
    lastSampleMs = millis();
    lastReportMs = lastSampleMs;  // reset periodic MQTT cadence after on-demand
    return;
  }

  // Full-rate Serial ground truth every SAMPLE_MS
  if (now - lastSampleMs >= SAMPLE_MS) {
    lastSampleMs = now;
    bool due_report = (now - lastReportMs >= REPORT_PERIOD_MS);
    if (due_report) {
      lastReportMs = now;
      emitSample("periodic", 0, true);
    } else {
      emitSample("sample", 0, false);
    }
  }
}
