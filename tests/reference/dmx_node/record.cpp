// Feeds packets to the original node of rpidmx512 and writes down what each port shows.
// record.py builds it, with the node's own files and headers, for Art-Net or for E1.31.
//
// Arguments: the file with the commands and the one for the answers. Commands:
// 'P' source(1) length(2) data, a datagram; 'W' milliseconds(4), time that passes.
// Each command answers with the CRC-32 of the slots that all ports show.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#ifdef NODE_ARTNET
#include "artnetnode.h"
using Node = ArtNetNode;
#else
#include "e131bridge.h"
using Node = E131Bridge;
#endif
#include "board_statusled.h"
#include "network_iface.h"
#include "network_igmp.h"
#include "network_udp.h"
#include "timing.h"

extern "C" void __assert_func(const char* file, int line, const char*, const char* what) {
    fprintf(stderr, "%s:%d: %s\n", file, line, what);
    abort();
}

static uint32_t now = 10000;
static uint8_t held[DMXNODE_PORTS][512], shown[DMXNODE_PORTS][512];

uint32_t timing::Millis() { return now; }

// The output of the node, as its pixel and DMX drivers work: levels are held until an
// update or a sync.
DmxMonitor::DmxMonitor() {}
void DmxMonitor::Start(uint32_t) {}
void DmxMonitor::Stop(uint32_t) {}
template <bool kDoUpdate>
void DmxMonitor::SetData(uint32_t port, const uint8_t* data, uint32_t length) {
    memcpy(held[port], data, length);
    if (kDoUpdate) memcpy(shown[port], held[port], 512);
}
template void DmxMonitor::SetData<true>(uint32_t, const uint8_t*, uint32_t);
template void DmxMonitor::SetData<false>(uint32_t, const uint8_t*, uint32_t);
void DmxMonitor::Update(uint32_t port, const uint8_t*, uint32_t) { memcpy(shown[port], held[port], 512); }

// What the node calls and the picture doesn't need.
namespace board {
const char* BoardName(uint8_t& length) { length = 0; return ""; }
const char* Website() { return ""; }
namespace statusled {
void SetMode(Mode) {}
namespace global { Mode g_status_led_mode; }
} // namespace statusled
} // namespace board
namespace network::igmp {
void JoinGroup(int32_t, uint32_t) {}
void LeaveGroup(int32_t, uint32_t) {}
} // namespace network::igmp
namespace network::udp {
int32_t Begin(uint16_t, UdpCallbackFunctionPtr) { return 0; }
int32_t End(uint16_t) { return 0; }
void Send(int32_t, const uint8_t*, uint32_t, uint32_t, uint16_t) {}
} // namespace network::udp
#ifdef NODE_ARTNET
void ArtNetNode::HandleAddress() {}
void ArtNetNode::HandleIpProg() {}
void ArtNetNode::HandlePoll() {}
void ArtNetNode::SendPollReply(uint32_t, uint32_t, artnet::ArtPollQueue*) {}
void artnet::display::Longname(const char*) {}
netif::Netif netif::global::netif_default;
void network::iface::CopyMacAddressTo(uint8_t* mac) { memset(mac, 0, 6); }
TimerHandle_t SoftwareTimerAdd(uint32_t, TimerCallbackFunction_t) { return 0; }
bool SoftwareTimerDelete(TimerHandle_t&) { return true; }
bool SoftwareTimerChange(TimerHandle_t, uint32_t) { return true; }
bool StoreDevice::Erase(uint32_t, uint32_t, storedevice::Result&) { return true; }
bool StoreDevice::Write(uint32_t, std::span<const uint8_t>, storedevice::Result&) { return true; }
#endif

static uint32_t Crc32() {
    uint32_t crc = ~0U;
    for (auto& port : shown)
        for (uint8_t level : port) {
            crc ^= level;
            for (int bit = 0; bit < 8; bit++) crc = (crc >> 1) ^ (0xEDB88320U & -(crc & 1U));
        }
    return ~crc;
}

static uint32_t Number(FILE* from, int bytes) {
    uint32_t value = 0;
    for (int i = 0; i < bytes; i++) value |= static_cast<uint32_t>(fgetc(from)) << (8 * i);
    return value;
}

int main(int, char** arguments) {
    FILE* commands = fopen(arguments[1], "rb");
    FILE* answers = fopen(arguments[2], "w");
    static DmxMonitor output;
    static Node node;
    node.SetOutput(&output);
    for (uint32_t port = 0; port < DMXNODE_PORTS; port++) {
        node.SetUniverse(port, static_cast<uint16_t>(port + 1));
        node.SetDirection(port, dmxnode::Direction::kOutput);
    }
    for (int command; (command = fgetc(commands)) != EOF;) {
        if (command == 'P') {
            uint32_t source = Number(commands, 1);
            static uint8_t packet[65536 + 1472];
            memset(packet, 0, sizeof packet);
            uint32_t size = Number(commands, 2);
            fread(packet, 1, size, commands);
#ifdef NODE_ARTNET
            Node::StaticCallbackFunction(packet, size, source, 6454);
#else
            Node::StaticCallbackFunctionUdp(packet, size, source, 5568);
#endif
        } else {
            now += Number(commands, 4);
        }
        node.Run();
        fprintf(answers, "%08x\n", static_cast<unsigned>(Crc32()));
    }
    return fclose(answers);
}
