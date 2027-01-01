/* Gives the original opc_server.c the bytes of standard input over a local socket, in
   pieces. Each piece has its length before it, two bytes, low byte first. For each
   message that sets pixels one line comes out: the channel and the pixels. */
#include <stdio.h>
#include <sys/socket.h>
#include <unistd.h>

/* The server must not wait for the next client when this one is done. */
#define bind(socket, address, size) (-1)
#include "../original/opc_server.c"

static void show(u8 channel, u16 count, pixel* pixels) {
  printf("%d ", channel);
  for (int i = 0; i < count; i++)
    printf("%02x%02x%02x", pixels[i].r, pixels[i].g, pixels[i].b);
  printf("\n");
}

static int client(int server) {
  static u8 piece[65536];
  for (int low; (low = getchar()) != EOF;) {
    size_t size = low | getchar() << 8;
    if (fread(piece, 1, size, stdin) != size) return 1;
    for (size_t at = 0; at < size;) {
      ssize_t sent = send(server, piece + at, size - at, 0);
      if (sent <= 0) return 1;
      at += sent;
    }
  }
  return 0;
}

int main(void) {
  int ends[2];
  if (socketpair(AF_UNIX, SOCK_STREAM, 0, ends)) return 1;
  if (fork() == 0) {
    close(ends[0]);
    _exit(client(ends[1]));
  }
  close(ends[1]);
  /* As if opc_receive() had taken this connection. */
  opc_sources[0].listen_sock = -1;
  opc_sources[0].sock = ends[0];
  opc_next_source = 1;
  while (opc_sources[0].sock >= 0) opc_receive(0, show, 1000);
  return 0;
}
