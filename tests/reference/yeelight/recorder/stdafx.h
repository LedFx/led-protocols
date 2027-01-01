// The few names of Windows and MFC that the maker's client needs to run anywhere.
#pragma once
#include <cstdio>
#include <cstring>
#include <deque>
#include <string>

typedef int BOOL;
typedef unsigned int COLORREF;
struct SOCKADDR {};
#define TRUE 1
#define FALSE 0
#define SOCKET_ERROR (-1)

template <size_t N> void strcpy_s(char (&to)[N], const char* from) {
    snprintf(to, N, "%s", from);
}

class CString {
public:
    CString(const char* text) : text(text) {}
    std::string text;
};

// A socket that prints what is sent, and receives what the recorder puts into it.
class CAsyncSocket {
public:
    virtual ~CAsyncSocket() {}
    virtual void OnClose(int) {}
    virtual void OnOutOfBandData(int) {}
    virtual void OnReceive(int) {}
    virtual void OnSend(int) {}
    int SendTo(const char* data, int size, unsigned port, const CString& address, int) {
        fprintf(stderr, "sent %s %u ", address.text.c_str(), port);
        for (int i = 0; i < size; i++) fprintf(stderr, "%02x", (unsigned char)data[i]);
        fprintf(stderr, "\n");
        return size;
    }
    int ReceiveFrom(char* data, int size, SOCKADDR*, int*, int) {
        int length = snprintf(data, size, "%s", waiting.front().c_str());
        waiting.pop_front();
        return length;
    }
    std::deque<std::string> waiting;
};
