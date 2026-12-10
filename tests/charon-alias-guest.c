// SPDX-License-Identifier: GPL-2.0-only
/* A dedicated 4 KiB guest builds this device without Swap support. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <unistd.h>

#define PGSZ 4096U
#define DISK "/dev/zram1"
#define SYS "/sys/block/zram1/"
#define ALIAS SYS "charon_sddc_alias_fixture"

static unsigned char a[PGSZ] __attribute__((aligned(PGSZ)));
static unsigned char b[PGSZ] __attribute__((aligned(PGSZ)));
static unsigned char got[PGSZ] __attribute__((aligned(PGSZ)));

static int put(const char *path, const char *s)
{
	int fd = open(path, O_WRONLY | O_CLOEXEC), ret, err;
	ssize_t n;
	size_t len = strlen(s);

	if (fd < 0)
		return errno;
	n = write(fd, s, len);
	err = errno;
	ret = close(fd);
	if (n < 0)
		return err;
	return ret || (size_t)n != len ? EIO : 0;
}

static int mmstat(unsigned long *orig, unsigned long *compr)
{
	FILE *f = fopen(SYS "mm_stat", "re");
	int ok;

	if (!f)
		return -1;
	ok = fscanf(f, "%lu %lu", orig, compr) == 2;
	fclose(f);
	return ok ? 0 : -1;
}

static int fresh(void)
{
	unsigned long size;
	FILE *f = fopen(SYS "disksize", "re");
	int valid;

	if (!f)
		return -1;
	valid = fscanf(f, "%lu", &size) == 1 && size == 0;
	fclose(f);
	return valid && !put(SYS "charon_sddc_shadow", "1\n") &&
	       !put(SYS "disksize", "16777216\n") ? 0 : -1;
}

static int block(void)
{
	return open(DISK, O_RDWR | O_DIRECT | O_CLOEXEC);
}

static int read_match(int fd, unsigned int slot, const unsigned char *want)
{
	return pread(fd, got, sizeof(got), slot * PGSZ) == sizeof(got) &&
	       memcmp(got, want, sizeof(got)) == 0 ? 0 : -1;
}

static int discard(int fd, unsigned int slot)
{
	uint64_t range[2] = { slot * PGSZ, PGSZ };

	return ioctl(fd, BLKDISCARD, range);
}

static int write_pair(int equal)
{
	int fd = block(), ret;

	if (fd < 0)
		return -1;
	ret = pwrite(fd, a, sizeof(a), PGSZ) != sizeof(a) ||
	      pwrite(fd, equal ? a : b, sizeof(a), PGSZ * 2) != sizeof(a);
	if (close(fd))
		return -1;
	return ret ? -1 : 0;
}

static int pair_and_check(int enabled, unsigned long *unique)
{
	unsigned long before, after, orig;
	int fd, ret = -1;

	if (write_pair(1) || mmstat(&orig, &before) || orig != 2 * PGSZ ||
	    !before || before >= 2 * PGSZ)
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	int busy = put(ALIAS, "1\n");

	if (close(fd) || busy != (enabled ? EBUSY : EOPNOTSUPP))
		return -1;
	if (put(ALIAS, "1\n") != (enabled ? 0 : EOPNOTSUPP) ||
	    mmstat(&orig, &after) || orig != 2 * PGSZ ||
	    after != (enabled ? before / 2 : before) || (enabled && (before & 1)))
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	if (!read_match(fd, 1, a) && !read_match(fd, 2, a))
		ret = 0;
	if (close(fd))
		ret = -1;
	*unique = after;
	printf("CHARON_ALIAS_PAIR enabled=%d before=%lu after=%lu\n", enabled, before, after);
	return ret;
}

static int test(int enabled)
{
	unsigned long orig, compr, before, unique;
	unsigned int i;
	int fd, ret;

	for (i = 0; i < PGSZ; ++i) {
		a[i] = (unsigned char)(i % 37);
		b[i] = (unsigned char)(3 + (i % 23));
	}
	if (fresh() || write_pair(0) || mmstat(&orig, &before) || orig != 2 * PGSZ ||
	    !before || put(ALIAS, "1\n") != (enabled ? ENODATA : EOPNOTSUPP) ||
	    mmstat(&orig, &compr) || orig != 2 * PGSZ || compr != before)
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	ret = read_match(fd, 1, a) || read_match(fd, 2, b);
	if (close(fd) || ret)
		return -1;
	puts("CHARON_ALIAS_MISMATCH_PRESERVED");
	if (pair_and_check(enabled, &unique))
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	ret = pwrite(fd, b, sizeof(b), PGSZ) != sizeof(b) ||
	      read_match(fd, 1, b) || read_match(fd, 2, a) ||
	      discard(fd, 1) || mmstat(&orig, &compr) ||
	      orig != PGSZ || compr != (enabled ? unique : unique / 2) ||
	      read_match(fd, 2, a) || discard(fd, 2) ||
	      mmstat(&orig, &compr) || orig || compr;
	if (close(fd) || ret)
		return -1;
	puts("CHARON_ALIAS_OVERWRITE_PEER_PRESERVED");
	if (pair_and_check(enabled, &unique))
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	ret = discard(fd, 2) || mmstat(&orig, &compr) ||
	      orig != PGSZ || compr != (enabled ? unique : unique / 2) ||
	      read_match(fd, 1, a) || discard(fd, 1) ||
	      mmstat(&orig, &compr) || orig || compr;
	if (close(fd) || ret)
		return -1;
	puts("CHARON_ALIAS_REVERSE_RELEASE");
	if (pair_and_check(enabled, &unique) || put(SYS "reset", "1\n") ||
	    fresh() || mmstat(&orig, &compr) || orig || compr ||
	    put(SYS "reset", "1\n"))
		return -1;
	puts("CHARON_ALIAS_RESET_EMPTY");
	return 0;
}

int main(void)
{
	char boot[2048];
	FILE *f;
	int con, enabled;

	if (getpid() != 1)
		return 77;
	if (mount("proc", "/proc", "proc", 0, NULL) ||
	    mount("sysfs", "/sys", "sysfs", 0, NULL) ||
	    mount("devtmpfs", "/dev", "devtmpfs", 0, NULL))
		goto fail;
	con = open("/dev/console", O_RDWR | O_CLOEXEC);
	if (con < 0)
		goto fail;
	for (int fd = 0; fd < 3; ++fd) {
		if (con != fd && dup2(con, fd) < 0)
			goto fail;
	}
	if (con > 2)
		close(con);
	f = fopen("/proc/cmdline", "re");
	if (!f)
		goto fail;
	if (!fgets(boot, sizeof(boot), f)) {
		fclose(f);
		goto fail;
	}
	fclose(f);
	enabled = strstr(boot, " charon_sddc_alias_test=1 ") != NULL;
	if (test(enabled))
		goto fail;
	puts("CHARON_ALIAS_GUEST_PASS");
	fflush(NULL);
	reboot(RB_POWER_OFF);
	return 1;
fail:
	fputs("CHARON_ALIAS_GUEST_FAIL\n", stderr);
	fflush(NULL);
	reboot(RB_POWER_OFF);
	return 1;
}
