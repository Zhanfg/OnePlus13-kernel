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

#define KIND_BYTES 16
struct queue_stats {
    char kind[KIND_BYTES];
    unsigned handle;
    unsigned packets;
};

#if defined(BUILTIN_QDISCS)
#define FAILURE "CHARON_QDISC_FAIL"
#elif defined(PIE_QDISC)
#define QDISC_KIND "pie"
#define MODULE_NAME "sch_pie"
#define PREFIX "CHARON_PIE"
#define FAILURE PREFIX "_FAIL"
#else
#define QDISC_KIND "cake"
#define MODULE_NAME "sch_cake"
#define PREFIX "CHARON_CAKE"
#define FAILURE PREFIX "_FAIL"
#endif

#define HANDLE 0xcafe0000U
#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, FAILURE " line=%d errno=%d\n", __LINE__, errno); \
    fflush(NULL); reboot(RB_POWER_OFF); _exit(1); } } while (0)

static unsigned seq;
static int qdisc(int fd, int ifindex, int op, const char *name, struct queue_stats *stats)
{
    struct {
        struct nlmsghdr n;
        struct tcmsg t;
        char attr[RTA_SPACE(KIND_BYTES)];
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
        size_t size = strlen(name) + 1;
        CHECK(size <= KIND_BYTES);
        a->rta_len = RTA_LENGTH(size);
        memcpy(RTA_DATA(a), name, size);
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
        int n = recvfrom(fd, b.bytes, sizeof(b.bytes), MSG_TRUNC, (struct sockaddr *)&from, &slen);
        CHECK(n > 0 && (size_t)n <= sizeof(b.bytes) && slen == sizeof(from) && from.nl_pid == 0);
        for (struct nlmsghdr *h = (void *)b.bytes; NLMSG_OK(h, n); h = NLMSG_NEXT(h, n)) {
            CHECK(h->nlmsg_seq == seq && !(h->nlmsg_flags & NLM_F_DUMP_INTR));
            if (h->nlmsg_type == NLMSG_DONE) {
                int status;
                CHECK(op == RTM_GETQDISC && h->nlmsg_len >= NLMSG_LENGTH(sizeof(status)));
                memcpy(&status, NLMSG_DATA(h), sizeof(status));
                CHECK(status == 0);
                return found;
            }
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
            CHECK(stats && !found);
            stats->handle = t->tcm_handle;
            for (struct rtattr *a = TCA_RTA(t); RTA_OK(a, rem); a = RTA_NEXT(a, rem)) {
                if (a->rta_type == TCA_KIND) {
                    size_t len = RTA_PAYLOAD(a);
                    CHECK(len > 1 && len <= sizeof(stats->kind));
                    memcpy(stats->kind, RTA_DATA(a), len);
                    CHECK(strnlen(stats->kind, len) == len - 1);
                }
                if (a->rta_type == TCA_STATS2) {
                    int sub = RTA_PAYLOAD(a);
                    for (struct rtattr *s = RTA_DATA(a); RTA_OK(s, sub); s = RTA_NEXT(s, sub))
                        if (s->rta_type == TCA_STATS_BASIC && RTA_PAYLOAD(s) >= 12)
                            memcpy(&stats->packets, (const char *)RTA_DATA(s) + 8,
                                   sizeof(stats->packets));
                }
            }
            CHECK(stats->kind[0]);
            found = 1;
        }
    }
}

static void exercise_queue(int ctl, int ifindex, int tx, int rx,
                           const struct sockaddr_in *peer, const char *name)
{
    struct queue_stats baseline = {0}, active = {0}, after = {0};
    int had_root = qdisc(ctl, ifindex, RTM_GETQDISC, NULL, &baseline);
    CHECK(qdisc(ctl, ifindex, RTM_NEWQDISC, name, NULL) == 0);
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, NULL, &active) == 1);
    CHECK(active.handle == HANDLE && !strcmp(active.kind, name) && active.packets == 0);
    for (unsigned i = 0; i < 16; i++) {
        unsigned char data[96], actual[97];
        for (size_t j = 0; j < sizeof(data); j++) data[j] = (unsigned char)(i * 13 + j);
        CHECK(sendto(tx, data, sizeof(data), 0, (const struct sockaddr *)peer,
                     sizeof(*peer)) == sizeof(data));
        CHECK(recv(rx, actual, sizeof(actual), 0) == sizeof(data));
        CHECK(!memcmp(data, actual, sizeof(data)));
    }
    active = (struct queue_stats){0};
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, NULL, &active) == 1);
    CHECK(active.handle == HANDLE && !strcmp(active.kind, name) && active.packets == 16);
    CHECK(qdisc(ctl, ifindex, RTM_DELQDISC, NULL, NULL) == 0);
    CHECK(qdisc(ctl, ifindex, RTM_GETQDISC, NULL, &after) == had_root);
    CHECK(after.handle == baseline.handle && !strcmp(after.kind, baseline.kind));
#ifdef BUILTIN_QDISCS
    printf("CHARON_QDISC_PASS %s packets=16 bytes=1536 restored=1\n", name);
#else
    puts(PREFIX "_TRAFFIC_PASS packets=16 bytes=1536");
#endif
}

int main(void)
{
    if (getpid() != 1) return 2;
    CHECK(sysconf(_SC_PAGESIZE) == 4096);
#ifndef BUILTIN_QDISCS
    int module = open("/" MODULE_NAME ".ko", O_RDONLY | O_CLOEXEC);
    CHECK(module >= 0);
    CHECK(syscall(SYS_finit_module, module, "", 0) == 0);
    CHECK(close(module) == 0);
    puts(PREFIX "_MODULE_LOADED");
#endif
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
    struct sockaddr_in peer = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(peer);
    CHECK(bind(rx, (struct sockaddr *)&peer, sizeof(peer)) == 0);
    CHECK(getsockname(rx, (struct sockaddr *)&peer, &len) == 0 && len == sizeof(peer));
#ifdef BUILTIN_QDISCS
    exercise_queue(ctl, ifindex, tx, rx, &peer, "fq");
    exercise_queue(ctl, ifindex, tx, rx, &peer, "fq_codel");
#else
    exercise_queue(ctl, ifindex, tx, rx, &peer, QDISC_KIND);
    CHECK(syscall(SYS_delete_module, MODULE_NAME, O_NONBLOCK) == 0);
    puts(PREFIX "_DETACHED_AND_UNLOADED");
#endif
    fflush(NULL);
    CHECK(reboot(RB_POWER_OFF) == 0);
    return 1;
}
