// SPDX-License-Identifier: GPL-2.0-only
/* Scratch tmpfs access-control checks, only as PID 1 of the isolated guest. */
#define _GNU_SOURCE
#include <endian.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <linux/magic.h>
#include <linux/posix_acl.h>
#include <linux/posix_acl_xattr.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/reboot.h>
#include <sys/vfs.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <unistd.h>

#define FILE_PATH "/scratch/fixture"
#define USER_ATTR "user.charon_fixture"
#define ACL_ATTR "system.posix_acl_access"
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "CHARON_TMPFS_FAIL line=%d errno=%d\n", __LINE__, errno); \
    fflush(NULL); reboot(RB_POWER_OFF); _exit(1); } } while (0)

static const unsigned char payload[] = {0x43, 0x48, 0x00, 0x52, 0x4f, 0x4e};
static const uid_t named = 65534;
static const uid_t unrelated = 65533;

static int can_read_as(int inherited_fd, uid_t id, int allow)
{
    if (close(inherited_fd) || prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) ||
        setgroups(0, NULL) || setresgid(id, id, id) || setresuid(id, id, id) ||
        geteuid() != id || getegid() != id || getgroups(0, NULL) != 0)
        return 10;
    int fd = open(FILE_PATH, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (!allow)
        return fd == -1 && errno == EACCES ? 0 : 11;
    if (fd < 0)
        return 12;
    unsigned char actual[sizeof(payload)];
    if (read(fd, actual, sizeof(actual)) != sizeof(actual) ||
        memcmp(actual, payload, sizeof(actual)) ||
        read(fd, actual, 1) != 0 || close(fd))
        return 13;
    fd = open(FILE_PATH, O_WRONLY | O_NOFOLLOW | O_CLOEXEC);
    return fd == -1 && errno == EACCES ? 0 : 14;
}

static void expect_read(int fd, uid_t id, int allow)
{
    pid_t child = fork();
    CHECK(child >= 0);
    if (child == 0)
        _exit(can_read_as(fd, id, allow));
    int status = 0;
    CHECK(waitpid(child, &status, 0) == child);
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 0)
        fprintf(stderr, "fixture child uid=%u allow=%d status=%d\n", (unsigned)id, allow, status);
    CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0);
}

#ifdef ACL_CANDIDATE
static int contains_attr(int fd, const char *name)
{
    char names[512];
    ssize_t n = flistxattr(fd, names, sizeof(names));
    CHECK(n >= 0 && (size_t)n <= sizeof(names));
    for (size_t off = 0; off < (size_t)n;) {
        size_t rem = (size_t)n - off;
        size_t size = strnlen(names + off, rem);
        CHECK(size < rem);
        if (!strcmp(names + off, name)) return 1;
        off += size + 1;
    }
    return 0;
}
#endif

int main(void)
{
    if (getpid() != 1) return 2;
    CHECK(sysconf(_SC_PAGESIZE) == 4096);
    CHECK(mount("tmpfs", "/scratch", "tmpfs", MS_NOSUID | MS_NODEV | MS_NOEXEC,
                "size=1048576,mode=0755") == 0);
    struct statfs fs;
    CHECK(statfs("/scratch", &fs) == 0 && fs.f_type == TMPFS_MAGIC);
    int fd = open(FILE_PATH, O_CREAT | O_EXCL | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0600);
    CHECK(fd >= 0 && write(fd, payload, sizeof(payload)) == sizeof(payload));
    expect_read(fd, named, 0);
    expect_read(fd, unrelated, 0);
    struct {
        struct posix_acl_xattr_header header;
        struct posix_acl_xattr_entry entries[5];
    } acl = {
        .header = {.a_version = htole32(POSIX_ACL_XATTR_VERSION)},
        .entries = {
            {htole16(ACL_USER_OBJ), htole16(ACL_READ | ACL_WRITE), htole32(UINT32_MAX)},
            {htole16(ACL_USER), htole16(ACL_READ), htole32(named)},
            {htole16(ACL_GROUP_OBJ), htole16(0), htole32(UINT32_MAX)},
            {htole16(ACL_MASK), htole16(ACL_READ), htole32(UINT32_MAX)},
            {htole16(ACL_OTHER), htole16(0), htole32(UINT32_MAX)},
        },
    };
#ifdef ACL_CANDIDATE
    const unsigned char value[] = {0, 1, 2, 0xff};
    unsigned char xattr[sizeof(value)];
    CHECK(fsetxattr(fd, USER_ATTR, value, sizeof(value), XATTR_CREATE) == 0);
    CHECK(fsetxattr(fd, USER_ATTR, value, sizeof(value), XATTR_CREATE) == -1 && errno == EEXIST);
    CHECK(contains_attr(fd, USER_ATTR));
    CHECK(fgetxattr(fd, USER_ATTR, xattr, sizeof(xattr)) == sizeof(value));
    CHECK(!memcmp(value, xattr, sizeof(value)));
    CHECK(fremovexattr(fd, USER_ATTR) == 0);
    CHECK(fgetxattr(fd, USER_ATTR, xattr, sizeof(xattr)) == -1 && errno == ENODATA);
    CHECK(!contains_attr(fd, USER_ATTR));
    puts("CHARON_TMPFS_XATTR_PASS");
    unsigned char readback[sizeof(acl)];
    CHECK(fsetxattr(fd, ACL_ATTR, &acl, sizeof(acl), 0) == 0);
    CHECK(fgetxattr(fd, ACL_ATTR, readback, sizeof(readback)) == sizeof(acl));
    CHECK(!memcmp(readback, &acl, sizeof(acl)));
    expect_read(fd, named, 1);
    expect_read(fd, unrelated, 0);
    CHECK(fremovexattr(fd, ACL_ATTR) == 0);
    CHECK(fgetxattr(fd, ACL_ATTR, readback, sizeof(readback)) == -1 && errno == ENODATA);
    expect_read(fd, named, 0);
    expect_read(fd, unrelated, 0);
    puts("CHARON_TMPFS_ACL_PASS read_only=1 unrelated_denied=1 revoked=1");
#else
    CHECK(fsetxattr(fd, USER_ATTR, payload, sizeof(payload), XATTR_CREATE) == -1 && errno == EOPNOTSUPP);
    CHECK(fsetxattr(fd, ACL_ATTR, &acl, sizeof(acl), 0) == -1 && errno == EOPNOTSUPP);
    expect_read(fd, named, 0);
    puts("CHARON_TMPFS_STOCK_UNSUPPORTED");
#endif
    CHECK(close(fd) == 0 && unlink(FILE_PATH) == 0);
    CHECK(umount("/scratch") == 0);
    puts("CHARON_TMPFS_CLEAN");
    fflush(NULL);
    CHECK(reboot(RB_POWER_OFF) == 0);
    return 1;
}
