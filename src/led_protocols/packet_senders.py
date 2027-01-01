"""Compatibility exports for sender imports predating protocol modules."""

from led_protocols.artnet import ArtNetSender
from led_protocols.ddp import DDPSender
from led_protocols.opc import OPCSender
from led_protocols.osc import OSCSender
from led_protocols.udp_realtime import UDPRealtimeSender

__all__ = ["ArtNetSender", "DDPSender", "OPCSender", "OSCSender", "UDPRealtimeSender"]
