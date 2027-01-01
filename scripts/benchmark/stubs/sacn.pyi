class _UdpSocket:
    _socket: object

class _SenderHandler:
    socket: _UdpSocket

class _Output:
    destination: str
    dmx_data: tuple[int, ...]

class sACNsender:
    manual_flush: bool
    _sender_handler: _SenderHandler
    def __init__(self, bind_address: str = ..., bind_port: int = ...) -> None: ...
    def activate_output(self, universe: int) -> None: ...
    def __getitem__(self, universe: int) -> _Output: ...
    def flush(self) -> None: ...
    def stop(self) -> None: ...
