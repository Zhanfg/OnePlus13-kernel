// SPDX-License-Identifier: GPL-2.0-only
/* This fixture runs only as PID 1 of an isolated ARM64 guest. */
#include <errno.h>
#include <fcntl.h>
#include <linux/f2fs.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <unistd.h>

#define SEED_BYTES (128ULL << 20)
#define DATA_BYTES (256U << 10)
#define SAFE_FLAGS (MS_NODEV | MS_NOSUID | MS_NOEXEC)
#define REQUIRE(x) do { if (!(x)) { \
    fprintf(stderr, "CHARON_F2FS_FAIL line=%d errno=%d\n", __LINE__, errno); \
    fflush(NULL); reboot(RB_POWER_OFF); _exit(1); } } while (0)

struct mode {
    const char *tag;
    const char *mount_alg;
    unsigned id;
};

/* Match enum compress_algorithm_type at the pinned Charon commit. */
static const struct mode modes[] = {
    {"lzo", "lzo", 0},
    {"lzo-rle", "lzo-rle", 3},
    {"lz4", "lz4", 1},
    {"lz4hc", "lz4:9", 1},
    {"zstd", "zstd", 2},
};

static void fill_block(unsigned char *p, size_t pos)
{
    for (size_t j = 0; j < 4096; j++)
        p[j] = (unsigned char)((pos / 4096) * 13 + (j % 29));
}

static void copy_seed(void)
{
    static unsigned char block[1 << 20];
    uint64_t capacity = 0;
    struct stat st;
    int in = open("/seed.f2fs", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    int out = open("/dev/ram0", O_WRONLY | O_NOFOLLOW | O_CLOEXEC);
    REQUIRE(in >= 0 && out >= 0);
    REQUIRE(fstat(in, &st) == 0 && S_ISREG(st.st_mode) && st.st_size == SEED_BYTES);
    REQUIRE(fstat(out, &st) == 0 && S_ISBLK(st.st_mode));
    REQUIRE(ioctl(out, BLKGETSIZE64, &capacity) == 0 && capacity == SEED_BYTES);
    for (uint64_t pos = 0; pos < SEED_BYTES; pos += sizeof(block)) {
        REQUIRE(read(in, block, sizeof(block)) == sizeof(block));
        /* The new RAM disk starts at zero; copy only nonzero portions. */
        size_t j = 0;
        while (j < sizeof(block) && !block[j]) j++;
        if (j != sizeof(block))
            REQUIRE(pwrite(out, block, sizeof(block), pos) == sizeof(block));
    }
    REQUIRE(fsync(out) == 0);
    REQUIRE(close(out) == 0 && close(in) == 0);
    REQUIRE(unlink("/seed.f2fs") == 0);
}

static void check_hc_mount(void)
{
    char row[4096];
    FILE *f = fopen("/proc/mounts", "re");
    REQUIRE(f != NULL);
    int found = 0;
    while (fgets(row, sizeof(row), f))
        if (strstr(row, " /scratch f2fs ") && strstr(row, ",compress_algorithm=lz4:9,"))
            found++;
    REQUIRE(!ferror(f) && fclose(f) == 0 && found == 1);
}

static void attach(const char *algo)
{
    char opts[128];
    int n = snprintf(opts, sizeof(opts), "compress_algorithm=%s,compress_log_size=2,nodiscard", algo);
    REQUIRE(n > 0 && (size_t)n < sizeof(opts));
    REQUIRE(mount("/dev/ram0", "/scratch", "f2fs", SAFE_FLAGS, opts) == 0);
    if (!strcmp(algo, "lz4:9"))
        check_hc_mount();
}

static void write_file(const struct mode *mode)
{
    char path[80];
    REQUIRE(snprintf(path, sizeof(path), "/scratch/%s.dat", mode->tag) > 0);
    int fd = open(path, O_CREAT | O_EXCL | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0600);
    REQUIRE(fd >= 0);
    unsigned flags;
    struct f2fs_comp_option compression;
    REQUIRE(ioctl(fd, F2FS_IOC_GET_COMPRESS_OPTION, &compression) == -1 && errno == ENODATA);
    REQUIRE(ioctl(fd, FS_IOC_GETFLAGS, &flags) == 0);
    flags |= FS_COMPR_FL;
    REQUIRE(ioctl(fd, FS_IOC_SETFLAGS, &flags) == 0);
    REQUIRE(ioctl(fd, F2FS_IOC_GET_COMPRESS_OPTION, &compression) == 0);
    REQUIRE(compression.algorithm == mode->id && compression.log_cluster_size == 2);
    uint64_t saved = 1;
    REQUIRE(ioctl(fd, F2FS_IOC_GET_COMPRESS_BLOCKS, &saved) == 0 && saved == 0);
    for (size_t pos = 0; pos < DATA_BYTES; pos += 4096) {
        unsigned char block[4096];
        fill_block(block, pos);
        REQUIRE(write(fd, block, sizeof(block)) == sizeof(block));
    }
    REQUIRE(fsync(fd) == 0);
    REQUIRE(close(fd) == 0);
}

static void verify_file(const struct mode *mode)
{
    char path[80];
    REQUIRE(snprintf(path, sizeof(path), "/scratch/%s.dat", mode->tag) > 0);
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    REQUIRE(fd >= 0);
    struct f2fs_comp_option compression;
    REQUIRE(ioctl(fd, F2FS_IOC_GET_COMPRESS_OPTION, &compression) == 0);
    REQUIRE(compression.algorithm == mode->id && compression.log_cluster_size == 2);
    uint64_t saved = 0;
    REQUIRE(ioctl(fd, F2FS_IOC_GET_COMPRESS_BLOCKS, &saved) == 0);
    REQUIRE(saved > 0 && saved < DATA_BYTES / 4096);
    for (size_t pos = 0; pos < DATA_BYTES; pos += 4096) {
        unsigned char expected[4096], observed[4096];
        fill_block(expected, pos);
        REQUIRE(read(fd, observed, sizeof(observed)) == sizeof(observed));
        REQUIRE(!memcmp(expected, observed, sizeof(expected)));
    }
    unsigned char eof;
    REQUIRE(read(fd, &eof, 1) == 0);
    REQUIRE(close(fd) == 0);
    printf("CHARON_F2FS_PASS %s bytes=%u saved_blocks=%llu\n",
           mode->tag, DATA_BYTES, (unsigned long long)saved);
}

int main(void)
{
    if (getpid() != 1) return 2;
    REQUIRE(sysconf(_SC_PAGESIZE) == 4096);
    REQUIRE(mount("proc", "/proc", "proc", SAFE_FLAGS, NULL) == 0);
    copy_seed();
    for (size_t i = 0; i < sizeof(modes) / sizeof(modes[0]); i++) {
        attach(modes[i].mount_alg);
        write_file(&modes[i]);
        REQUIRE(umount("/scratch") == 0);
    }
    attach("lzo");
    for (size_t i = 0; i < sizeof(modes) / sizeof(modes[0]); i++)
        verify_file(&modes[i]);
    REQUIRE(umount("/scratch") == 0);
    REQUIRE(umount("/proc") == 0);
    puts("CHARON_F2FS_CLEAN");
    fflush(NULL);
    REQUIRE(reboot(RB_POWER_OFF) == 0);
    return 1;
}
