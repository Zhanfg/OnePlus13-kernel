// SPDX-License-Identifier: GPL-2.0-only
/* Disposable guest only: create fresh namespaces, never use host IPC objects. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/ipc.h>
#include <sys/sem.h>
#include <sys/shm.h>
#include <unistd.h>

union semun_local {
	int val;
	struct semid_ds *buf;
	unsigned short *array;
};

static int failure(const char *step)
{
	fprintf(stderr, "FAIL: IPC namespace %s (errno=%d)\n", step, errno);
	return 1;
}

static int one_cycle(void)
{
	struct sembuf undo = {0, -1, SEM_UNDO | IPC_NOWAIT};
	union semun_local initial = {.val = 1};
	struct shmid_ds info;
	unsigned char *mem;
	int origin, sem, shm, ns_b_sem, ns_b_shm;

	/* First enter A before creating any object. */
	if (unshare(CLONE_NEWIPC) < 0)
		return failure("create A");
	origin = open("/proc/self/ns/ipc", O_RDONLY | O_CLOEXEC);
	if (origin < 0)
		return failure("open A namespace descriptor");
	sem = semget(IPC_PRIVATE, 1, IPC_CREAT | 0600);
	shm = shmget(IPC_PRIVATE, 4096, IPC_CREAT | 0600);
	if (sem < 0 || shm < 0 || semctl(sem, 0, SETVAL, initial) < 0 ||
	    semop(sem, &undo, 1) < 0 || semctl(sem, 0, GETVAL) != 0)
		return failure("create A objects and queue SEM_UNDO");
	mem = shmat(shm, NULL, 0);
	if (mem == (void *)-1)
		return failure("attach A memory");
	mem[0] = 42;
	if (shmctl(shm, IPC_RMID, NULL) < 0)
		return failure("mark A memory for removal");

	if (unshare(CLONE_NEWIPC) < 0)
		return failure("create B");
	/* B must reject A's identifiers before B allocates any object. */
	if (semctl(sem, 0, GETVAL) != -1 || errno != EINVAL)
		return failure("A semaphore visible in B");
	if (shmctl(shm, IPC_STAT, &info) != -1 || errno != EINVAL)
		return failure("A shared-memory ID visible in B");
	if (mem[0] != 42 || shmdt(mem) < 0)
		return failure("detach surviving A mapping in B");

	/* Leave B's resources to its last-reference teardown, not IPC_RMID. */
	ns_b_sem = semget(IPC_PRIVATE, 1, IPC_CREAT | 0600);
	ns_b_shm = shmget(IPC_PRIVATE, 4096, IPC_CREAT | 0600);
	if (ns_b_sem < 0 || ns_b_shm < 0 ||
	    semctl(ns_b_sem, 0, SETVAL, initial) < 0 || semop(ns_b_sem, &undo, 1) < 0)
		return failure("create B objects and queue SEM_UNDO");

	if (setns(origin, CLONE_NEWIPC) < 0 || close(origin) < 0)
		return failure("return to A");
	if (semctl(sem, 0, GETVAL) != 1)
		return failure("A SEM_UNDO not restored");
	if (shmctl(shm, IPC_STAT, &info) != -1 || (errno != EINVAL && errno != EIDRM))
		return failure("A marked segment survived its last detach");
	if (semctl(sem, 0, IPC_RMID) < 0)
		return failure("remove A semaphore");
	return 0;
}

int main(int argc, char **argv)
{
	/* Ordinary host invocation is rejected before any namespace or IPC syscall. */
	if (argc != 2 || strcmp(argv[1], "--disposable-guest") ||
	    getppid() != 1 || geteuid() != 0) {
		fputs("SKIP: IPC namespace test requires the disposable guest supervisor\n", stderr);
		return 77;
	}
	for (unsigned int i = 0; i < 16; ++i)
		if (one_cycle())
			return 1;
	puts("PASS: IPC namespace isolation, switch, deferred removal and last-reference exit");
	return 0;
}
