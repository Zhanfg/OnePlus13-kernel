/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <stdalign.h>
#include <sys/utsname.h>
#include <unistd.h>

static void halt(int success)
{
    fflush(NULL);
    if (!success)
        fputs("CHARON_ZRAM_FAIL\n", stderr);
    sync();
    if (reboot(RB_POWER_OFF) < 0)
        perror("poweroff");
    for (;;)
        pause();
}

static void fail(const char *operation)
{
    perror(operation);
    halt(0);
}

static void assert_check(int value, const char *condition)
{
    if (!value) {
        fprintf(stderr, "check failed: %s\n", condition);
        halt(0);
    }
}

static void load(const char *path)
{
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail(path);
    if (syscall(SYS_finit_module, fd, "", 0) < 0)
        fail(path);
    if (close(fd) < 0)
        fail("close module input");
    printf("loaded %s (ordinary signature policy)\n", path);
}

static void write_attr(const char *path, const char *value)
{
    int fd = open(path, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail(path);
    size_t len = strlen(value);
    if (write(fd, value, len) != (ssize_t)len)
        fail("write sysfs attribute");
    if (close(fd) < 0)
        fail("close sysfs attribute");
}

static void read_attr(const char *path, char *buf, size_t size)
{
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail(path);
    ssize_t n = read(fd, buf, size - 1);
    if (n < 1)
        fail("read sysfs attribute");
    assert_check((size_t)n < size - 1, "attribute not truncated");
    buf[n] = '\0';
    if (close(fd) < 0)
        fail("close sysfs attribute");
}

static int matches_active(const char *list, const char *expected)
{
    const char *start = strchr(list, '[');
    const char *end = start ? strchr(start + 1, ']') : NULL;
    return end && !strchr(end + 1, '[') && end - start - 1 == (ptrdiff_t)strlen(expected) &&
           !memcmp(start + 1, expected, strlen(expected));
}

static void pattern(uint8_t *out, unsigned n)
{
    for (size_t i = 0; i < 4096; i++)
        out[i] = n % 2 ? (uint8_t)(n + i % 31U) : (uint8_t)((n + 7U) ^ ((i / 3U) % 47U));
}

int main(int argc, char **argv)
{
    if (getpid() != 1) {
        fputs("This test is restricted to a disposable VM as PID 1.\n", stderr);
        return 2;
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    assert_check(argc == 2 && (!strcmp(argv[1], "lz4") || !strcmp(argv[1], "lzo-rle")), "expected algorithm argument");
    struct utsname info;
    if (uname(&info) < 0)
        fail("uname");
    assert_check(!strcmp(info.release, "6.6.118-4k") && !strcmp(info.machine, "aarch64") &&
                 sysconf(_SC_PAGESIZE) == 4096, "expected ARM64 4K build");
    if (mount("sysfs", "/sys", "sysfs", MS_NODEV | MS_NOEXEC | MS_NOSUID, "") < 0)
        fail("mount sysfs");
    char info_buf[512];
    load("/zsmalloc.ko");
    load("/zram.ko");
    read_attr("/sys/block/zram0/comp_algorithm", info_buf, sizeof(info_buf));
    printf("comp_algorithm before initialization: %s", info_buf);
    assert_check(matches_active(info_buf, argv[1]), "expected default compression algorithm");

    write_attr("/sys/block/zram0/disksize", "4194304");
    read_attr("/sys/block/zram0/dev", info_buf, sizeof(info_buf));
    unsigned dev_major, dev_minor;
    char suffix;
    assert_check(sscanf(info_buf, "%u:%u%c", &dev_major, &dev_minor, &suffix) == 3 &&
                 suffix == '\n' && dev_major > 0 && dev_minor == 0, "zram0 device number");
    if (mknod("/dev/zram0", S_IFBLK | 0600, makedev(dev_major, dev_minor)) < 0)
        fail("create guest zram0 device node");
    int fd = open("/dev/zram0", O_RDWR | O_DIRECT | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail("open /dev/zram0");
    struct stat st;
    if (fstat(fd, &st) < 0)
        fail("stat /dev/zram0");
    assert_check(S_ISBLK(st.st_mode), "zram0 is a block device");

    alignas(4096) uint8_t sent[4096], received[4096];
    for (unsigned i = 0; i < 16; i++) {
        pattern(sent, i);
        if (pwrite(fd, sent, sizeof(sent), (off_t)i * 4096) != sizeof(sent))
            fail("write zram page");
    }
    if (fsync(fd) < 0)
        fail("flush zram");
    for (unsigned i = 0; i < 16; i++) {
        pattern(sent, i);
        if (pread(fd, received, sizeof(received), (off_t)i * 4096) != sizeof(received))
            fail("read zram page");
        assert_check(!memcmp(sent, received, sizeof(sent)), "exact page round trip");
    }
    read_attr("/sys/block/zram0/mm_stat", info_buf, sizeof(info_buf));
    unsigned long long original, compressed, memory;
    assert_check(sscanf(info_buf, "%llu %llu %llu", &original, &compressed, &memory) == 3 &&
                 original == 65536 && compressed > 0 && compressed < original && memory > 0,
                 "nonzero compressed storage");
    if (close(fd) < 0)
        fail("close zram");
    write_attr("/sys/block/zram0/reset", "1");
    read_attr("/sys/block/zram0/disksize", info_buf, sizeof(info_buf));
    assert_check(!strcmp(info_buf, "0\n"), "reset disksize is zero");
    printf("CHARON_ZRAM_PASS %s pages=16 page_size=4096\n", argv[1]);
    halt(1);
}
