// SPDX-License-Identifier: GPL-2.0-only
/* A dedicated 4 KiB guest builds this device without Swap support. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <pthread.h>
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
#define DELTA SYS "charon_sddc_delta_fixture"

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

static int delta_stat(const char *phase, int enabled, int live)
{
	unsigned long zpool, ctx, readbuf, base, rec, tfm, encoder, sum;
	FILE *f = fopen(SYS "charon_sddc_delta_stat", "re");
	int n;

	if (!f)
		return -1;
	n = fscanf(f, "zsmalloc_backing_bytes=%lu delta_context_slab_bytes=%lu "
		   "delta_read_slab_bytes=%lu delta_base_slab_bytes=%lu "
		   "delta_record_slab_bytes=%lu delta_transform_slab_bytes=%lu "
		   "delta_encoder_pages_bytes=%lu delta_owned_lower_bound_bytes=%lu",
		   &zpool, &ctx, &readbuf, &base, &rec, &tfm, &encoder, &sum);
	fclose(f);
	if (n != 8 || zpool % PGSZ || sum != ctx + readbuf + base + rec + tfm + encoder)
		return -1;
	if ((enabled && (!ctx || readbuf != PGSZ || tfm || encoder || (live ? (!base || !rec) : (base || rec)))) ||
	    (!enabled && sum))
		return -1;
	printf("CHARON_DELTA_ACCOUNT phase=%s zpool=%lu context=%lu read=%lu base=%lu "
	       "record=%lu tfm=%lu encoder=%lu owned=%lu\n", phase, zpool, ctx,
	       readbuf, base, rec, tfm, encoder, sum);
	return 0;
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

static int write_slot(unsigned int slot, const unsigned char *data)
{
	int fd = block(), ret;

	if (fd < 0)
		return -1;
	ret = pwrite(fd, data, PGSZ, slot * PGSZ) != PGSZ;
	if (close(fd))
		return -1;
	return ret ? -1 : 0;
}

enum { WORKERS = 4, READS = 64, MUTATIONS = 16 };

struct reader {
	int start;
	unsigned int checked;
};

static void *read_target(void *arg)
{
	struct reader *r = arg;
	_Alignas(PGSZ) unsigned char page[PGSZ];
	char token;
	int fd;

	if (read(r->start, &token, 1) != 1)
		return NULL;
	fd = block();
	if (fd < 0)
		return NULL;
	for (; r->checked < READS; r->checked++) {
		if (pread(fd, page, sizeof(page), 2 * PGSZ) != sizeof(page) ||
		    memcmp(page, b, sizeof(page)))
			break;
	}
	if (close(fd))
		r->checked = 0;
	return NULL;
}

static int concurrent_readback(const unsigned char *replacement)
{
	struct reader args[WORKERS] = {0};
	pthread_t threads[WORKERS];
	int start[2], fd, ret = -1;
	char tokens[WORKERS] = {0};
	unsigned int i, started = 0, checked = 0;

	if (pipe2(start, O_CLOEXEC))
		return -1;
	fd = block();
	if (fd < 0)
		goto close_gate;
	for (; started < WORKERS; started++) {
		args[started].start = start[0];
		if (pthread_create(&threads[started], NULL, read_target, &args[started]))
			break;
	}
	if (started != WORKERS || write(start[1], tokens, sizeof(tokens)) != sizeof(tokens))
		goto close_gate;
	for (i = 0; i < MUTATIONS; i++) {
		if (pwrite(fd, replacement, PGSZ, PGSZ) != PGSZ || discard(fd, 1))
			goto close_gate;
	}
	ret = 0;
close_gate:
	if (close(start[1]))
		ret = -1;
	for (i = 0; i < started; i++) {
		if (pthread_join(threads[i], NULL))
			return -1;
		checked += args[i].checked;
	}
	if (close(start[0]))
		ret = -1;
	if (fd >= 0 && close(fd))
		ret = -1;
	if (ret || checked != WORKERS * READS)
		return -1;
	printf("CHARON_DELTA_CONCURRENT_READ_PASS readers=%u reads=%u base_mutations=%u\n",
	       WORKERS, checked, MUTATIONS);
	return 0;
}

static int install(int enabled)
{
	unsigned long orig, base, before, after;
	int fd, ret;

	if (write_slot(1, a) || mmstat(&orig, &base) || orig != PGSZ || !base ||
	    write_slot(2, b) || mmstat(&orig, &before) || orig != 2 * PGSZ ||
	    before <= base) {
		fputs("CHARON_DELTA_PHASE_FAIL ordinary_input\n", stderr);
		return -1;
	}
	ret = put(DELTA, "1\n");
	if (ret != (enabled ? 0 : EOPNOTSUPP)) {
		fprintf(stderr, "CHARON_DELTA_PHASE_FAIL publish errno=%d\n", ret);
		return -1;
	}
	if (mmstat(&orig, &after) || orig != 2 * PGSZ ||
	    after != (enabled ? base : before)) {
		fprintf(stderr, "CHARON_DELTA_PHASE_FAIL payload base=%lu before=%lu\n",
			base, before);
		return -1;
	}
	fd = block();
	if (fd < 0)
		return -1;
	ret = read_match(fd, 1, a) || read_match(fd, 2, b);
	if (close(fd) || ret) {
		fputs("CHARON_DELTA_PHASE_FAIL initial_readback\n", stderr);
		return -1;
	}
	printf("CHARON_DELTA_RECORD enabled=%d base=%lu before=%lu after=%lu exact=1\n",
	       enabled, base, before, after);
	return 0;
}

static int test(int enabled)
{
	unsigned long orig, compr, before;
	uint32_t state = 0x842fa1f1U;
	int fd, ret;
	unsigned int i;
	static unsigned char replacement[PGSZ] __attribute__((aligned(PGSZ)));

	for (i = 0; i < 1024; ++i) {
		state ^= state << 13;
		state ^= state >> 17;
		state ^= state << 5;
		a[i] = (unsigned char)state;
	}
	for (i = 1024; i < PGSZ; ++i)
		a[i] = a[i % 1024];
	memcpy(b, a, PGSZ);
	b[19] ^= 0x43;
	b[2300] ^= 0x19;
	b[3711] ^= 0x29;
	for (i = 0; i < PGSZ; ++i)
		replacement[i] = (unsigned char)(i % 61);

	if (fresh() || write_slot(1, a) || write_slot(2, a) ||
	    mmstat(&orig, &before) || orig != 2 * PGSZ || !before ||
	    put(DELTA, "1\n") != (enabled ? ENODATA : EOPNOTSUPP) ||
	    mmstat(&orig, &compr) || orig != 2 * PGSZ || compr != before ||
	    put(SYS "reset", "1\n") || fresh())
		return -1;
	puts("CHARON_DELTA_IDENTICAL_REFUSED");
	if (delta_stat("baseline", 0, 0) || install(enabled) ||
	    delta_stat("live", enabled, 1))
		return -1;
	if (concurrent_readback(replacement) || write_slot(1, replacement))
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	ret = read_match(fd, 1, replacement) || read_match(fd, 2, b) ||
	      discard(fd, 1) || read_match(fd, 2, b) || discard(fd, 2) ||
	      mmstat(&orig, &compr) || orig || compr;
	if (close(fd) || ret || delta_stat("released", enabled, 0))
		return -1;
	puts("CHARON_DELTA_BASE_OVERWRITE_DISCARD_PASS");
	if (put(SYS "reset", "1\n") || fresh() || install(enabled) ||
	    put(SYS "reset", "1\n") || fresh() ||
	    mmstat(&orig, &compr) || orig || compr || delta_stat("reset", 0, 0) ||
	    put(SYS "reset", "1\n"))
		return -1;
	puts("CHARON_DELTA_RESET_EMPTY");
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
	puts("CHARON_DELTA_GUEST_PASS");
	fflush(NULL);
	reboot(RB_POWER_OFF);
	return 1;
fail:
	fputs("CHARON_DELTA_GUEST_FAIL\n", stderr);
	fflush(NULL);
	reboot(RB_POWER_OFF);
	return 1;
}
