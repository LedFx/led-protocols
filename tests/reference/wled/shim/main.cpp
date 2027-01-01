// Runs WLED's original receivers over packets from standard input, and says after each
// what the light shows.
//
// Arguments: LEDs, DMX mode, DMX address, first universe, skip packets out of sequence
// (0 or 1), least priority. Commands: 'P' port(2) length(2) data, a datagram;
// 'S' length(2) data, bytes on the serial line; 'W' milliseconds(4), time that passes.
// Numbers have the low byte first. Each command answers with one line: the realtime
// mode, the brightness, and eight hexadecimal digits for each LED, white first. With
// mode 0 WLED shows its own effect, and the line has no LEDs.
#define SHIM_MAIN
#include "wled.h"

static unsigned long now = 10000;
unsigned long millis() { return now; }
#undef time
time_t shimTime() { return now / 1000; }

SerialPort Serial;
std::map<uint16_t, PacketHandler> asyncSockets;

// arduino-esp32 2.0.17, libraries/WiFi/src/WiFiUdp.cpp: a datagram is received into
// 1460 bytes, and the rest of it is gone.
size_t WiFiUDP::parsePacket() {
  if (!packet.empty() || waiting.empty()) return 0;
  packet = waiting.front();
  waiting.erase(waiting.begin());
  if (packet.size() > 1460) packet.resize(1460);
  return packet.size();
}

int WiFiUDP::read(uint8_t* buffer, size_t length) {
  size_t size = min(length, packet.size());
  std::copy_n(packet.begin(), size, buffer);
  return size;
}

static unsigned number(int bytes) {
  unsigned value = 0;
  for (int i = 0; i < bytes; i++) value |= unsigned(getchar() & 0xff) << (8 * i);
  return value;
}

static std::vector<uint8_t> data() {
  std::vector<uint8_t> bytes(number(2));
  for (uint8_t& next : bytes) next = getchar();
  return bytes;
}

static void answer() {
  printf("%d %d ", realtimeMode, bri);
  if (realtimeMode)
    for (uint32_t c : strip.shown) printf("%08x", c);
  printf("\n");
}

int main(int, char** arguments) {
  strip.buffer.resize(atoi(arguments[1]));
  strip.shown = strip.buffer;
  DMXMode = atoi(arguments[2]);
  DMXAddress = atoi(arguments[3]);
  e131Universe = atoi(arguments[4]);
  e131SkipOutOfSequence = atoi(arguments[5]);
  e131Priority = atoi(arguments[6]);

  // As WLED::initInterfaces() does, and once more for Art-Net's port.
  static ESPAsyncE131 e131(handleE131Packet), artnet(handleE131Packet), ddp(handleE131Packet);
  e131.begin(false, E131_DEFAULT_PORT, e131Universe, E131_MAX_UNIVERSE_COUNT);
  artnet.begin(false, ARTNET_DEFAULT_PORT, e131Universe, E131_MAX_UNIVERSE_COUNT);
  ddp.begin(false, DDP_DEFAULT_PORT);

  for (int command; (command = getchar()) != EOF; answer()) {
    if (command == 'P') {
      uint16_t port = number(2);
      std::vector<uint8_t> packet = data();
      if (asyncSockets.count(port)) {
        // Zeros follow a packet that is too short. In the light it is what was there.
        static uint8_t memory[65536 + 1472];
        memset(memory, 0, sizeof memory);
        std::copy(packet.begin(), packet.end(), memory);
        AsyncUDPPacket received{memory, packet.size(), port};
        asyncSockets[port](received);
      } else {
        (port == 19446 ? rgbUdp : notifierUdp).waiting.push_back(packet);
      }
      handleNotifications();
    } else if (command == 'S') {
      for (uint8_t next : data()) Serial.in.push_back(next);
      handleSerial();
      handleNotifications();
    } else if (command == 'W') {
      now += number(4);
      handleNotifications();
    }
  }
  return 0;
}
