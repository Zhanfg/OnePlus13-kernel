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

static void expect_attribute(const char *path, const char *value)
{
    char text[512];
    read_attr(path, text, sizeof(text));
    assert_check(!strcmp(text, value), path);
}

static void expect_backing_stats(unsigned long long count, unsigned long long reads,
                                 unsigned long long writes)
{
    char text[512];
    unsigned long long actual_count, actual_reads, actual_writes;
    read_attr("/sys/block/zram0/bd_stat", text, sizeof(text));
    printf("writeback bd_stat: %s", text);
    assert_check(sscanf(text, "%llu %llu %llu", &actual_count, &actual_reads, &actual_writes) == 3 &&
                 actual_count == count && actual_reads == reads && actual_writes == writes,
                 "expected exact 4 KiB backing counters");
}

static void expect_rejected_write(const char *path, const char *request, int expected_errno)
{
    int fd = open(path, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail(path);
    ssize_t result = write(fd, request, strlen(request));
    assert_check(result == -1 && errno == expected_errno, path);
    if (close(fd) < 0)
        fail("close rejected sysfs control");
}

static void check_writeback(void)
{
    /* The launcher never adds a disk. ram0 is the pre-existing volatile brd device
     * inside the disposable VM, not a path selected by the caller. */
    expect_attribute("/sys/block/ram0/dev", "1:0\n");
    expect_attribute("/sys/block/ram0/size", "16384\n");
    if (mknod("/dev/ram0", S_IFBLK | 0600, makedev(1, 0)) < 0)
        fail("create guest ramdisk node");
    expect_attribute("/sys/block/zram0/backing_dev", "none\n");
    write_attr("/sys/block/zram0/backing_dev", "/dev/ram0");
    expect_attribute("/sys/block/zram0/backing_dev", "/dev/ram0\n");
    write_attr("/sys/block/zram0/disksize", "4194304");
    write_attr("/sys/block/zram0/writeback_limit", "0");
    write_attr("/sys/block/zram0/writeback_limit_enable", "1");
    expect_attribute("/sys/block/zram0/writeback_limit_enable", "1\n");
    expect_backing_stats(0, 0, 0);

    int fd = open("/dev/zram0", O_RDWR | O_DIRECT | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail("open zram0 for writeback");
    alignas(4096) uint8_t sent[4096], received[4096];
    pattern(sent, 91);
    if (pwrite(fd, sent, sizeof(sent), 0) != sizeof(sent))
        fail("seed one zram page");
    if (fsync(fd) < 0)
        fail("flush zram before writeback");

    const char page_request[] = "page_index=0";
    expect_rejected_write("/sys/block/zram0/writeback", page_request, EIO);
    expect_backing_stats(0, 0, 0);

    write_attr("/sys/block/zram0/writeback_limit", "1");
    write_attr("/sys/block/zram0/writeback", page_request);
    expect_attribute("/sys/block/zram0/writeback_limit", "0\n");
    expect_backing_stats(1, 0, 1);
    if (pread(fd, received, sizeof(received), 0) != sizeof(received))
        fail("read backed page");
    assert_check(!memcmp(sent, received, sizeof(sent)), "read back exact backed page");
    expect_backing_stats(1, 1, 1);
    if (close(fd) < 0)
        fail("close writeback zram");
    write_attr("/sys/block/zram0/reset", "1");
    expect_attribute("/sys/block/zram0/disksize", "0\n");
    expect_attribute("/sys/block/zram0/backing_dev", "none\n");
    expect_backing_stats(0, 0, 0);
    puts("CHARON_ZRAM_WRITEBACK_PASS budget=1 writes=1 reads=1");
}

static unsigned long long stored_bytes(unsigned long long expected_original)
{
    char text[512];
    unsigned long long original, compressed;
    read_attr("/sys/block/zram0/mm_stat", text, sizeof(text));
    assert_check(sscanf(text, "%llu %llu", &original, &compressed) == 2 &&
                 original == expected_original, "recompression preserves original page count");
    return compressed;
}

static void recompression_pattern(uint8_t *out, unsigned page)
{
    for (size_t i = 0; i < 4096; i++)
        out[i] = (uint8_t)(page * 5U + 3U * (i / 64U));
}

static void check_recompression(const char *primary)
{
    enum { page_size = 4096, pages = 16 };
    const unsigned long long original = (unsigned long long)page_size * pages;
    const char *control = "/sys/block/zram0/recompress";
    const char *request = "type=idle algo=zstd";
    write_attr("/sys/block/zram0/recomp_algorithm", "algo=zstd priority=1");
    char text[512];
    read_attr("/sys/block/zram0/recomp_algorithm", text, sizeof(text));
    assert_check(!strncmp(text, "#1: ", 4) && matches_active(text, "zstd"),
                 "registered ZSTD as the secondary compressor");
    write_attr("/sys/block/zram0/disksize", "4194304");
    int fd = open("/dev/zram0", O_RDWR | O_DIRECT | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        fail("open zram0 for recompression");
    alignas(page_size) uint8_t sent[page_size], received[page_size];
    for (unsigned i = 0; i < pages; i++) {
        recompression_pattern(sent, i);
        if (pwrite(fd, sent, sizeof(sent), (off_t)i * page_size) != sizeof(sent))
            fail("seed ZRAM recompression pages");
    }
    if (fsync(fd) < 0)
        fail("flush zram before recompression");
    unsigned long long before = stored_bytes(original);
    assert_check(before > 0 && before < original, "primary compressor stores the fixture");
    expect_rejected_write(control, "type=idle algo=not-configured", EINVAL);
    write_attr(control, request);
    assert_check(stored_bytes(original) == before, "unmarked pages not recompressed");
    write_attr("/sys/block/zram0/idle", "all");
    write_attr(control, request);
    unsigned long long after = stored_bytes(original);
    assert_check(after > 0 && after < before, "secondary compressor reduces payload bytes");
    write_attr("/sys/block/zram0/idle", "all");
    write_attr(control, request);
    assert_check(stored_bytes(original) == after, "repeat pass with same compressor is stable");
    for (unsigned i = 0; i < pages; i++) {
        recompression_pattern(sent, i);
        if (pread(fd, received, sizeof(received), (off_t)i * page_size) != sizeof(received))
            fail("read recompressed zram page");
        assert_check(!memcmp(sent, received, sizeof(sent)), "exact recompressed page round trip");
    }
    read_attr("/sys/block/zram0/comp_algorithm", text, sizeof(text));
    assert_check(matches_active(text, primary), "primary compressor did not change");
    if (close(fd) < 0)
        fail("close recompression zram");
    write_attr("/sys/block/zram0/reset", "1");
    expect_attribute("/sys/block/zram0/disksize", "0\n");
    assert_check(stored_bytes(0) == 0, "reset clears compressed data");
    printf("recompression payload bytes: %llu -> %llu\n", before, after);
    puts("CHARON_ZRAM_RECOMPRESS_PASS algorithm=zstd pages=16");
}

int main(int argc, char **argv)
{
    if (getpid() != 1) {
        fputs("This test is restricted to a disposable VM as PID 1.\n", stderr);
        return 2;
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    assert_check(argc >= 2 && argc <= 4 &&
                 (!strcmp(argv[1], "lz4") || !strcmp(argv[1], "lzo-rle")), "expected test arguments");
    int writeback = 0, recompress = 0;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "writeback") && !writeback)
            writeback = 1;
        else if (!strcmp(argv[i], "recompress") && !recompress)
            recompress = 1;
        else
            assert_check(0, "unrecognized or duplicate test option");
    }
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
    if (writeback)
        check_writeback();
    if (recompress)
        check_recompression(argv[1]);
    printf("CHARON_ZRAM_PASS %s pages=16 page_size=4096\n", argv[1]);
    halt(1);
}
