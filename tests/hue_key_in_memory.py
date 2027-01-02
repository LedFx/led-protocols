"""How often the key is in the memory of a program: before HueSender.close(), and after.

Arguments: the key as hexadecimal digits, and the port of the bridge, or 0 to not connect.
"""

import ctypes
import sys

import numpy as np

from led_protocols import HueSender

MASK = 0x5A


def copies(masked: bytes) -> int:
    """Looks for the key without ever having it in one piece."""
    count = 0
    with open("/proc/self/maps") as maps, open("/proc/self/mem", "rb", 0) as memory:
        areas = [line.split(maxsplit=5) for line in maps]
        buffer = bytearray(1 << 20)
        for addresses, rights, *_ in areas:
            if not rights.startswith("rw"):
                continue
            start, end = (int(address, 16) for address in addresses.split("-"))
            while start < end:
                # Blocks overlap, as the key may lie across the end of one.
                size = min(len(buffer), end - start)
                memory.seek(start)
                try:
                    with memoryview(buffer)[:size] as part:
                        if memory.readinto(part) != size:
                            break
                except OSError:
                    break  # Some areas can't be read, such as the clock's.
                block = np.frombuffer(buffer, np.uint8, size)
                block ^= MASK
                count += block.tobytes().count(masked)
                block[:] = 0
                start += size if size < len(buffer) else size - len(masked) + 1
    return count


def main() -> None:
    masked = bytes(byte ^ MASK for byte in bytes.fromhex(sys.argv[1]))
    key = bytes(byte ^ MASK for byte in masked)
    port = int(sys.argv[2])
    sender = HueSender(
        "127.0.0.1",
        (7,),
        psk_identity=b"hue-fixture",
        client_key=key,
        entertainment_id="12345678-1234-1234-1234-123456789abc",
        port=port or 2100,
    )
    # The program's own copy is no business of the sender.
    ctypes.memset(id(key) + bytes.__basicsize__ - 1, 0, len(key))
    if port:
        sender.connect()
        sender.send(bytes([1, 2, 3]))
    before = copies(masked)
    sender.close(blackout=True)
    print(before, copies(masked))


if __name__ == "__main__":
    main()
