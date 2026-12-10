// SPDX-License-Identifier: GPL-2.0-only
/* A dedicated 4 KiB guest builds this device without Swap support. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <pthread.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <time.h>
#include <unistd.h>

#define PGSZ 4096U
#define DISK "/dev/zram1"
#define SYS "/sys/block/zram1/"
#define DELTA SYS "charon_sddc_delta_fixture"

static unsigned char a[PGSZ] __attribute__((aligned(PGSZ)));
static unsigned char b[PGSZ] __attribute__((aligned(PGSZ)));
static unsigned char got[PGSZ] __attribute__((aligned(PGSZ)));
static unsigned int read_lanes;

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

static int scoped_stat(const char *scope, const char *phase, int enabled, int live)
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
	if ((enabled && (!ctx || readbuf != PGSZ * read_lanes || tfm || encoder || (live ? (!base || !rec) : (base || rec)))) ||
	    (!enabled && sum))
		return -1;
	printf("%s phase=%s zpool=%lu context=%lu read=%lu base=%lu "
	       "record=%lu tfm=%lu encoder=%lu owned=%lu\n", scope, phase, zpool, ctx,
	       readbuf, base, rec, tfm, encoder, sum);
	return 0;
}

static int delta_stat(const char *phase, int enabled, int live)
{
	return scoped_stat("CHARON_DELTA_ACCOUNT", phase, enabled, live);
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

static void make_target(unsigned char *page, unsigned int i)
{
	memcpy(page, a, PGSZ);
	page[19] ^= i + 1;
	page[2200 + i] ^= 0x59;
	page[3711] ^= 0x73;
}

static int read_group(unsigned int count, int identical_last)
{
	_Alignas(PGSZ) unsigned char page[PGSZ];
	int fd = block(), ret = 0;
	unsigned int i;

	if (fd < 0)
		return -1;
	for (i = 0; i < count; i++) {
		if (identical_last && i + 1 == count)
			memcpy(page, a, PGSZ);
		else
			make_target(page, i);
		if (read_match(fd, i + 2, page)) {
			ret = -1;
			break;
		}
	}
	return close(fd) || ret ? -1 : 0;
}

enum { LATENCY_READS = 128, LATENCY_ROUNDS = 3 };

struct latency_reader {
	int start;
	unsigned int worker, count, checked;
	uint64_t samples[LATENCY_READS];
};

static uint64_t ns(struct timespec t)
{
	return (uint64_t)t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

static void *read_latency(void *arg)
{
	struct latency_reader *r = arg;
	_Alignas(PGSZ) unsigned char page[PGSZ], expected[PGSZ];
	char token;
	int fd = block();

	if (fd < 0)
		return NULL;
	if (read(r->start, &token, 1) != 1)
		goto close_fd;
	for (; r->checked < LATENCY_READS; r->checked++) {
		unsigned int i = (r->checked * WORKERS + r->worker) % r->count;
		struct timespec start, end;
		ssize_t n;

		make_target(expected, i);
		if (clock_gettime(CLOCK_MONOTONIC_RAW, &start))
			break;
		n = pread(fd, page, sizeof(page), (i + 2) * PGSZ);
		if (clock_gettime(CLOCK_MONOTONIC_RAW, &end) ||
		    ns(end) <= ns(start) || n != sizeof(page) ||
		    memcmp(page, expected, sizeof(page)))
			break;
		r->samples[r->checked] = ns(end) - ns(start);
	}
close_fd:
	if (close(fd))
		r->checked = 0;
	return NULL;
}

static int compare_ns(const void *a, const void *b)
{
	uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;

	return (x > y) - (x < y);
}

static int sample_group(unsigned int count, unsigned int round)
{
	struct latency_reader readers[WORKERS] = {0};
	uint64_t samples[WORKERS * LATENCY_READS];
	char tokens[WORKERS] = {0};
	unsigned int started = 0, i;
	pthread_t threads[WORKERS];
	int start[2], ret = -1;

	if (pipe2(start, O_CLOEXEC))
		return -1;
	for (; started < WORKERS; started++) {
		readers[started].start = start[0];
		readers[started].count = count;
		readers[started].worker = started;
		if (pthread_create(&threads[started], NULL, read_latency, &readers[started]))
			break;
	}
	if (started == WORKERS && write(start[1], tokens, sizeof(tokens)) == sizeof(tokens))
		ret = 0;
	if (close(start[1]))
		ret = -1;
	for (i = 0; i < started; i++) {
		if (pthread_join(threads[i], NULL))
			return -1;
		if (readers[i].checked != LATENCY_READS)
			ret = -1;
		memcpy(samples + i * LATENCY_READS, readers[i].samples,
		       sizeof(readers[i].samples));
	}
	if (close(start[0]) || ret)
		return -1;
	qsort(samples, WORKERS * LATENCY_READS, sizeof(samples[0]), compare_ns);
	printf("CHARON_MULTI_LATENCY n=%u round=%u samples=%u p50_ns=%" PRIu64
	       " p95_ns=%" PRIu64 " p99_ns=%" PRIu64 "\n", count, round,
	       WORKERS * LATENCY_READS,
	       samples[(WORKERS * LATENCY_READS * 50 + 99) / 100 - 1],
	       samples[(WORKERS * LATENCY_READS * 95 + 99) / 100 - 1],
	       samples[(WORKERS * LATENCY_READS * 99 + 99) / 100 - 1]);
	return 0;
}

static int multi(unsigned int count, int enabled)
{
	_Alignas(PGSZ) unsigned char page[PGSZ];
	char command[16], scope[64];
	unsigned long orig, base, before, after;
	unsigned int i;
	int fd, ret = 0;

	snprintf(command, sizeof(command), "%u\n", count);
	snprintf(scope, sizeof(scope), "CHARON_MULTI_ACCOUNT n=%u", count);
	if (fresh() || scoped_stat(scope, "baseline", 0, 0) ||
	    write_slot(1, a) || mmstat(&orig, &base) || orig != PGSZ || !base)
		return -1;
	for (i = 0; i < count; i++) {
		make_target(page, i);
		if (write_slot(i + 2, i + 1 == count ? a : page))
			return -1;
	}
	if (mmstat(&orig, &before) || orig != (count + 1) * PGSZ ||
	    put(DELTA, command) != (enabled ? ENODATA : EOPNOTSUPP) ||
	    mmstat(&orig, &after) || orig != (count + 1) * PGSZ ||
	    after != before || read_group(count, 1) ||
	    scoped_stat(scope, "rollback", 0, 0))
		return -1;
	printf("CHARON_MULTI_ROLLBACK n=%u exact=1\n", count);

	make_target(page, count - 1);
	if (write_slot(count + 1, page) ||
	    mmstat(&orig, &before) || orig != (count + 1) * PGSZ ||
	    put(DELTA, command) != (enabled ? 0 : EOPNOTSUPP) ||
	    mmstat(&orig, &after) || orig != (count + 1) * PGSZ ||
	    after != (enabled ? base : before) || before <= base ||
	    read_group(count, 0) || scoped_stat(scope, "live", enabled, 1))
		return -1;
	printf("CHARON_MULTI_RECORD n=%u enabled=%d base=%lu before=%lu after=%lu exact=1\n",
	       count, enabled, base, before, after);
	for (i = 1; i <= LATENCY_ROUNDS; i++)
		if (sample_group(count, i))
			return -1;

	fd = block();
	if (fd < 0)
		return -1;
	ret = discard(fd, 1);
	if (close(fd) || ret || read_group(count, 0))
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	/* Drop every other target first, then recheck the surviving peers. */
	for (i = 0; !ret && i < count; i += 2)
		ret = discard(fd, i + 2);
	for (i = 1; !ret && i < count; i += 2) {
		make_target(page, i);
		ret = read_match(fd, i + 2, page) || discard(fd, i + 2);
	}
	if (close(fd) || ret || mmstat(&orig, &after) || orig || after ||
	    scoped_stat(scope, "released", enabled, 0) ||
	    put(SYS "reset", "1\n") || fresh() ||
	    scoped_stat(scope, "reset", 0, 0) || put(SYS "reset", "1\n"))
		return -1;
	printf("CHARON_MULTI_LIFETIME n=%u exact=1\n", count);
	return 0;
}

enum lab_kind { LAB_EMPTY, LAB_SAME, LAB_HUGE, LAB_DENSE };

static int exceptional_stat(unsigned long stats[8])
{
	FILE *f = fopen(SYS "mm_stat", "re");
	int result;

	if (!f)
		return -1;
	result = fscanf(f, "%lu%lu%lu%lu%lu%lu%lu%lu",
			&stats[0], &stats[1], &stats[2], &stats[3], &stats[4],
			&stats[5], &stats[6], &stats[7]);
	return fclose(f) || result != 8 ? -1 : 0;
}

static int exceptional_group(enum lab_kind kind, int enabled)
{
	_Alignas(PGSZ) unsigned char last[PGSZ], page[PGSZ];
	static const char * const labels[] = {"EMPTY", "SAME", "HUGE", "DENSE"};
	unsigned long before[8], after[8];
	uint32_t rng = 0x2a74916dU;
	unsigned int i;
	int fd, ret = 0;

	if (fresh() || write_slot(1, a))
		return -1;
	for (i = 0; i < 7; i++) {
		make_target(page, i);
		if (write_slot(i + 2, page))
			return -1;
	}
	for (i = 0; i < PGSZ; ++i) {
		rng ^= rng << 13;
		rng ^= rng >> 17;
		rng ^= rng << 5;
		switch (kind) {
		case LAB_EMPTY: last[i] = 0; break;
		case LAB_SAME: last[i] = 0xa5; break;
		case LAB_HUGE: last[i] = rng; break;
		case LAB_DENSE: last[i] = a[i] ^ 0x5a; break;
		}
	}
	if ((kind != LAB_EMPTY && write_slot(9, last)) ||
	    exceptional_stat(before) ||
	    before[0] != (kind == LAB_EMPTY ? 8 : 9) * PGSZ ||
	    before[5] != (kind == LAB_SAME) || before[7] != (kind == LAB_HUGE) ||
	    put(DELTA, "8\n") != (!enabled || kind == LAB_DENSE ? EOPNOTSUPP : EINVAL) ||
	    exceptional_stat(after) || memcmp(before, after, sizeof(before)) ||
	    read_group(7, 0))
		return -1;
	fd = block();
	if (fd < 0)
		return -1;
	ret = read_match(fd, 1, a) || read_match(fd, 9, last);
	if (close(fd) || ret || scoped_stat("CHARON_EXCEPTION_ACCOUNT", labels[kind], 0, 0) ||
	    put(SYS "reset", "1\n"))
		return -1;
	printf("CHARON_EXCEPTION_PASS kind=%s enabled=%d exact=1 unchanged=1\n",
	       labels[kind], enabled);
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
	read_lanes = enabled ? 1 : 0;
	if (enabled && strstr(boot, " charon_sddc_dual_read_test=1 "))
		read_lanes++;
	printf("CHARON_DELTA_MODE lanes=%u\n", read_lanes);
	if (test(enabled) || multi(8, enabled) || multi(16, enabled) ||
	    multi(24, enabled) || multi(32, enabled) ||
	    exceptional_group(LAB_EMPTY, enabled) || exceptional_group(LAB_SAME, enabled) ||
	    exceptional_group(LAB_HUGE, enabled) || exceptional_group(LAB_DENSE, enabled))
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
