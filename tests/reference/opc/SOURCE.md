# Open Pixel Control's server

- Source: https://github.com/zestyping/openpixelcontrol/blob/f97b10278a13efe835030e12c2392fe2eccbe09f/src/opc_server.c, and the specification at https://openpixelcontrol.org
- License: Apache-2.0, Copyright 2013 Ka-Ping Yee, which goes into a GPL-3.0 project
- Covers: the channel, the command, the length, messages in pieces, and which pixels a message sets
- Checked by: `test_the_simulator_does_what_the_server_does`, which builds `original/opc_server.c` and gives both the same stream
- Leaves out: 16-bit colors and system messages, which the server doesn't know either

The server takes a TCP connection, and the specification says that OPC typically goes over TCP. This library sends each message as one UDP datagram. The simulator gets them one after the other, which shows that the messages are right. It doesn't show that a server listens to UDP.
