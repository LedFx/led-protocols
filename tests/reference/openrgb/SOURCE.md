# OpenRGB's server

- Source: https://gitlab.com/CalcProgrammer1/OpenRGB/-/tree/a162efbd79b7cf56871ff06a8508844921ed0bf5 (`NetworkServer.cpp`, `RGBController/RGBController.cpp`), and `Documentation/OpenRGBSDK.md` there
- License: GPL-2.0 or later (`LICENSE`), also for the simulator, which is a port
- Covers: the header, the number of the device, the request that updates all LEDs, its sizes, and the order of the colors
- Checked by: reading it side by side with the source, and `test_the_simulator_refuses_what_the_server_refuses`. The server needs Qt and the devices of a PC, so the test doesn't build it.
- Leaves out: the other requests, among them the first ones of a connection, which its client makes

A device that gets more colors than it has LEDs takes none of them. A device that gets fewer keeps the rest as they were.
