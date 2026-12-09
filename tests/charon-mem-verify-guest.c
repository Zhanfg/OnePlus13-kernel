/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <pthread.h>
#include <stdalign.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <unistd.h>

enum { PAGE = 4096, PAGES = 32, WORKERS = 4, ROUNDS = 8 };
static char sysfs[96], node[32];

static void halt(int status)
{
    fflush(NULL);
    if (status)
        fputs("CHARON_MEM_VERIFY_FAIL\n", stderr);
    sync();
    if (reboot(RB_POWER_OFF) < 0)
        perror("poweroff");
    for (;;)
        pause();
}

static void check(int ok, const char *operation)
{
    if (!ok) {
        fprintf(stderr, "check failed: %s (errno=%d)\n", operation, errno);
        halt(1);
    }
}

static void get(const char *path, char *buf, size_t capacity)
{
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    check(fd >= 0, path);
    ssize_t n = read(fd, buf, capacity - 1);
    check(n > 0 && (size_t)n < capacity - 1, path);
    buf[n] = '\0';
    check(close(fd) == 0, "close attribute");
}

static void put(const char *path, const char *data)
{
    int fd = open(path, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
    size_t len = strlen(data);
    check(fd >= 0, path);
    check(write(fd, data, len) == (ssize_t)len, path);
    check(close(fd) == 0, "close attribute");
}

static void attr_path(char *path, size_t cap, const char *attr)
{
    int n = snprintf(path, cap, "%s/%s", sysfs, attr);
    check(n > 0 && (size_t)n < cap, "attribute path");
}

static void get_attr(const char *attr, char *buf, size_t cap)
{
    char path[128];
    attr_path(path, sizeof(path), attr);
    get(path, buf, cap);
}

static void put_attr(const char *attr, const char *value)
{
    char path[128];
    attr_path(path, sizeof(path), attr);
    put(path, value);
}

static void load_if_present(const char *path)
{
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0 && errno == ENOENT)
        return;
    check(fd >= 0, path);
    check(syscall(SYS_finit_module, fd, "", 0) == 0, path);
    check(close(fd) == 0, "close module");
}

static void verify_no_swap(void)
{
    char buf[512];
    get("/proc/swaps", buf, sizeof(buf));
    char *end = strchr(buf, '\n');
    check(!strncmp(buf, "Filename", 8) && end && !end[1], "guest has no active swap");
}

static void pattern(uint8_t *bytes, unsigned slot, unsigned epoch)
{
    uint32_t s = UINT32_C(0x54dae3d1) ^ (slot * 4099U + epoch * 2339U);
    for (unsigned i = 0; i < PAGE; i++) {
        switch (slot % 4) {
        case 0:
            bytes[i] = (uint8_t)(0x55 + epoch);
            break;
        case 1:
            bytes[i] = (uint8_t)(((i / 19U) % 37U) + epoch);
            break;
        case 2:
            s ^= s << 13;
            s ^= s >> 17;
            s ^= s << 5;
            bytes[i] = (uint8_t)s;
            break;
        default:
            bytes[i] = (uint8_t)(((i / 19U) % 37U) + epoch + (i == slot));
            break;
        }
    }
}

static int round_trip(int fd, unsigned slot, unsigned epoch, int writing)
{
    alignas(PAGE) uint8_t sent[PAGE], received[PAGE];
    off_t offset = (off_t)slot * PAGE;
    pattern(sent, slot, epoch);
    if (writing && pwrite(fd, sent, PAGE, offset) != PAGE)
        return -1;
    if (pread(fd, received, PAGE, offset) != PAGE)
        return -1;
    if (memcmp(sent, received, PAGE))
        return -2;
    return 0;
}

struct worker {
    pthread_t thread;
    int fd;
    unsigned id;
    int result;
};

static void *overwrite(void *pointer)
{
    struct worker *worker = pointer;
    for (unsigned epoch = 1; epoch <= ROUNDS; epoch++)
        for (unsigned slot = worker->id; slot < PAGES; slot += WORKERS) {
            worker->result = round_trip(worker->fd, slot, epoch, 1);
            if (worker->result)
                return NULL;
        }
    return NULL;
}

int main(int argc, char **argv)
{
    char buf[512], active[64], id[24], proc_cmd[512];
    struct utsname uts;
    if (getpid() != 1 || argc != 2 || strcmp(argv[1], "charon-disposable-guest") ||
        access("/charon-mem-verify.initramfs", F_OK) != 0) {
        fputs("Only the generated disposable QEMU initramfs may run this test.\n", stderr);
        return 2;
    }

    setvbuf(stdout, NULL, _IOLBF, 0);
    check(uname(&uts) == 0 && !strcmp(uts.machine, "aarch64") &&
          sysconf(_SC_PAGESIZE) == PAGE, "ARM64 4 KiB guest");
    check(mount("proc", "/proc", "proc", MS_NODEV | MS_NOEXEC | MS_NOSUID, "") == 0, "mount proc");
    get("/proc/cmdline", proc_cmd, sizeof(proc_cmd));
    check(strstr(proc_cmd, "rdinit=/init") != NULL, "initramfs command line");
    verify_no_swap();
    check(mount("sysfs", "/sys", "sysfs", MS_NODEV | MS_NOEXEC | MS_NOSUID, "") == 0, "mount sysfs");
    load_if_present("/zsmalloc.ko");
    load_if_present("/zram.ko");

    unsigned index, major, minor;
    char suffix;
    get("/sys/class/zram-control/hot_add", buf, sizeof(buf));
    check(sscanf(buf, "%u%c", &index, &suffix) == 2 && suffix == '\n' && index < 32, "hot-add scratch ZRAM");
    snprintf(sysfs, sizeof(sysfs), "/sys/block/zram%u", index);
    snprintf(node, sizeof(node), "/dev/zram%u", index);
    snprintf(id, sizeof(id), "%u", index);
    get_attr("disksize", buf, sizeof(buf));
    check(!strcmp(buf, "0\n"), "scratch device pristine");
    get_attr("dev", buf, sizeof(buf));
    check(sscanf(buf, "%u:%u%c", &major, &minor, &suffix) == 3 && suffix == '\n' && major,
          "scratch device number");
    get_attr("comp_algorithm", buf, sizeof(buf));
    const char *begin = strchr(buf, '[');
    const char *end = begin ? strchr(begin + 1, ']') : NULL;
    check(end && end > begin + 1 && (size_t)(end - begin - 1) < sizeof(active), "selected compressor");
    memcpy(active, begin + 1, (size_t)(end - begin - 1));
    active[end - begin - 1] = '\0';
    check(strspn(active, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") ==
          strlen(active), "compressor token");

    put_attr("disksize", "131072");
    check(mknod(node, S_IFBLK | 0600, makedev(major, minor)) == 0, "create scratch node");
    int fd = open(node, O_RDWR | O_DIRECT | O_CLOEXEC | O_NOFOLLOW);
    struct stat st;
    check(fd >= 0 && fstat(fd, &st) == 0 && S_ISBLK(st.st_mode) &&
          st.st_rdev == makedev(major, minor), "open exact scratch device");

    for (unsigned i = 0; i < PAGES; i++)
        check(round_trip(fd, i, 0, 1) == 0, "initial page fixture");
    struct worker workers[WORKERS] = { 0 };
    for (unsigned i = 0; i < WORKERS; i++) {
        workers[i].fd = fd;
        workers[i].id = i;
        check(pthread_create(&workers[i].thread, NULL, overwrite, &workers[i]) == 0,
              "start disjoint-slot worker");
    }
    for (unsigned i = 0; i < WORKERS; i++)
        check(pthread_join(workers[i].thread, NULL) == 0 && !workers[i].result, "concurrent page overwrite");
    for (unsigned i = 0; i < PAGES; i++)
        check(round_trip(fd, i, ROUNDS, 0) == 0, "final exact page contents");

    unsigned long long orig, payload, allocated, limit, peak, same;
    get_attr("mm_stat", buf, sizeof(buf));
    check(sscanf(buf, "%llu %llu %llu %llu %llu %llu", &orig, &payload, &allocated, &limit, &peak,
                 &same) == 6 && orig == PAGE * PAGES && payload && allocated && same,
          "ZRAM counters and real SAME entries");
    printf("CHARON_MEM_VERIFY_DATA compressor=%s original=%llu payload=%llu allocated=%llu same=%llu\n",
           active, orig, payload, allocated, same);

    uint64_t discard[2] = { 0, PAGE };
    check(ioctl(fd, BLKDISCARD, discard) == 0, "discard one scratch page");
    alignas(PAGE) uint8_t received[PAGE];
    check(pread(fd, received, PAGE, 0) == PAGE, "read discarded scratch page");
    for (unsigned i = 0; i < PAGE; i++)
        check(received[i] == 0, "discarded page reads zero");
    check(round_trip(fd, 1, ROUNDS, 0) == 0, "adjacent page unchanged");
    check(close(fd) == 0, "close scratch device");
    verify_no_swap();
    put_attr("reset", "1");
    get_attr("disksize", buf, sizeof(buf));
    check(!strcmp(buf, "0\n"), "scratch reset");
    check(unlink(node) == 0, "remove scratch node");
    put("/sys/class/zram-control/hot_remove", id);
    check(access(sysfs, F_OK) == -1 && errno == ENOENT, "scratch device removed");
    puts("CHARON_MEM_VERIFY_PASS pages=32 workers=4 overwrite_rounds=8 discard=1 reset=1 hot_remove=1");
    halt(0);
    return 1;
}
