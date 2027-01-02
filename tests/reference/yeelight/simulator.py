"""A Yeelight lamp as the maker's two specifications describe it. No firmware is public.

Section and table numbers are those of the Inter-Operation Specification; "UDP" is its
extension. SOURCE.md has both, and says what was measured by others instead.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass

MOST_SESSIONS = 4  # UDP, 2: "when four are exceeded, the oldest ones are replaced"
# Measured by others on Cube Lites: 30 messages a second are answered, and of 40 half
# are lost. A session ends after about four keep-alives are missing.
MESSAGES_PER_SECOND = 30
SESSION_SECONDS = 40


class Refused(Exception):
    """Why the lamp does not do what a message asks."""


@dataclass
class Channel:
    """The light at the front, or the one at the back."""

    is_on: bool = True
    brightness: int = 100
    rgb: int = 0xFFFFFF
    colored_at: float = float("-inf")


@dataclass
class Session:
    token: str
    address: object
    alive_at: float


class YeelightLamp:
    """A lamp that lists the methods ``support``, reached over its UDP session.

    Whether a dark color dims the lamp besides its brightness is not specified. By
    measurement it doesn't; ``dims_by_color`` is the other reading of the text.
    ``deaf_for`` is for how many seconds after a color the lamp ignores power and
    brightness, as measured on one model.
    """

    def __init__(
        self,
        support: str,
        *,
        is_on: bool = True,
        now: Callable[[], float] = lambda: 0.0,
        dims_by_color: bool = False,
        deaf_for: float = 0.0,
    ) -> None:
        self.support = support.split()
        self.answers: list[bytes] = []
        self._refused: list[str] = []
        self._now = now
        self._dims_by_color = dims_by_color
        self._deaf_for = deaf_for
        self._front = Channel(is_on)
        self._back = Channel(is_on)
        self._sessions: list[Session] = []
        self._opened = 0
        self._received: list[float] = []

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """The front, and the back of a lamp that has a light there."""
        has_back = any(method.startswith("bg_") for method in self.support)
        channels = [self._front, self._back] if has_back else [self._front]
        return [self._levels(channel) for channel in channels]

    @property
    def refused(self) -> list[str]:
        return self._refused

    @property
    def is_on(self) -> list[bool]:
        """Whether the front and the back are switched on."""
        return [self._front.is_on, self._back.is_on]

    def _levels(self, channel: Channel) -> tuple[int, ...]:
        levels = channel.rgb.to_bytes(3, "big")
        if not channel.is_on or not any(levels):
            return (0, 0, 0)
        full = 255 if self._dims_by_color else max(levels)
        return tuple(
            round(level / full * 255 * channel.brightness / 100) for level in levels
        )

    def receive(self, data: bytes) -> None:
        """Take one datagram to UDP port 55444, always from the same socket."""
        self.receive_from(data, None)

    def receive_from(self, data: bytes, address: object) -> None:
        """Take one datagram from this address."""
        try:
            self._limit_rate()
            method, number, params, token = self.parse(data)
            if method == "udp_sess_new":
                self._open_session(number, params, address)
                return
            session = self._session(token, address)
            if method == "udp_sess_keep_alive":
                # UDP, 3c. The maker spells the name so.
                if params != ["keeplive_interval", "10"]:
                    raise Refused("keep-alive without its interval")
                session.alive_at = self._now()
                self._answer({"id": number, "result": ["ok"], "token": token})
                return
            # UDP, 2: nothing but these two is answered.
            self.command(method, params, scene_lengths=(3, 5))
        except Refused as reason:
            self._refused.append(str(reason))

    def _limit_rate(self) -> None:
        now = self._now()
        self._received = [at for at in self._received if now - at < 1]
        if len(self._received) >= MESSAGES_PER_SECOND:
            raise Refused("too many messages")
        self._received.append(now)

    def parse(self, line: bytes) -> tuple[str, int, list[object], object]:
        """Section 4.1: { id_pair, method_pair, params_pair}\\r\\n"""
        if not line.endswith(b"\r\n"):
            raise Refused("message without its end")
        try:
            message: object = json.loads(line)
        except ValueError:
            raise Refused("not JSON") from None
        if not isinstance(message, dict):
            raise Refused("not an object")
        number, method = message.get("id"), message.get("method")
        params = message.get("params")
        if type(number) is not int:
            raise Refused("id is not an integer")
        if not isinstance(method, str) or method not in self.support:
            raise Refused("unsupported method")
        if not isinstance(params, list):
            raise Refused("params is not an array")
        return method, number, params, message.get("token")

    def _session(self, token: object, address: object) -> Session:
        for session in self._sessions:
            if session.token == token:
                # Measured by others: a token works only for the socket that asked.
                if session.address != address:
                    raise Refused("the token is of another socket")
                if self._now() - session.alive_at > SESSION_SECONDS:
                    raise Refused("the session has ended")
                return session
        raise Refused("no session has this token")

    def _open_session(self, number: int, params: list[object], address: object) -> None:
        """UDP, 3a."""
        if params:
            raise Refused("a new session has no params")
        self._opened += 1
        token = hashlib.sha256(bytes([self._opened % 256])).hexdigest()[:32]
        session = Session(token, address, self._now())
        self._sessions = [*self._sessions, session][-MOST_SESSIONS:]
        self._answer(
            {"id": number, "method": "udp_sess_token", "params": {"token": token}}
        )

    def _answer(self, answer: dict[str, object]) -> None:
        self.answers.append(json.dumps(answer, separators=(",", ":")).encode())

    def command(
        self, method: str, params: list[object], *, scene_lengths: tuple[int, ...]
    ) -> None:
        """Table 4-1, for the methods that switch a light or color it."""
        channel = self._back if method.startswith("bg_") else self._front
        match method.removeprefix("bg_"):
            case "set_scene":
                self._set_scene(channel, params, scene_lengths)
            case "set_power":
                # The maker's client sends "on" alone.
                if len(params) not in (1, 3, 4) or params[0] not in ("on", "off"):
                    raise Refused("set_power with wrong params")
                if len(params) > 1:
                    check_effect(params[1], params[2])
                if not self._is_deaf(channel):
                    channel.is_on = params[0] == "on"
            case "set_bright":
                value = self._single_value(channel, params, 1, 100)
                if not self._is_deaf(channel):
                    channel.brightness = value
            case "set_rgb":
                channel.rgb = self._single_value(channel, params, 0, 0xFFFFFF)
                channel.colored_at = self._now()
            case _:
                raise Refused("method is not simulated")

    def _is_deaf(self, channel: Channel) -> bool:
        return self._now() - channel.colored_at < self._deaf_for

    def _single_value(
        self, channel: Channel, params: list[object], low: int, high: int
    ) -> int:
        if len(params) != 3:
            raise Refused("wrong number of params")
        value = integer(params[0], low, high)
        check_effect(params[1], params[2])
        if not channel.is_on:
            raise Refused("only accepted while the light is on")
        return value

    def _set_scene(
        self, channel: Channel, params: list[object], lengths: tuple[int, ...]
    ) -> None:
        if len(params) not in lengths:
            raise Refused("wrong number of params")
        if params[0] != "color":
            raise Refused("only the scene of a color is simulated")
        rgb = integer(params[1], 0, 0xFFFFFF)
        brightness = integer(params[2], 1, 100)
        if len(params) == 5:
            # The maker's UDP client has the duration before the effect here.
            check_effect(params[4], params[3])
        # "Accepted on both on and off state", which it switches on.
        channel.is_on, channel.rgb, channel.brightness = True, rgb, brightness
        channel.colored_at = self._now()


class YeelightMusic:
    """The TCP connection that a lamp opens for its music mode, in any pieces.

    It has no limit and gets no answers. It ends when the lamp is switched off.
    """

    def __init__(self, lamp: YeelightLamp) -> None:
        self._lamp = lamp
        self._waiting = b""
        self.is_open = True

    @property
    def leds(self) -> list[tuple[int, ...]]:
        return self._lamp.leds

    @property
    def refused(self) -> list[str]:
        return self._lamp.refused

    def receive(self, data: bytes) -> None:
        *lines, self._waiting = (self._waiting + data).split(b"\r\n")
        for line in lines:
            try:
                if not self.is_open:
                    raise Refused("the connection is closed")
                method, _, params, _ = self._lamp.parse(line + b"\r\n")
                self._lamp.command(method, params, scene_lengths=(3,))
            except Refused as reason:
                self._lamp.refused.append(str(reason))
            else:
                switched_off = method.endswith("set_power") and params[0] == "off"
                self.is_open = not switched_off


def integer(value: object, low: int, high: int) -> int:
    if type(value) is not int:
        raise Refused("value is not an integer")
    if not low <= value <= high:
        raise Refused("value out of range")
    return value


def check_effect(effect: object, duration: object) -> None:
    """Section 4.1, set_ct_abx."""
    if effect not in ("sudden", "smooth"):
        raise Refused("unknown effect")
    if type(duration) is not int or duration < 0:
        raise Refused("duration is not a number of milliseconds")
    if effect == "smooth" and duration < 30:
        raise Refused("a smooth change takes 30 ms or more")
