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
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

#define PAGE 4096U
#define DEVICE_PAGES 4096U
#define MAP_PAGES 256U
#define MAP_BYTES (PAGE * MAP_PAGES)
#define CGROUP "/sys/fs/cgroup"
#define GROUP CGROUP "/m02"
#define TRACE "/sys/kernel/tracing/"
#define QUEUE "events/workqueue/workqueue_queue_work/"
#define FULL "events/charon_kcompressd/charon_kcompressd_sync_fallback/"
#define EXEC_END "events/workqueue/workqueue_execute_end/"
#define EXEC_START "events/workqueue/workqueue_execute_start/"
#define ENTER "events/raw_syscalls/sys_enter/"
#define EXIT "events/raw_syscalls/sys_exit/"
#define CPU_ENTER "events/cpuhp/cpuhp_enter/"
#define CPU_MULTI_ENTER "events/cpuhp/cpuhp_multi_enter/"
#define CPU_EXIT "events/cpuhp/cpuhp_exit/"
#define CPU_ONLINE "/sys/devices/system/cpu/cpu1/online"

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

static int start_swap(void)
{
	unsigned char header[PAGE] = { 0 };
	uint32_t version = 1, last_page = DEVICE_PAGES - 1;
	unsigned long used;
	int fd;
	ssize_t n;

	if (swap_used(0, &used) || zero_size() ||
	    put("/sys/block/zram0/disksize", "16777216\n"))
		return -1;
	fd = open("/dev/zram0", O_RDWR | O_CLOEXEC);
	if (fd < 0)
		return -1;
	memcpy(header + 1024, &version, sizeof(version));
	memcpy(header + 1028, &last_page, sizeof(last_page));
	memcpy(header + PAGE - 10, "SWAPSPACE2", 10);
	n = pwrite(fd, header, sizeof(header), 0);
	if (close(fd) || n != sizeof(header) || swapon("/dev/zram0", 0))
		return -1;
	return 0;
}

static int cycle(unsigned int index)
{
	unsigned char *map = MAP_FAILED;
	unsigned int before_fault, before_off;
	unsigned long used, reads_before, reads_after;
	const char *stage = "start_swap";
	int active = 0, ret = -1;
	size_t i;

	if (start_swap())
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

static int trace_evidence(int enabled, const char *phase,
			  unsigned long expected_writes, int require_full)
{
	unsigned long lane[2] = { 0 }, done = 0, full = 0, bad = 0;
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
		if (strstr(line, "charon_kcompressd_sync_fallback:")) {
			int error;
			const char *field = strstr(line, "error=");

			++full;
			if (!field || sscanf(field, "error=%d", &error) != 1 || error)
				++bad;
		}
	}
	free(line);
	int eof = feof(f);

	fclose(f);
	printf("CHARON_M02_TRACE_COUNTS enabled=%d lane0=%lu lane1=%lu completed=%lu\n",
	       enabled, lane[0], lane[1], done);
	if (!eof || bad ||
	    (enabled && (!lane[0] || !lane[1] || done != lane[0] + lane[1])) ||
	    (!enabled && (lane[0] || lane[1] || done || full)))
		return -1;
	if (expected_writes) {
		printf("CHARON_M02_PRESSURE_COUNTS writes=%lu async=%lu sync_full=%lu\n",
		       expected_writes, done, full);
		if ((require_full && !full) || done + full != expected_writes)
			return -1;
	}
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

static int pressure_worker(unsigned int seed)
{
	unsigned char *map;
	unsigned int nonresident;
	size_t i;
	int ret = -1;

	map = mmap(NULL, MAP_BYTES, PROT_READ | PROT_WRITE,
		   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	if (map == MAP_FAILED)
		return -1;
	if (madvise(map, MAP_BYTES, MADV_NOHUGEPAGE))
		goto out;
	for (i = 0; i < MAP_BYTES; ++i)
		map[i] = pattern(i, seed);
	if (pageout(map, &nonresident))
		goto out;
	for (i = 0; i < MAP_BYTES; ++i) {
		if (map[i] != pattern(i, seed))
			goto out;
	}
	ret = 0;
out:
	if (munmap(map, MAP_BYTES))
		ret = -1;
	return ret;
}

static int pressure_stats(unsigned long *pswpout, unsigned long *sectors)
{
	char key[64];
	unsigned long value, fields[7];
	FILE *f = fopen("/proc/vmstat", "re");
	int i, got = 0;

	if (!f)
		return -1;
	while (fscanf(f, "%63s %lu", key, &value) == 2) {
		if (!strcmp(key, "pswpout")) {
			*pswpout = value;
			got = 1;
			break;
		}
	}
	fclose(f);
	if (!got)
		return -1;
	f = fopen("/sys/block/zram0/stat", "re");
	if (!f)
		return -1;
	for (i = 0; i < 7; ++i) {
		if (fscanf(f, "%lu", &fields[i]) != 1)
			break;
	}
	fclose(f);
	if (i != 7)
		return -1;
	*sectors = fields[6];
	return 0;
}

static int pressure_cycle(int require_full)
{
	enum { PROCESSES = 8 };
	unsigned long before_vm, after_vm, before_dev, after_dev;
	pid_t pid[PROCESSES];
	int syncfd[2], i, launched = 0, active = 0, ret = -1;
	const char release[PROCESSES] = { 0 };

	if (start_swap())
		goto out;
	active = 1;
	if (pressure_stats(&before_vm, &before_dev) || trace_restart() ||
	    pipe2(syncfd, O_CLOEXEC))
		goto out;
	for (i = 0; i < PROCESSES; ++i) {
		pid[i] = fork();
		if (!pid[i]) {
			char ch;

			close(syncfd[1]);
			if (read(syncfd[0], &ch, 1) != 1)
				_exit(2);
			close(syncfd[0]);
			_exit(pressure_worker(i + 1) ? 1 : 0);
		}
		if (pid[i] < 0)
			break;
		++launched;
	}
	close(syncfd[0]);
	int failed = launched != PROCESSES ||
		     write(syncfd[1], release, sizeof(release)) != sizeof(release);

	close(syncfd[1]);
	for (i = 0; i < launched; ++i) {
		int status;

		if (waitpid(pid[i], &status, 0) != pid[i] ||
		    !WIFEXITED(status) || WEXITSTATUS(status))
			failed = 1;
	}
	if (failed || swapoff("/dev/zram0"))
		goto out;
	active = 0;
	if (pressure_stats(&after_vm, &after_dev) || after_vm <= before_vm ||
	    after_dev <= before_dev ||
	    after_dev - before_dev != (after_vm - before_vm) * (PAGE / 512) ||
	    trace_evidence(1, "pressure", after_vm - before_vm, require_full))
		goto out;
	printf("CHARON_M02_PRESSURE_PASS workers=%u pages=%lu sectors=%lu exact=1\n",
	       PROCESSES, after_vm - before_vm, after_dev - before_dev);
	ret = 0;
out:
	if (active && swapoff("/dev/zram0"))
		return -1;
	if (put("/sys/block/zram0/reset", "1\n"))
		ret = -1;
	return ret;
}

enum { RACE_CHILDREN = 8 };

static int count_overlap(int hotplug, unsigned int *overlap)
{
	char *line = NULL;
	size_t cap = 0, bytes = 0;
	ssize_t n;
	FILE *file;
	unsigned int entered = 0, exited = 0, depth = 0, busy = 0, jobs = 0;
	unsigned long retained, written;
	int ret = -1, complete_buffer = 0;

	*overlap = 0;
	if (put(TRACE "tracing_on", "0\n"))
		return -1;
	file = fopen(TRACE "trace", "re");
	if (!file)
		return -1;
	while ((n = getline(&line, &cap, file)) >= 0) {
		bytes += n;
		if (bytes > 64U * 1024 * 1024)
			goto out;
		if (sscanf(line, "# entries-in-buffer/entries-written: %lu/%lu",
			   &retained, &written) == 2)
			complete_buffer = retained == written && written > 0;
		if ((!hotplug && strstr(line, "sys_enter:")) ||
		    (hotplug && (strstr(line, "cpuhp_enter:") ||
				 strstr(line, "cpuhp_multi_enter:")))) {
			if (!hotplug && (entered || exited))
				goto out;
			if (!depth)
				*overlap += busy;
			depth++;
			entered++;
		} else if ((!hotplug && strstr(line, "sys_exit:")) ||
			   (hotplug && strstr(line, "cpuhp_exit:"))) {
			const char *ret_text = strstr(line, "ret: ");
			int cb;
			if (!depth ||
			    (hotplug && (!ret_text || sscanf(ret_text, "ret: %d", &cb) != 1 || cb)))
				goto out;
			depth--;
			exited++;
		} else if (strstr(line, "charon_compress_run")) {
			if (strstr(line, "workqueue_execute_start:")) {
				busy++;
				jobs++;
				if (depth)
					(*overlap)++;
			} else if (strstr(line, "workqueue_execute_end:")) {
				if (!busy)
					goto out;
				busy--;
			}
		}
	}
	if (feof(file) && complete_buffer && entered && entered == exited &&
	    !depth && !busy && jobs && *overlap)
		ret = 0;
out:
	printf("CHARON_M02_%s_TRACE enter=%u exit=%u jobs=%u busy_end=%u overlap=%u\n",
	       hotplug ? "HOTPLUG" : "RACE", entered, exited, jobs, busy, *overlap);
	free(line);
	fclose(file);
	return ret;
}

static int race_child(unsigned int seed, int ready, int start, int finish)
{
	unsigned char *map;
	size_t i;
	char token = 0;
	int ret = -1;

	map = mmap(NULL, MAP_BYTES, PROT_READ | PROT_WRITE,
		   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	if (map == MAP_FAILED)
		return -1;
	if (madvise(map, MAP_BYTES, MADV_NOHUGEPAGE))
		goto out;
	for (i = 0; i < MAP_BYTES; ++i)
		map[i] = pattern(i, seed);
	if (write(ready, &token, 1) != 1 || close(ready))
		goto out;
	if (read(start, &token, 1) != 1 || madvise(map, MAP_BYTES, MADV_PAGEOUT) ||
	    read(finish, &token, 1) != 1)
		goto out;
	for (i = 0; i < MAP_BYTES; ++i)
		if (map[i] != pattern(i, seed))
			goto out;
	ret = 0;
out:
	if (munmap(map, MAP_BYTES))
		ret = -1;
	return ret;
}

static int cpu1_is(int expected)
{
	FILE *f = fopen(CPU_ONLINE, "re");
	int value, ok;

	if (!f)
		return -1;
	ok = fscanf(f, "%d", &value) == 1 && value == expected;
	return !fclose(f) && ok ? 0 : -1;
}

static int transition_race(int hotplug)
{
	int pipes[3][2], active = 0, ret = -1, child_clean = 1, cpu_down = 0;
	pid_t pids[RACE_CHILDREN];
	unsigned int opened = 0, launched = 0, i, overlap = 0;
	unsigned long pswp, start_vm, start_dev, sectors, used;
	const char tokens[RACE_CHILDREN] = {0};
	char filter[96], ready;

	snprintf(filter, sizeof(filter), "common_pid == 1 && id == %ld\n", (long)SYS_swapoff);
	if (put(TRACE "tracing_on", "0\n") || put(TRACE "trace_clock", "mono\n") ||
	    put(TRACE "buffer_size_kb", "8192\n") ||
	    put(TRACE EXEC_START "enable", "1\n"))
		goto out;
	if (hotplug) {
		if (cpu1_is(1) ||
		    put(TRACE CPU_ENTER "filter", "cpu == 1\n") ||
		    put(TRACE CPU_MULTI_ENTER "filter", "cpu == 1\n") ||
		    put(TRACE CPU_EXIT "filter", "cpu == 1\n") ||
		    put(TRACE CPU_ENTER "enable", "1\n") ||
		    put(TRACE CPU_MULTI_ENTER "enable", "1\n") ||
		    put(TRACE CPU_EXIT "enable", "1\n"))
			goto out;
	} else if (put(TRACE ENTER "filter", filter) || put(TRACE EXIT "filter", filter) ||
		   put(TRACE ENTER "enable", "1\n") || put(TRACE EXIT "enable", "1\n"))
		goto out;
	if (start_swap())
		goto out;
	active = 1;
	if (pressure_stats(&start_vm, &start_dev))
		goto out;
	for (; opened < 3; opened++)
		if (pipe2(pipes[opened], O_CLOEXEC))
			goto out;
	for (; launched < RACE_CHILDREN; launched++) {
		pids[launched] = fork();
		if (!pids[launched]) {
			close(pipes[0][0]); close(pipes[1][1]); close(pipes[2][1]);
			_exit(race_child(launched + 30, pipes[0][1], pipes[1][0], pipes[2][0])
			      ? 1 : 0);
		}
		if (pids[launched] < 0)
			goto out;
	}
	close(pipes[0][1]); pipes[0][1] = -1;
	close(pipes[1][0]); pipes[1][0] = -1;
	close(pipes[2][0]); pipes[2][0] = -1;
	/* Wait until every child has dirtied its private anonymous mapping. */
	for (i = 0; i < RACE_CHILDREN; i++)
		if (read(pipes[0][0], &ready, 1) != 1)
			goto out;
	if (trace_restart() || write(pipes[1][1], tokens, sizeof(tokens)) != sizeof(tokens))
		goto out;
	/* Observe actual device progress, not merely a user-space start signal. */
	for (i = 0; i < 256; i++) {
		if (pressure_stats(&pswp, &sectors))
			goto out;
		if (sectors > start_dev && pswp > start_vm)
			break;
		usleep(100);
	}
	if (i == 256)
		goto out;
	if (hotplug) {
		if (put(CPU_ONLINE, "0\n"))
			goto out;
		cpu_down = 1;
		if (cpu1_is(0))
			goto out;
	}
	if (swapoff("/dev/zram0"))
		goto out;
	active = 0;
	if (swap_used(0, &used) ||
	    write(pipes[2][1], tokens, sizeof(tokens)) != sizeof(tokens))
		goto out;
	ret = 0;
out:
	/* Close all gates before joining so error paths cannot strand workers. */
	for (i = 0; i < opened; i++) {
		if (pipes[i][0] >= 0)
			close(pipes[i][0]);
		if (pipes[i][1] >= 0)
			close(pipes[i][1]);
	}
	for (i = 0; i < launched; i++) {
		int status;

		if (waitpid(pids[i], &status, 0) != pids[i] ||
		    !WIFEXITED(status) || WEXITSTATUS(status))
			child_clean = 0;
	}
	if (!ret) {
		/* The final workqueue return can trail BIO completion; keep its trace. */
		usleep(10000);
		if (!child_clean || count_overlap(hotplug, &overlap))
			ret = -1;
	}
	if (active && swapoff("/dev/zram0"))
		ret = -1;
	if (cpu_down && (put(CPU_ONLINE, "1\n") || cpu1_is(1)))
		ret = -1;
	if (put("/sys/block/zram0/reset", "1\n"))
		return -1;
	if (!ret)
		printf("CHARON_M02_%s_PASS workers=%u pages=%u overlap=%u exact=1\n",
		       hotplug ? "HOTPLUG_INFLIGHT" : "INFLIGHT",
		       RACE_CHILDREN, RACE_CHILDREN * MAP_PAGES, overlap);
	return ret;
}

int main(void)
{
	char boot[4096];
	FILE *cmdline;
	int enabled, con, require_full;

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
	require_full = strstr(boot, " charon_pressure_full=1 ") != NULL;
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
	    put(TRACE FULL "enable", "1\n") ||
	    put(TRACE "tracing_on", "1\n") ||
	    cycle(1) || cycle(2) || trace_evidence(enabled, "start", 0, 0) ||
	    (enabled && (pressure_cycle(require_full) || transition_race(1))) ||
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
