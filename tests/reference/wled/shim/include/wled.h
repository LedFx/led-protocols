// What the original files of WLED need from the rest of it: a strip that only keeps the
// colors, and a clock and sockets that main.cpp drives. The names, numbers and first
// values are those of wled00/wled.h, const.h and FX.h of WLED 16.1.0.
#pragma once

#include <Arduino.h>
#include <AsyncUDP.h>

#include <map>
#include <vector>

#include "../network/Network.h"
#include "ESPAsyncE131.h"

using std::min;

#define VERSION 2612240
#define DEBUG_PRINTLN(x)
#define DEBUG_PRINTF_P(...)

#define E131_MAX_UNIVERSE_COUNT 12  // of an ESP32 without Ethernet

#define REALTIME_MODE_INACTIVE 0
#define REALTIME_MODE_GENERIC 1
#define REALTIME_MODE_UDP 2
#define REALTIME_MODE_HYPERION 3
#define REALTIME_MODE_E131 4
#define REALTIME_MODE_ADALIGHT 5
#define REALTIME_MODE_ARTNET 6
#define REALTIME_MODE_TPM2NET 7
#define REALTIME_MODE_DDP 8

#define REALTIME_OVERRIDE_NONE 0
#define REALTIME_OVERRIDE_ONCE 1

#define DMX_MODE_DISABLED 0
#define DMX_MODE_SINGLE_RGB 1
#define DMX_MODE_SINGLE_DRGB 2
#define DMX_MODE_EFFECT 3
#define DMX_MODE_MULTIPLE_RGB 4
#define DMX_MODE_MULTIPLE_DRGB 5
#define DMX_MODE_MULTIPLE_RGBW 6
#define DMX_MODE_EFFECT_W 7
#define DMX_MODE_EFFECT_SEGMENT 8
#define DMX_MODE_EFFECT_SEGMENT_W 9
#define DMX_MODE_PRESET 10

#define CALL_MODE_NOTIFICATION 3
#define CALL_MODE_WS_SEND 11
#define JSON_LOCK_SERIAL 16
#define JSON_LOCK_NOTIFY 18
#define ERR_NOBUF 3

#define RGBW32(r, g, b, w) \
  (uint32_t((byte(w) << 24) | (byte(r) << 16) | (byte(g) << 8) | (byte(b))))
#define R(c) (byte((c) >> 16))
#define G(c) (byte((c) >> 8))
#define B(c) (byte(c))
#define W(c) (byte((c) >> 24))
#define BLACK (uint32_t)0x000000

inline uint8_t qadd8(uint8_t a, uint8_t b) { return min(255, a + b); }

// An effect changes no LED here. Only the modes that address LEDs are tested.
struct Segment {
  bool freeze = false, reverse = false, mirror = false, reverse_y = false;
  bool mirror_y = false, transpose = false;
  uint8_t mode = 0, speed = 0, intensity = 0, palette = 0, opacity = 255, map1D2D = 0;
  uint32_t colors[3] = {};
  void clear() {}
  void setMode(uint8_t value) { mode = value; }
  void setPalette(uint8_t value) { palette = value; }
  void setOpacity(uint8_t value) { opacity = value; }
  void setColor(uint8_t slot, uint32_t c) { colors[slot] = c; }
};

struct Strip {
  std::vector<uint32_t> buffer, shown;
  unsigned long lastShow = 0;
  Segment segment;
  unsigned getLengthTotal() const { return buffer.size(); }
  void fill(uint32_t c) { std::fill(buffer.begin(), buffer.end(), c); }
  void show() { shown = buffer; lastShow = millis(); }
  void trigger() {}
  unsigned long getLastShow() const { return lastShow; }
  uint16_t getFrameTime() const { return 1000 / 42; }
  void setBrightness(uint8_t, bool = false) {}
  uint32_t getPixelColor(unsigned i) const { return buffer[i]; }
  void setRealtimePixelColor(unsigned i, uint32_t c) {
    if (i < buffer.size()) buffer[i] = c;  // as Segment and setPixelColor do
  }
  unsigned getSegmentsNum() const { return 1; }
  unsigned getModeCount() const { return 200; }
  Segment& getSegment(size_t) { return segment; }
  Segment& getMainSegment() { return segment; }
};

struct NodeStruct {
  uint8_t age = 0, nodeType = 0, ip[4] = {};
  uint32_t build = 0;
  String nodeName;
};
typedef std::map<uint8_t, NodeStruct> NodesMap;
#define WLED_MAX_NODES 30

struct WiFiUDP {
  std::vector<std::vector<uint8_t>> waiting;
  std::vector<uint8_t> packet;
  size_t parsePacket();
  int read(uint8_t* buffer, size_t length);
  void flush() { packet.clear(); }
  IPAddress remoteIP() const { return IPAddress(127, 0, 0, 2); }
  void beginPacket(IPAddress, uint16_t) {}
  void write(const uint8_t*, size_t) {}
  void endPacket() {}
};
inline void udpDropRXBuffer(WiFiUDP& udp) { udp.flush(); }
inline size_t udpParse(WiFiUDP& udp, size_t maxBufSize) {
  size_t result = udp.parsePacket();
  if (result > maxBufSize) {
    udpDropRXBuffer(udp);
    return 0;
  } else return result;
}

struct WiFiConfig { IPAddress staticIP{0, 0, 0, 0}; };

#ifdef SHIM_MAIN
#define WLED_GLOBAL
#define _INIT(x) = x
#else
#define WLED_GLOBAL extern
#define _INIT(x)
#endif

WLED_GLOBAL Strip strip;
WLED_GLOBAL WiFiUDP notifierUdp, notifier2Udp, rgbUdp;
WLED_GLOBAL bool udpConnected _INIT(true), udp2Connected _INIT(false), udpRgbConnected _INIT(true);
WLED_GLOBAL byte bri _INIT(128), briT _INIT(128), briLast _INIT(128);
WLED_GLOBAL byte realtimeMode _INIT(REALTIME_MODE_INACTIVE), realtimeOverride _INIT(0);
WLED_GLOBAL unsigned long realtimeTimeout _INIT(0);
WLED_GLOBAL IPAddress realtimeIP;
WLED_GLOBAL uint16_t realtimeTimeoutMs _INIT(2500);
WLED_GLOBAL int arlsOffset _INIT(0);
WLED_GLOBAL bool arlsForceMaxBri _INIT(false), useMainSegmentOnly _INIT(false);
WLED_GLOBAL bool receiveDirect _INIT(true), nodeListEnabled _INIT(false);
WLED_GLOBAL byte receiveGroups _INIT(1);
WLED_GLOBAL uint8_t tpmPacketCount _INIT(0);
WLED_GLOBAL uint16_t tpmPayloadFrameSize _INIT(0);
WLED_GLOBAL byte notificationCount _INIT(0), udpNumRetries _INIT(0);
WLED_GLOBAL byte notificationSentCallMode _INIT(0);
WLED_GLOBAL unsigned long notificationSentTime _INIT(0);
WLED_GLOBAL NodesMap Nodes;

WLED_GLOBAL bool e131NewData _INIT(false), e131NewDataPushed _INIT(false);
WLED_GLOBAL uint16_t e131Universe _INIT(1), DMXAddress _INIT(1), DMXSegmentSpacing _INIT(0);
WLED_GLOBAL byte e131Priority _INIT(0), DMXMode _INIT(DMX_MODE_MULTIPLE_RGB);
WLED_GLOBAL E131Priority highPriority;
WLED_GLOBAL byte e131LastSequenceNumber[E131_MAX_UNIVERSE_COUNT];
WLED_GLOBAL bool e131SkipOutOfSequence _INIT(false);
WLED_GLOBAL uint16_t pollReplyCount _INIT(0);
WLED_GLOBAL byte currentPreset _INIT(0), presetCycCurr _INIT(0);
WLED_GLOBAL int8_t currentPlaylist _INIT(-1);
WLED_GLOBAL WiFiConfig multiWiFi[1];
WLED_GLOBAL bool serialCanRX _INIT(true), serialCanTX _INIT(true);

static const char versionString[] = "16.1.0";
static const char serverDescription[] = "WLED";

void realtimeLock(uint32_t timeoutMs, byte md = REALTIME_MODE_GENERIC);
void exitRealtime();
void handleNotifications();
void setRealtimePixel(uint16_t i, byte r, byte g, byte b, byte w);
void handleE131Packet(e131_packet_t* p, IPAddress clientIP, byte protocol, size_t packetLen);
void handleDMXData(uint16_t uni, uint16_t dmxChannels, uint8_t* e131_data, uint8_t mde,
                   uint8_t previousUniverses);
void handleSerial();

inline void applyPreset(byte index, byte) { currentPreset = index; }
inline void stateUpdated(byte) {}
inline void updateInterfaces(byte) {}
inline void notify(byte, bool) {}
inline bool parseNotifyPacket(const uint8_t*, size_t) { return true; }
inline void handleImprovPacket() { Serial.read(); }

// The text API. It never gets its buffer, so the rest is only there to compile.
struct JsonObject {
  bool isNull() const { return true; }
  JsonObject createNestedObject(const char*) { return {}; }
};
struct JsonDocument {
  template <typename T> T as() { return T(); }
  void clear() {}
  JsonObject createNestedObject(const char*) { return {}; }
};
struct DeserializationError { explicit operator bool() const { return true; } };
template <typename T>
DeserializationError deserializeJson(JsonDocument&, T&) { return {}; }
template <typename T> void serializeJson(JsonDocument&, T&) {}
inline bool deserializeState(JsonObject) { return false; }
inline void serializeState(JsonObject) {}
inline void serializeInfo(JsonObject) {}
inline bool requestJSONBufferLock(uint8_t) { return false; }
inline void releaseJSONBufferLock() {}
inline void handleSet(void*, const String&) {}
WLED_GLOBAL JsonDocument* pDoc;
struct UsermodManager { static void onUdpPacket(uint8_t*, size_t) {} };
