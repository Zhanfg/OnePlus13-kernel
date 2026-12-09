/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <grp.h>
#include <net/if.h>
#include <netinet/tcp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

static void fail(const char *what)
{
    perror(what);
    exit(EXIT_FAILURE);
}

static void check(int ok, const char *what)
{
    if (!ok) {
        fprintf(stderr, "check failed: %s\n", what);
        exit(EXIT_FAILURE);
    }
}

static void finish(int success)
{
    if (!success)
        fputs("CHARON_TCP_FAIL\n", stderr);
    fflush(NULL);
    reboot(RB_POWER_OFF);
    for (;;)
        pause();
}

static int tcp_socket(void)
{
    int fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, IPPROTO_TCP);
    if (fd < 0)
        fail("create TCP socket");
    return fd;
}

static void loopback_up(void)
{
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd < 0)
        fail("create loopback control socket");
    struct ifreq req = {.ifr_name = "lo"};
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    memcpy(&req.ifr_addr, &addr, sizeof(addr));
    if (ioctl(fd, SIOCSIFADDR, &req) < 0)
        fail("configure guest loopback address");
    addr.sin_addr.s_addr = htonl(0xff000000U);
    memcpy(&req.ifr_netmask, &addr, sizeof(addr));
    if (ioctl(fd, SIOCSIFNETMASK, &req) < 0 || ioctl(fd, SIOCGIFFLAGS, &req) < 0)
        fail("configure guest loopback mask");
    check(req.ifr_flags & IFF_LOOPBACK, "only use loopback");
    req.ifr_flags |= IFF_UP;
    if (ioctl(fd, SIOCSIFFLAGS, &req) < 0)
        fail("bring up guest loopback");
    close(fd);
}

static void expect_algorithm(int fd, const char *name)
{
    char active[32] = {0};
    socklen_t len = sizeof(active) - 1;
    if (getsockopt(fd, IPPROTO_TCP, TCP_CONGESTION, active, &len) < 0)
        fail("read TCP congestion algorithm");
    check(!strcmp(active, name), "socket congestion algorithm matches");
}

static void select_algorithm(int fd, const char *name)
{
    if (setsockopt(fd, IPPROTO_TCP, TCP_CONGESTION, name, strlen(name) + 1) < 0)
        fail("select TCP congestion algorithm on guest socket");
    expect_algorithm(fd, name);
}

static void payload_round_trip(int from, int to, const uint8_t *sent, size_t len)
{
    uint8_t received[4096];
    check(len <= sizeof(received), "bounded fixture payload");
    size_t offset = 0;
    while (offset < len) {
        ssize_t n = send(from, sent + offset, len - offset, MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            fail("send guest TCP data");
        offset += (size_t)n;
    }
    offset = 0;
    while (offset < len) {
        ssize_t n = recv(to, received + offset, len - offset, 0);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            fail("receive guest TCP data");
        offset += (size_t)n;
    }
    check(!memcmp(sent, received, len), "TCP payload round trip is exact");
}

static void check_algorithm(const char *name)
{
    int listener = tcp_socket(), client = tcp_socket();
    expect_algorithm(listener, "cubic");
    expect_algorithm(client, "cubic");
    select_algorithm(listener, name);
    select_algorithm(client, name);
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    if (bind(listener, (struct sockaddr *)&addr, sizeof(addr)) < 0 || listen(listener, 1) < 0)
        fail("listen on guest loopback with ephemeral port");
    socklen_t len = sizeof(addr);
    if (getsockname(listener, (struct sockaddr *)&addr, &len) < 0)
        fail("read guest loopback port");
    if (connect(client, (struct sockaddr *)&addr, sizeof(addr)) < 0)
        fail("connect within guest loopback");
    int server = accept4(listener, NULL, NULL, SOCK_CLOEXEC);
    if (server < 0)
        fail("accept guest loopback connection");
    expect_algorithm(client, name);
    expect_algorithm(server, name);
    uint8_t sent[4096];
    for (unsigned i = 0; i < 8; i++) {
        for (size_t k = 0; k < sizeof(sent); k++)
            sent[k] = (uint8_t)(7U * i + 23U * k + k / 17U);
        payload_round_trip(client, server, sent, sizeof(sent));
        sent[0] ^= 0x5a;
        payload_round_trip(server, client, sent, sizeof(sent));
    }
    close(server);
    close(client);
    close(listener);
    printf("CHARON_TCP_LOOPBACK_PASS %s bytes=65536\n", name);
}

int main(void)
{
    if (getpid() != 1) {
        fputs("This test is restricted to a disposable VM as PID 1.\n", stderr);
        return 2;
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    struct utsname info;
    if (uname(&info) < 0 || strcmp(info.release, "6.6.118-4k") ||
        strcmp(info.machine, "aarch64") || sysconf(_SC_PAGESIZE) != 4096)
        finish(0);
    loopback_up();
    pid_t child = fork();
    if (child < 0)
        finish(0);
    if (!child) {
        if (setgroups(0, NULL) < 0 || setgid(65534) < 0 || setuid(65534) < 0)
            fail("drop guest network test privileges");
        check(geteuid() == 65534 && getegid() == 65534, "socket test is unprivileged");
        check_algorithm("cubic");
        check_algorithm("bbr");
        int new_socket = tcp_socket();
        expect_algorithm(new_socket, "cubic");
        close(new_socket);
        puts("CHARON_TCP_DEFAULT_UNCHANGED cubic");
        _exit(EXIT_SUCCESS);
    }
    int status;
    pid_t waited;
    do {
        waited = waitpid(child, &status, 0);
    } while (waited < 0 && errno == EINTR);
    finish(waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
}
