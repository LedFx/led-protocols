// OLA's E1.31 sender, called as its E131Node::SendDMX() does. OLA sends sACN to the
// multicast group of each universe only. Here the socket sends to one receiver instead, as
// the other senders do; everything before the system call is OLA's own.
#include <map>
#include <string>
#include <vector>

#include "harness.h"
#include "libs/acn/DMPPDU.h"
#include "libs/acn/E131Header.h"
#include "libs/acn/E131Sender.h"
#include "libs/acn/RootSender.h"
#include "ola/Constants.h"
#include "ola/DmxBuffer.h"
#include "ola/acn/CID.h"
#include "ola/network/Socket.h"

namespace {

using ola::acn::DMPAddressData;
using ola::acn::TwoByteRangeDMPAddress;
using ola::network::IPV4Address;
using ola::network::IPV4SocketAddress;

class Unicast : public ola::network::UDPSocket {
 public:
  Unicast(const char* host, int port)
      : receiver_(IPV4Address::FromStringOrDie(host), static_cast<uint16_t>(port)) {}

  using UDPSocket::SendTo;

  ssize_t SendTo(const uint8_t* data, unsigned int size,
                 const IPV4SocketAddress&) const override {
    return discard ? static_cast<ssize_t>(size)
                   : UDPSocket::SendTo(data, size, receiver_);
  }

  bool discard = true;

 private:
  IPV4SocketAddress receiver_;
};

class Sacn {
 public:
  Sacn(const char* host, int port)
      : socket_(host, port), root_(ola::acn::CID::Generate()), sender_(&socket_, &root_) {
    socket_.Init();
  }

  bool discard = true;
  long failed = 0;

  void frame(const uint8_t* levels, size_t channels) {
    socket_.discard = discard;
    for (size_t first = 0; first < channels; first += kChannels) {
      ola::DmxBuffer buffer(
          levels + first,
          static_cast<unsigned int>(std::min(kChannels, channels - first)));
      send(static_cast<uint16_t>(first / kChannels + 1), buffer);
    }
  }

 private:
  // The body of E131Node::SendDMXWithSequenceOffset().
  void send(uint16_t universe, const ola::DmxBuffer& buffer) {
    unsigned int size = ola::DMX_UNIVERSE_SIZE;
    buffer.Get(slots_ + 1, &size);
    ++size;
    TwoByteRangeDMPAddress address(0, 1, static_cast<uint16_t>(size));
    DMPAddressData<TwoByteRangeDMPAddress> chunk(&address, slots_, size);
    std::vector<DMPAddressData<TwoByteRangeDMPAddress>> chunks;
    chunks.push_back(chunk);
    const ola::acn::DMPPDU* pdu =
        ola::acn::NewRangeDMPSetProperty<uint16_t>(true, false, chunks);
    ola::acn::E131Header header("benchmark", 100, sequences_[universe]++, universe);
    failed += !sender_.SendDMP(header, pdu);
    delete pdu;
  }

  Unicast socket_;
  ola::acn::RootSender root_;
  ola::acn::E131Sender sender_;
  std::map<uint16_t, uint8_t> sequences_;
  uint8_t slots_[ola::DMX_UNIVERSE_SIZE + 1] = {0};
};

}  // namespace

BENCHMARK_SENDER(sacn, Sacn)
