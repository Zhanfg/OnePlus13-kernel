// SPDX-License-Identifier: GPL-2.0-only
/* Isolated PID 1 fixture; no interfaces other than loopback are used. */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/gen_stats.h>
#include <linux/netlink.h>
#include <linux/rtnetlink.h>
#include <linux/pkt_sched.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <unistd.h>

#define HANDLE 0xcafe0000U
#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "CHARON_CAKE_FAIL line=%d errno=%d\n", __LINE__, errno); \
    fflush(NULL); reboot(RB_POWER_OFF); _exit(1); } } while (0)

static unsigned seq;
static int qdisc(int fd, int ifindex, int op, unsigned *packets)
{
    struct {
        struct nlmsghdr n;
        struct tcmsg t;
        char attr[RTA_SPACE(5)];
    } req = {0};
    const struct sockaddr_nl kernel = {.nl_family = AF_NETLINK};
    req.n.nlmsg_len = NLMSG_LENGTH(sizeof(req.t));
    req.n.nlmsg_type = op;
    req.n.nlmsg_flags = NLM_F_REQUEST | (op == RTM_GETQDISC ? NLM_F_DUMP : NLM_F_ACK);
    req.n.nlmsg_seq = ++seq;
    req.t.tcm_family = AF_UNSPEC;
    req.t.tcm_ifindex = ifindex;
    if (op != RTM_GETQDISC) {
        req.t.tcm_parent = TC_H_ROOT;
        req.t.tcm_handle = HANDLE;
    }
    if (op == RTM_NEWQDISC) {
        struct rtattr *a = (void *)req.attr;
        a->rta_type = TCA_KIND;
        a->rta_len = RTA_LENGTH(5);
        memcpy(RTA_DATA(a), "cake", 5);
        req.n.nlmsg_len += RTA_ALIGN(a->rta_len);
        req.n.nlmsg_flags |= NLM_F_CREATE | NLM_F_EXCL;
    }
    CHECK(sendto(fd, &req, req.n.nlmsg_len, 0,
                 (const struct sockaddr *)&kernel, sizeof(kernel)) == req.n.nlmsg_len);
    int found = 0;
    for (;;) {
        union { struct nlmsghdr align; char bytes[8192]; } b;
        struct sockaddr_nl from = {0};
        socklen_t slen = sizeof(from);
        int n = recvfrom(fd, b.bytes, sizeof(b.bytes), 0, (struct sockaddr *)&from, &slen);
        CHECK(n > 0 && slen == sizeof(from) && from.nl_pid == 0);
        for (struct nlmsghdr *h = (void *)b.bytes; NLMSG_OK(h, n); h = NLMSG_NEXT(h, n)) {
            CHECK(h->nlmsg_seq == seq && !(h->nlmsg_flags & NLM_F_DUMP_INTR));
            if (h->nlmsg_type == NLMSG_DONE) return found;
            if (h->nlmsg_type == NLMSG_ERROR) {
                CHECK(h->nlmsg_len >= NLMSG_LENGTH(sizeof(struct nlmsgerr)));
                int error = ((struct nlmsgerr *)NLMSG_DATA(h))->error;
                errno = -error;
                CHECK(!error && op != RTM_GETQDISC);
                return 0;
            }
            CHECK(h->nlmsg_type == RTM_NEWQDISC && h->nlmsg_len >= NLMSG_LENGTH(sizeof(req.t)));
            struct tcmsg *t = NLMSG_DATA(h);
            if (t->tcm_ifindex != ifindex || t->tcm_parent != TC_H_ROOT) continue;
            int rem = TCA_PAYLOAD(h);
            int kind = 0;
            unsigned count = 0;
            for (struct rtattr *a = TCA_RTA(t); RTA_OK(a, rem); a = RTA_NEXT(a, rem)) {
                if (a->rta_type == TCA_KIND && RTA_PAYLOAD(a) == 5 &&
                    !memcmp(RTA_DATA(a), "cake", 5)) kind = 1;
                if (a->rta_type == TCA_STATS2) {
                    int sub = RTA_PAYLOAD(a);
                    for (struct rtattr *s = RTA_DATA(a); RTA_OK(s, sub); s = RTA_NEXT(s, sub))
                        if (s->rta_type == TCA_STATS_BASIC && RTA_PAYLOAD(s) >= 12)
                            memcpy(&count, (const char *)RTA_DATA(s) + 8, 4);
                }
            }
            if (kind) {
                CHECK(t->tcm_handle == HANDLE && !found);
                found = 1;
                *packets = count;
            }
        }
    }
}

int main(void)
{
    if (getpid() != 1) return 2;
    CHECK(sysconf(_SC_PAGESIZE) == 4096);
    int module = open("/sch_cake.ko", O_RDONLY | O_CLOEXEC);
    CHECK(module >= 0);
    CHECK(syscall(SYS_finit_module, module, "", 0) == 0);
    CHECK(close(module) == 0);
    puts("CHARON_CAKE_MODULE_LOADED");
    int ctl = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_ROUTE);
    int tx = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    int rx = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    CHECK(ctl >= 0 && tx >= 0 && rx >= 0);
    struct ifreq ifr = {.ifr_name = "lo"};
    CHECK(ioctl(tx, SIOCGIFFLAGS, &ifr) == 0);
    ifr.ifr_flags |= IFF_UP;
    CHECK(ioctl(tx, SIOCSIFFLAGS, &ifr) == 0);
    int ifindex = if_nametoindex("lo");
    CHECK(ifindex > 0);
    unsigned packets = 0;
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, &packets) == 0);
    CHECK(qdisc(ctl, ifindex, RTM_NEWQDISC, &packets) == 0);
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, &packets) == 1 && packets == 0);
    struct sockaddr_in peer = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(peer);
    CHECK(bind(rx, (struct sockaddr *)&peer, sizeof(peer)) == 0);
    CHECK(getsockname(rx, (struct sockaddr *)&peer, &len) == 0);
    for (int i = 0; i < 16; i++) {
        unsigned char data[96], actual[96];
        for (size_t j = 0; j < sizeof(data); j++) data[j] = (unsigned char)(i * 13 + j);
        CHECK(sendto(tx, data, sizeof(data), 0, (struct sockaddr *)&peer, len) == sizeof(data));
        CHECK(recv(rx, actual, sizeof(actual), 0) == sizeof(actual));
        CHECK(!memcmp(data, actual, sizeof(data)));
    }
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, &packets) == 1 && packets == 16);
    puts("CHARON_CAKE_TRAFFIC_PASS packets=16 bytes=1536");
    CHECK(qdisc(ctl, ifindex, RTM_DELQDISC, &packets) == 0);
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, &packets) == 0);
    CHECK(syscall(SYS_delete_module, "sch_cake", O_NONBLOCK) == 0);
    puts("CHARON_CAKE_DETACHED_AND_UNLOADED");
    fflush(NULL);
    CHECK(reboot(RB_POWER_OFF) == 0);
    return 1;
}
