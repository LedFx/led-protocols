// The firmware of a board on a normal computer. FIRMWARE names its main.cpp, which is
// compiled as it is; the other files here are in place of the hardware.
//
// Each line of the input is the next piece of the serial stream, in hexadecimal. After
// each, a line tells how many frames were shown by then, how often the board said
// hello, and the bytes that the last shown frame sent to the LEDs.
#ifdef PICO
#define main firmware_main
#endif
#include FIRMWARE
#undef main

#include <iostream>

#ifndef PICO
static std::string& said = Serial.said;
#endif

static void receive(const std::string& piece)
{
#ifdef PICO
	// Both cores: core0() reads from USB, core1() waits for it and processes.
	for (size_t done = 0; done < piece.size();)
	{
		size_t room = std::min(MAX_BUFFER - base.queueEnd, MAX_BUFFER - 1);
		size_t part = std::min(room, piece.size() - done);
		memcpy(const_cast<uint8_t*>(&base.buffer[base.queueEnd]), piece.data() + done, part);
		base.queueEnd = (base.queueEnd + part) % MAX_BUFFER;
		done += part;
		processData();
	}
	if (statistics.printLogs.exchange(false))
		statistics.printToSerial(nullptr);
#else
	Serial.incoming += piece;
	while (Serial.available() > 0)
		loop();
#endif
}

static int hellos()
{
	int count = 0;
	for (size_t at = said.find("Awa driver"); at != std::string::npos; at = said.find("Awa driver", at + 1))
		count++;
	return count;
}

int main()
{
#ifndef PICO
	setup();
#endif
	said.clear();
	for (std::string line; std::getline(std::cin, line);)
	{
		std::string piece;
		for (size_t i = 0; i + 1 < line.size(); i += 2)
			piece += char(std::stoi(line.substr(i, 2), nullptr, 16));
		receive(piece);
		std::cout << shownFrames << ' ' << hellos() << ' ';
		for (unsigned char level : shownBytes)
			std::cout << "0123456789abcdef"[level >> 4] << "0123456789abcdef"[level & 15];
		std::cout << '\n';
	}
}
