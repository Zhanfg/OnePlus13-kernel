// SPDX-License-Identifier: GPL-2.0-only
/* Mount propagation and permission controls, only in an isolated 4K guest. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define SAFE (MS_NODEV | MS_NOSUID | MS_NOEXEC)
#define TARGET "/scratch/target"
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "CHARON_MNTNS_FAIL line=%d errno=%d\n", __LINE__, errno); \
    fflush(NULL); reboot(RB_POWER_OFF); _exit(1); } } while (0)

static void put(const char *path, const char *value)
{
    int fd = open(path, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW | O_CLOEXEC, 0600);
    CHECK(fd >= 0 && write(fd, value, strlen(value)) == (ssize_t)strlen(value));
    CHECK(close(fd) == 0);
}

static void expect(const char *path, const char *value)
{
    char bytes[24];
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    CHECK(fd >= 0 && read(fd, bytes, sizeof(bytes)) == (ssize_t)strlen(value));
    CHECK(!memcmp(bytes, value, strlen(value)));
    CHECK(read(fd, bytes, 1) == 0 && close(fd) == 0);
}

static void absent(const char *path)
{
    struct stat st;
    CHECK(lstat(path, &st) == -1 && errno == ENOENT);
}

static void wait_success(pid_t child)
{
    int status;
    CHECK(waitpid(child, &status, 0) == child);
    CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0);
}

static struct stat mount_ns(void)
{
    struct stat st;
    CHECK(stat("/proc/self/ns/mnt", &st) == 0);
    return st;
}

static int same_inode(struct stat a, struct stat b)
{
    return a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}

static int scratch_is_shared(void)
{
    char line[1024];
    int shared = 0;
    FILE *f = fopen("/proc/self/mountinfo", "re");
    CHECK(f != NULL);
    while (fgets(line, sizeof(line), f)) {
        char *separator = strstr(line, " - ");
        if (!separator)
            continue;
        *separator = '\0';
        if (strstr(line, " /scratch ") && strstr(line, " shared:"))
            shared++;
    }
    CHECK(!ferror(f) && fclose(f) == 0 && shared <= 1);
    return shared;
}

static void permission_check(void)
{
    pid_t child = fork();
    CHECK(child >= 0);
    if (child == 0) {
        const uid_t id = 65534;
        if (setgroups(0, NULL) || setresgid(id, id, id) || setresuid(id, id, id))
            _exit(2);
        _exit(unshare(CLONE_NEWNS) == -1 && errno == EPERM ? 0 : 3);
    }
    wait_success(child);
    puts("CHARON_MNTNS_UNPRIVILEGED_DENIED");
}

int main(void)
{
    if (getpid() != 1) return 2;
    CHECK(sysconf(_SC_PAGESIZE) == 4096);
    CHECK(mount("proc", "/proc", "proc", SAFE, NULL) == 0);
    CHECK(mount("tmpfs", "/scratch", "tmpfs", SAFE, "size=1048576,mode=0755") == 0);
    CHECK(mount(NULL, "/scratch", NULL, MS_SHARED, NULL) == 0 && scratch_is_shared());
    CHECK(mkdir(TARGET, 0755) == 0);
    put(TARGET "/parent", "inherited");
    struct stat parent_ns = mount_ns();
    permission_check();

    int ready[2], proceed[2];
    CHECK(pipe2(ready, O_CLOEXEC) == 0 && pipe2(proceed, O_CLOEXEC) == 0);
    pid_t child = fork();
    CHECK(child >= 0);
    if (child == 0) {
        CHECK(close(ready[0]) == 0 && close(proceed[1]) == 0);
        CHECK(same_inode(mount_ns(), parent_ns));
        CHECK(unshare(CLONE_NEWNS) == 0 && !same_inode(mount_ns(), parent_ns));
        CHECK(scratch_is_shared());
        CHECK(mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL) == 0);
        CHECK(!scratch_is_shared());
        expect(TARGET "/parent", "inherited");
        CHECK(mount("tmpfs", TARGET, "tmpfs", SAFE, "size=1048576,mode=0755") == 0);
        absent(TARGET "/parent");
        put(TARGET "/child", "private");
        expect(TARGET "/child", "private");
        CHECK(write(ready[1], "R", 1) == 1);
        char tag;
        CHECK(read(proceed[0], &tag, 1) == 1 && tag == 'P');
        CHECK(umount(TARGET) == 0);
        expect(TARGET "/parent", "inherited");
        absent(TARGET "/child");
        CHECK(write(ready[1], "U", 1) == 1);
        _exit(0);
    }
    CHECK(close(ready[1]) == 0 && close(proceed[0]) == 0);
    char tag;
    CHECK(read(ready[0], &tag, 1) == 1 && tag == 'R');
    CHECK(same_inode(mount_ns(), parent_ns) && scratch_is_shared());
    expect(TARGET "/parent", "inherited");
    absent(TARGET "/child");
    puts("CHARON_MNTNS_PARALLEL_VIEWS");
    CHECK(write(proceed[1], "P", 1) == 1 && close(proceed[1]) == 0);
    CHECK(read(ready[0], &tag, 1) == 1 && tag == 'U' && close(ready[0]) == 0);
    wait_success(child);
    CHECK(same_inode(mount_ns(), parent_ns) && scratch_is_shared());
    expect(TARGET "/parent", "inherited");
    absent(TARGET "/child");
    CHECK(umount("/scratch") == 0 && umount("/proc") == 0);
    puts("CHARON_MNTNS_RESTORED_AND_CLEAN");
    fflush(NULL);
    CHECK(reboot(RB_POWER_OFF) == 0);
    return 1;
}
