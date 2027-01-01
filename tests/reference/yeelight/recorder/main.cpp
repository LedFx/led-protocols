// Runs the maker's client by the commands on stdin. What it sends, and its state after
// each command, go to stderr: its own code prints on stdout.
#include "CUdpLight.h"
#include <iostream>
#include <sstream>

class CChromaBroadcastSampleApplicationDlg {
public:
    bool IsSupportUDP(CUdpLight& UdpLight);
    void SendBrightneesToLight(CUdpLight& UdpLight);
};
// The functions of the maker's dialog that need no window.
#include "dialog_functions.inc"

int main() {
    CUdpLight light;
    CChromaBroadcastSampleApplicationDlg dialog;
    strcpy_s(light.cIP, "192.0.2.1");
    light.bConnectStat = true;
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream words(line);
        std::string command, effect;
        int value = 0, brightness = 0, duration = 0;
        words >> command;
        if (command == "support") {
            strcpy_s(light.cSupport, line.c_str() + 8);
            value = dialog.IsSupportUDP(light);
        } else if (command == "open") {
            light.AcquireToken();
        } else if (command == "alive") {
            light.SendKplMsg();
        } else if (command == "scene") {
            words >> value >> brightness >> effect >> duration;
            light.SendCtrlMsgSetScene(value, brightness, effect.data(), duration);
        } else if (command == "off") {
            words >> effect >> duration;
            light.SendCtrlMsgSwitchPower(false, effect.data(), duration);
        } else if (command == "bright") {
            words >> value;
            light.ucBright = value;
            dialog.SendBrightneesToLight(light);
        } else if (command == "level") {
            words >> value;
            value = CalculateBrightByRGB(value);
        } else if (command == "answer") {
            light.iSendKplCount = 3;
            light.waiting.push_back(line.substr(7));
            light.OnReceive(0);
            value = light.iSendKplCount;
        }
        fprintf(stderr, "done %d %d %d %s\n", value, light.cDeviceType,
                light.udp_light_state == UDP_STATE_CONNECTED, light.cToken);
    }
}
