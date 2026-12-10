// SPDX-License-Identifier: GPL-2.0-only
/* PID 1 fixture for an isolated ARM64 guest. Use only its fresh zram0. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/swap.h>
#include <unistd.h>

#define PAGE 4096U
#define DEVICE_PAGES 4096U
#define MAP_PAGES 256U
#define MAP_BYTES (PAGE * MAP_PAGES)
#define CGROUP "/sys/fs/cgroup"
#define GROUP CGROUP "/m02"
#define CPU1 "/sys/devices/system/cpu/cpu1/online"
#define TRACE "/sys/kernel/tracing/"
#define QUEUE "events/workqueue/workqueue_queue_work/"
#define EXEC_END "events/workqueue/workqueue_execute_end/"

static int put(const char *path, const char *s)
{
	size_t len = strlen(s);
	int fd = open(path, O_WRONLY | O_CLOEXEC);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = write(fd, s, len);
	if (close(fd))
		return -1;
	return n == (ssize_t)len ? 0 : -1;
}

static int swap_used(int active, unsigned long *used)
{
	FILE *f = fopen("/proc/swaps", "re");
	char name[128], type[32], line[256];
	unsigned long size;
	int prio, ret = -1;

	if (!f)
		return -1;
	if (!fgets(line, sizeof(line), f))
		goto out;
	if (!active) {
		ret = !fgets(line, sizeof(line), f) && feof(f) ? 0 : -1;
		goto out;
	}
	if (!fgets(line, sizeof(line), f) ||
	    sscanf(line, "%127s %31s %lu %lu %d", name, type, &size, used, &prio) != 5 ||
	    strcmp(name, "/dev/zram0") || *used > size ||
	    fgets(line, sizeof(line), f) || !feof(f))
		goto out;
	ret = 0;
out:
	fclose(f);
	return ret;
}

static int zero_size(void)
{
	FILE *f = fopen("/sys/block/zram0/disksize", "re");
	unsigned long size;
	int ret;

	if (!f)
		return -1;
	ret = fscanf(f, "%lu", &size) == 1 && !size ? 0 : -1;
	fclose(f);
	return ret;
}

static int scoped_reclaim(void)
{
	static const char target[] = "1048576\n";
	int fd = open(GROUP "/memory.reclaim", O_WRONLY | O_CLOEXEC);
	ssize_t n;
	int err;

	if (fd < 0)
		return -1;
	n = write(fd, target, sizeof(target) - 1);
	err = errno;
	if (close(fd))
		return -1;
	/* EAGAIN is a partial reclaim, not success for the residency gate. */
	if (n == sizeof(target) - 1 || (n < 0 && err == EAGAIN))
		return 0;
	errno = err;
	return -1;
}

static int read_sectors(unsigned long *sectors)
{
	FILE *f = fopen("/sys/block/zram0/stat", "re");
	unsigned long ios, merged;
	int ret;

	if (!f)
		return -1;
	ret = fscanf(f, "%lu %lu %lu", &ios, &merged, sectors) == 3 ? 0 : -1;
	fclose(f);
	return ret;
}

static unsigned char pattern(size_t i, unsigned int seed)
{
	return (unsigned char)((i % 61) + ((i / PAGE) * 23) + (seed * 17));
}

static int pageout(unsigned char *map, unsigned int *nonresident)
{
	unsigned char residency[MAP_PAGES];
	unsigned long used;
	unsigned int n = 0, i, tries;

	for (tries = 0; tries < 30; ++tries) {
		if (madvise(map, MAP_BYTES, MADV_PAGEOUT) ||
		    mincore(map, MAP_BYTES, residency) || swap_used(1, &used))
			return -1;
		n = 0;
		for (i = 0; i < MAP_PAGES; ++i)
			n += !(residency[i] & 1);
		if (n >= 32 && used >= 128) {
			*nonresident = n;
			return 0;
		}
		if (tries % 4 == 3 && scoped_reclaim()) {
			perror("CHARON_M02_SCOPED_RECLAIM_FAIL");
			return -1;
		}
		usleep(20000);
	}
	fprintf(stderr, "CHARON_M02_PAGEOUT_STALL resident=%u swap_kib=%lu\n",
		MAP_PAGES - n, used);
	return -1;
}

static int cycle(unsigned int index)
{
	unsigned char header[PAGE] = { 0 }, *map = MAP_FAILED;
	uint32_t version = 1, last_page = DEVICE_PAGES - 1;
	unsigned int before_fault, before_off;
	unsigned long used, reads_before, reads_after;
	const char *stage = "open_zram";
	int fd, active = 0, ret = -1;
	size_t i;
	ssize_t n;

	if (swap_used(0, &used) || zero_size() ||
	    put("/sys/block/zram0/disksize", "16777216\n"))
		return -1;
	fd = open("/dev/zram0", O_RDWR | O_CLOEXEC);
	if (fd < 0)
		goto out;
	memcpy(header + 1024, &version, sizeof(version));
	memcpy(header + 1028, &last_page, sizeof(last_page));
	memcpy(header + PAGE - 10, "SWAPSPACE2", 10);
	n = pwrite(fd, header, sizeof(header), 0);
	if (close(fd) || n != sizeof(header) || swapon("/dev/zram0", 0))
		goto out;
	active = 1;
	stage = "swap_was_not_empty";
	if (swap_used(1, &used) || used)
		goto out;

	stage = "allocate";
	map = mmap(NULL, MAP_BYTES, PROT_READ | PROT_WRITE,
		   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	if (map == MAP_FAILED || madvise(map, MAP_BYTES, MADV_NOHUGEPAGE))
		goto out;
	for (i = 0; i < MAP_BYTES; ++i)
		map[i] = pattern(i, index);
	stage = "pageout_before_fault";
	if (pageout(map, &before_fault) || read_sectors(&reads_before))
		goto out;
	stage = "fault_readback";
	for (i = 0; i < MAP_BYTES; ++i) {
		if (map[i] != pattern(i, index)) {
			fprintf(stderr, "CHARON_M02_MISMATCH fault offset=%zu\n", i);
			goto out;
		}
		map[i] = pattern(i, index + 3);
	}
	stage = "fault_did_not_read_zram";
	if (read_sectors(&reads_after) || reads_after <= reads_before)
		goto out;
	stage = "pageout_before_swapoff";
	if (pageout(map, &before_off))
		goto out;
	stage = "swapoff";
	if (swapoff("/dev/zram0"))
		goto out;
	active = 0;
	stage = "swapoff_readback";
	if (swap_used(0, &used))
		goto out;
	for (i = 0; i < MAP_BYTES; ++i) {
		if (map[i] != pattern(i, index + 3)) {
			fprintf(stderr, "CHARON_M02_MISMATCH swapoff offset=%zu\n", i);
			goto out;
		}
	}
	printf("CHARON_M02_SWAP_PASS cycle=%u fault_pages=%u swapoff_pages=%u exact=1 read_sectors=%lu\n",
	       index, before_fault, before_off, reads_after - reads_before);
	ret = 0;
out:
	if (ret)
		fprintf(stderr, "CHARON_M02_CYCLE_FAIL cycle=%u stage=%s\n", index, stage);
	if (map != MAP_FAILED && munmap(map, MAP_BYTES))
		ret = -1;
	if (active && swapoff("/dev/zram0"))
		return -1;
	if (put("/sys/block/zram0/reset", "1\n"))
		ret = -1;
	return ret;
}

static int trace_evidence(int enabled, const char *phase)
{
	unsigned long lane[2] = { 0 }, done = 0;
	size_t cap = 0, total = 0;
	char *line = NULL;
	ssize_t n;
	FILE *f;

	if (put(TRACE "tracing_on", "0\n"))
		return -1;
	f = fopen(TRACE "trace", "re");
	if (!f)
		return -1;
	while ((n = getline(&line, &cap, f)) >= 0) {
		total += n;
		if (total > 64U * 1024 * 1024)
			break;
		if (strstr(line, "workqueue_queue_work:") &&
		    strstr(line, "function=charon_compress_run")) {
			if (strstr(line, "workqueue=charon-compress/0 "))
				++lane[0];
			if (strstr(line, "workqueue=charon-compress/1 "))
				++lane[1];
		}
		if (strstr(line, "workqueue_execute_end:") &&
		    strstr(line, "charon_compress_run"))
			++done;
	}
	free(line);
	int eof = feof(f);

	fclose(f);
	printf("CHARON_M02_TRACE_COUNTS enabled=%d lane0=%lu lane1=%lu completed=%lu\n",
	       enabled, lane[0], lane[1], done);
	if (!eof || (enabled && (!lane[0] || !lane[1] || done != lane[0] + lane[1])) ||
	    (!enabled && (lane[0] || lane[1] || done)))
		return -1;
	printf("CHARON_M02_TRACE_PASS phase=%s enabled=%d lane0=%lu lane1=%lu completed=%lu\n",
	       phase, enabled, lane[0], lane[1], done);
	return 0;
}

static int trace_restart(void)
{
	int fd = open(TRACE "trace", O_WRONLY | O_TRUNC | O_CLOEXEC);

	if (fd < 0 || close(fd))
		return -1;
	return put(TRACE "tracing_on", "1\n");
}

static int cpu1_state(char expected)
{
	char text[3];
	int fd = open(CPU1, O_RDONLY | O_CLOEXEC);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = read(fd, text, sizeof(text));
	if (close(fd))
		return -1;
	return n == 2 && text[0] == expected && text[1] == '\n' ? 0 : -1;
}

static int hotplug_cycles(void)
{
	int offline, restored;

	if (cpu1_state('1') || put(CPU1, "0\n"))
		return -1;
	offline = cpu1_state('0') || trace_restart() || cycle(3) ||
		  cpu1_state('0') || trace_evidence(1, "cpu1_offline");

	/* Restore the disposable guest's CPU even if an offline check fails. */
	restored = put(CPU1, "1\n") || cpu1_state('1');
	if (offline || restored)
		return -1;
	if (trace_restart() || cycle(4) || cpu1_state('1') ||
	    trace_evidence(1, "cpu1_restored"))
		return -1;
	puts("CHARON_M02_HOTPLUG_PASS offline_cycle=3 restored_cycle=4");
	return 0;
}

int main(void)
{
	char boot[4096];
	FILE *cmdline;
	int enabled, con;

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
	cmdline = fopen("/proc/cmdline", "re");
	if (!cmdline)
		goto fail;
	if (!fgets(boot, sizeof(boot), cmdline)) {
		fclose(cmdline);
		goto fail;
	}
	fclose(cmdline);
	enabled = strstr(boot, " charon.kcompressd_fixture=1 ") != NULL;
	if (mount("cgroup2", CGROUP, "cgroup2", 0, NULL) ||
	    put(CGROUP "/cgroup.subtree_control", "+memory\n") ||
	    mkdir(GROUP, 0700) || put(GROUP "/cgroup.procs", "1\n") ||
	    mount("tracefs", "/sys/kernel/tracing", "tracefs", 0, NULL) ||
	    put(TRACE "tracing_on", "0\n") ||
	    put(TRACE "buffer_size_kb", "2048\n") ||
	    put(TRACE QUEUE "filter",
		"workqueue == \"charon-compress/0\" || workqueue == \"charon-compress/1\"\n") ||
	    put(TRACE QUEUE "enable", "1\n") ||
	    put(TRACE EXEC_END "enable", "1\n") ||
	    put(TRACE "tracing_on", "1\n") ||
	    cycle(1) || cycle(2) || trace_evidence(enabled, "start") ||
	    (enabled && hotplug_cycles()) ||
	    put(CGROUP "/cgroup.procs", "1\n") || rmdir(GROUP))
		goto fail;
	puts("CHARON_M02_GUEST_PASS");
	fflush(NULL);
	reboot(RB_POWER_OFF);
	return 1;
fail:
	perror("CHARON_M02_GUEST_FAIL");
	fflush(NULL);
	reboot(RB_POWER_OFF);
	return 1;
}
