"""A WiZ lamp, as people who own one have found it to behave. SOURCE.md says who found
what, and which limits nobody has seen on a real lamp.
"""

import base64
import hashlib
import hmac
import json
import time
from collections import deque
from collections.abc import Callable, Mapping

Color = tuple[int, int, int]

DARK: Color = (0, 0, 0)
COLOR_KEYS = ("r", "g", "b")
WHITE_KEYS = ("c", "w")
MAX_STEPS = 12
STEP_LENGTH = 13
#: The custom modes that the WiZ app saves start here.
FIRST_CUSTOM_SCENE = 256
#: A signature this many seconds old was taken, and one of 60 seconds refused.
SIGNATURE_SECONDS = 30
#: The fastest stream that somebody has seen a lamp follow.
FRAMES_PER_SECOND = 30

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
SECURITY_ERROR = -32605
MESSAGES = {
    PARSE_ERROR: "Parse error",
    INVALID_REQUEST: "Invalid Request",
    METHOD_NOT_FOUND: "Method not found",
    INVALID_PARAMS: "Invalid params",
    SECURITY_ERROR: "Security error",
}


class Refused(Exception):
    """What the lamp answers, and why."""

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def compact(value: object) -> str:
    return json.dumps(value, separators=(",", ":"))


def number(value: object, name: str, least: int, most: int) -> int:
    if type(value) is not int or not least <= value <= most:
        raise Refused(INVALID_PARAMS, f"{name} is not {least} to {most}")
    return value


class WizLamp:
    """One lamp. ``segments`` is None for a lamp with a single color.

    With a ``key`` it is a lamp that takes signed requests only. ``saved_modes`` has the
    color that each custom mode of the WiZ app shows, by its scene number.
    """

    def __init__(
        self,
        *,
        segments: int | None = None,
        min_dimming: int = 10,
        key: bytes | None = None,
        saved_modes: Mapping[int, Color] | None = None,
        hangs_after_off: bool = False,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.segments = segments
        self.min_dimming = min_dimming
        self.saved_modes = saved_modes or {}
        self.hangs_after_off = hangs_after_off
        self.answers: list[bytes] = []
        self._key = key
        self._now = now
        self._refused: list[str] = []
        self._taken: deque[float] = deque()
        self._hangs = False
        self._is_on = False
        self._dimming = 100
        #: The cold and the warm white LEDs, which `leds` leaves out.
        self.whites = (0, 0)
        #: Each segment's color, and its own brightness in percent.
        self._picture: list[tuple[Color, int]] = [(DARK, 100)] * (segments or 1)

    @property
    def leds(self) -> list[tuple[int, ...]]:
        if not self._is_on:
            return [DARK] * len(self._picture)
        return [
            tuple(round(level * own * self._dimming / 10_000) for level in color)
            for color, own in self._picture
        ]

    @property
    def refused(self) -> list[str]:
        return list(self._refused)

    def receive(self, data: bytes) -> None:
        if self._hangs:
            # It doesn't answer either, until somebody cuts its power.
            self._refused.append("hangs since it was switched off")
            return
        method = ""
        try:
            text, request = self._parse(data)
            name = request.get("method")
            method = name if isinstance(name, str) else ""
            if method != "setPilot":
                raise Refused(METHOD_NOT_FOUND, f"no method {method!r}")
            params = request.get("params")
            if not isinstance(params, dict):
                raise Refused(INVALID_PARAMS, "no params")
            if self._key is not None:
                self._check_signature(self._key, text, params, request.get("hmac"))
            self._check_pace()
            self._set_pilot({k: v for k, v in params.items() if k != "sigTs"})
        except Refused as refusal:
            self._refused.append(str(refusal))
            error: dict[str, object] = {
                "code": refusal.code,
                "message": MESSAGES[refusal.code],
            }
            self._answer(method, "error", error)
        else:
            self._answer(method, "result", {"success": True})

    def _parse(self, data: bytes) -> tuple[str, dict[str, object]]:
        try:
            text = data.decode()
            request: object = json.loads(text)
        except ValueError:
            raise Refused(PARSE_ERROR, "not JSON") from None
        if not isinstance(request, dict):
            raise Refused(INVALID_REQUEST, "not an object")
        return text, request

    def _answer(self, method: str, kind: str, body: dict[str, object]) -> None:
        answer: dict[str, object] = {"method": method, "env": "pro", kind: body}
        if self._key is not None:
            body["sigTs"] = int(self._now())
            answer["hmac"] = self._signature(self._key, compact(body))
        self.answers.append(compact(answer).encode())

    @staticmethod
    def _signature(key: bytes, text: str) -> str:
        digest = hmac.new(key, text.encode(), hashlib.sha256).digest()
        return base64.b64encode(digest).decode()

    def _check_signature(
        self, key: bytes, text: str, params: dict[str, object], signature: object
    ) -> None:
        if "sigTs" not in params:
            raise Refused(INVALID_PARAMS, "not signed")
        signed_at = params["sigTs"]
        if type(signed_at) is not int:
            raise Refused(SECURITY_ERROR, "sigTs is not a whole number of seconds")
        # Nobody knows whether a lamp checks the text it got or writes the values out
        # again. So both have to be the same here.
        if f'"params":{compact(params)}' not in text:
            raise Refused(SECURITY_ERROR, "params are not written compactly")
        if signature != self._signature(key, compact(params)):
            raise Refused(SECURITY_ERROR, "wrong signature")
        if self._now() - signed_at > SIGNATURE_SECONDS:
            raise Refused(SECURITY_ERROR, "the signature is too old")

    def _check_pace(self) -> None:
        now = self._now()
        while self._taken and now - self._taken[0] > 0.999:
            self._taken.popleft()
        if len(self._taken) >= FRAMES_PER_SECOND:
            raise Refused(INVALID_REQUEST, "more frames than any lamp was seen to take")
        self._taken.append(now)

    def _set_pilot(self, params: dict[str, object]) -> None:
        colors = {*COLOR_KEYS, *WHITE_KEYS}
        unknown = params.keys() - {"state", "dimming", "sceneId", "elm"} - colors
        if unknown or not params:
            raise Refused(INVALID_PARAMS, f"params not covered: {sorted(unknown)}")
        is_on = params.get("state", True)
        if not isinstance(is_on, bool):
            raise Refused(INVALID_PARAMS, "state is not true or false")
        dimming = self._dimming
        if "dimming" in params:
            dimming = number(params["dimming"], "dimming", self.min_dimming, 100)

        picture, whites = self._picture, self.whites
        has_color = bool(params.keys() & colors)
        has_scene = "sceneId" in params or "elm" in params
        if has_color and has_scene:
            raise Refused(INVALID_PARAMS, "a color and a scene")
        if has_color:
            r, g, b = (number(params.get(key), key, 0, 255) for key in COLOR_KEYS)
            c, w = (number(params.get(key, 0), key, 0, 255) for key in WHITE_KEYS)
            if not any((r, g, b, c, w)):
                raise Refused(INVALID_PARAMS, "every channel is 0")
            whites = (c, w)
            picture = [((r, g, b), 100)] * len(picture)
        if has_scene:
            picture = self._scene(params.get("sceneId"), params.get("elm"))
            whites = (0, 0)
        self._is_on, self._dimming = is_on, dimming
        self._picture, self.whites = picture, whites
        # A real one takes some minutes to get there.
        self._hangs = self.hangs_after_off and not is_on

    def _scene(self, scene: object, elm: object) -> list[tuple[Color, int]]:
        slot = number(scene, "sceneId", FIRST_CUSTOM_SCENE, 65535)
        if not isinstance(elm, dict) or elm.keys() != {"modifier", "support", "steps"}:
            raise Refused(INVALID_PARAMS, "elm is not a modifier, a support and steps")
        if elm["modifier"] != 100 or elm["support"] != 17:
            raise Refused(INVALID_PARAMS, "not known to be a still picture")
        steps = elm["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise Refused(INVALID_PARAMS, f"not 1 to {MAX_STEPS} steps")
        runs = [self._step(step) for step in steps]
        if self.segments is None:
            # It says yes, and goes dark.
            return [(DARK, 100)]
        if slot in self.saved_modes:
            # It says yes, and shows the saved mode.
            return [(self.saved_modes[slot], 100)] * self.segments
        shown = [(color, own) for color, own, width in runs for _ in range(width)]
        dark = [(DARK, 100)] * self.segments
        return (shown + dark)[: self.segments]

    @staticmethod
    def _step(step: object) -> tuple[Color, int, int]:
        if not isinstance(step, list) or len(step) != STEP_LENGTH:
            raise Refused(INVALID_PARAMS, f"a step is not {STEP_LENGTH} numbers")
        if any(step[i] != 0 for i in (0, 4, 5, 6, 8, 9, 10, 11)):
            raise Refused(INVALID_PARAMS, "a number of a step that is not covered")
        r, g, b = (number(level, "a step's level", 0, 255) for level in step[1:4])
        own = number(step[7], "a step's brightness", 0, 100)
        return (r, g, b), own, number(step[12], "a step's width", 1, 65535)
