// SPDX-License-Identifier: GPL-2.0-only
/* Basic OverlayFS semantics on new scratch trees inside an isolated guest. */
#include <errno.h>
#include <fcntl.h>
#include <linux/magic.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <unistd.h>

#define SAFE_FLAGS (MS_NODEV | MS_NOSUID | MS_NOEXEC)
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "CHARON_OVERLAY_FAIL line=%d errno=%d\n", __LINE__, errno); \
    fflush(NULL); reboot(RB_POWER_OFF); _exit(1); } } while (0)

static void put(const char *path, const char *data, int flags)
{
    int fd = open(path, flags | O_WRONLY | O_NOFOLLOW | O_CLOEXEC, 0600);
    CHECK(fd >= 0 && write(fd, data, strlen(data)) == (ssize_t)strlen(data));
    CHECK(close(fd) == 0);
}

static void expect(const char *path, const char *data)
{
    char actual[80];
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    CHECK(fd >= 0);
    CHECK(read(fd, actual, sizeof(actual)) == (ssize_t)strlen(data));
    CHECK(!memcmp(actual, data, strlen(data)));
    CHECK(read(fd, actual, 1) == 0 && close(fd) == 0);
}

static void absent(const char *path)
{
    struct stat st;
    CHECK(lstat(path, &st) == -1 && errno == ENOENT);
}

static void attach_rw(void)
{
    CHECK(mount("overlay", "/merged", "overlay", SAFE_FLAGS,
                "lowerdir=/lower/base,upperdir=/scratch/upper,workdir=/scratch/work") == 0);
    struct statfs fs;
    CHECK(statfs("/merged", &fs) == 0 && fs.f_type == OVERLAYFS_SUPER_MAGIC);
}

int main(void)
{
    if (getpid() != 1) return 2;
    CHECK(sysconf(_SC_PAGESIZE) == 4096);
    CHECK(mount("tmpfs", "/lower", "tmpfs", SAFE_FLAGS, "size=1048576,mode=0755") == 0);
    CHECK(mount("tmpfs", "/scratch", "tmpfs", SAFE_FLAGS, "size=1048576,mode=0755") == 0);
    CHECK(mkdir("/scratch/upper", 0700) == 0 && mkdir("/scratch/work", 0700) == 0);
    CHECK(mkdir("/lower/base", 0755) == 0 && mkdir("/lower/empty", 0755) == 0);
    put("/lower/base/edit", "lower-content", O_CREAT | O_EXCL);
    put("/lower/base/delete", "keep-in-lower", O_CREAT | O_EXCL);
    CHECK(mount("tmpfs", "/lower", "tmpfs", SAFE_FLAGS | MS_REMOUNT | MS_RDONLY, NULL) == 0);
    attach_rw();
    expect("/merged/edit", "lower-content");
    absent("/scratch/upper/edit");
    put("/merged/edit", "copied-up", O_TRUNC);
    expect("/merged/edit", "copied-up");
    expect("/scratch/upper/edit", "copied-up");
    expect("/lower/base/edit", "lower-content");
    puts("CHARON_OVERLAY_COPY_UP");
    put("/merged/new", "only-in-upper", O_CREAT | O_EXCL);
    expect("/scratch/upper/new", "only-in-upper");
    absent("/lower/base/new");
    CHECK(unlink("/merged/delete") == 0);
    absent("/merged/delete");
    expect("/lower/base/delete", "keep-in-lower");
    CHECK(umount("/merged") == 0);
    attach_rw();
    expect("/merged/edit", "copied-up");
    expect("/merged/new", "only-in-upper");
    absent("/merged/delete");
    expect("/lower/base/delete", "keep-in-lower");
    CHECK(umount("/merged") == 0);
    puts("CHARON_OVERLAY_DELETE_PERSISTED");
    CHECK(mount("overlay", "/merged", "overlay", SAFE_FLAGS | MS_RDONLY,
                "lowerdir=/lower/base:/lower/empty") == 0);
    expect("/merged/edit", "lower-content");
    expect("/merged/delete", "keep-in-lower");
    CHECK(open("/merged/edit", O_WRONLY | O_NOFOLLOW | O_CLOEXEC) == -1 && errno == EROFS);
    CHECK(umount("/merged") == 0 && umount("/scratch") == 0 && umount("/lower") == 0);
    puts("CHARON_OVERLAY_READ_ONLY_AND_CLEAN");
    fflush(NULL);
    CHECK(reboot(RB_POWER_OFF) == 0);
    return 1;
}
