// SPDX-License-Identifier: GPL-2.0-only
/* Host or explicitly authorized guest only. All IPC objects use IPC_PRIVATE. */
#define _GNU_SOURCE
#include <errno.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ipc.h>
#include <sys/sem.h>
#include <sys/shm.h>
#include <sys/wait.h>
#include <unistd.h>

union semun_local {
	int val;
	struct semid_ds *buf;
	unsigned short *array;
};

static int child_ok(pid_t pid)
{
	int status;
	pid_t done;

	if (pid < 0)
		return 0;
	do {
		done = waitpid(pid, &status, 0);
	} while (done < 0 && errno == EINTR);
	return done == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

static int take_with_undo(void *opaque)
{
	int id = *(int *)opaque;
	struct sembuf operation = {0, -1, SEM_UNDO | IPC_NOWAIT};

	return semop(id, &operation, 1) == 0 && semctl(id, 0, GETVAL) == 0 ? 0 : 1;
}

static int check_undo(int id)
{
	const size_t stack_size = 256 * 1024;
	union semun_local init = {.val = 1};
	pid_t child, owner;

	if (semctl(id, 0, SETVAL, init) < 0)
		return 0;
	child = fork();
	if (child == 0)
		_exit(take_with_undo(&id));
	if (!child_ok(child) || semctl(id, 0, GETVAL) != 1)
		return 0;

	owner = fork();
	if (owner == 0) {
		char *stack = malloc(stack_size);
		int ok = 0;

		if (stack) {
			child = clone(take_with_undo, stack + stack_size,
				      CLONE_SYSVSEM | SIGCHLD, &id);
			/* A shared undo list survives that child until its owner exits. */
			ok = child_ok(child) && semctl(id, 0, GETVAL) == 0;
			free(stack);
		}
		_exit(ok ? 0 : 1);
	}
	return child_ok(owner) && semctl(id, 0, GETVAL) == 1;
}

static int check_shm(int id, int *marked)
{
	volatile unsigned char *memory = shmat(id, NULL, 0);
	struct shmid_ds info;
	pid_t child;
	int ok = 0;

	if (memory == (void *)-1)
		return 0;
	memory[0] = 3;
	if (shmctl(id, IPC_RMID, NULL) < 0)
		goto detach;
	*marked = 1;
	child = fork();
	if (child == 0) {
		if (memory[0] != 3)
			_exit(1);
		memory[0] = 7;
		_exit(shmdt((const void *)memory) == 0 ? 0 : 1);
	}
	ok = child_ok(child) && memory[0] == 7 &&
	     shmctl(id, IPC_STAT, &info) == 0 && info.shm_nattch == 1;
detach:
	if (shmdt((const void *)memory) < 0)
		return 0;
	return ok && shmctl(id, IPC_STAT, &info) < 0 && (errno == EINVAL || errno == EIDRM);
}

int main(void)
{
	int sem = semget(IPC_PRIVATE, 1, IPC_CREAT | 0600);
	int shm, marked = 0, result = EXIT_FAILURE;
	int saved = errno;

	if (sem < 0) {
		if (saved == ENOSYS || saved == EPERM || saved == EACCES) {
			fputs("SKIP: SysV semaphore API unavailable to this process\n", stderr);
			return 77;
		}
		perror("semget");
		return EXIT_FAILURE;
	}
	shm = shmget(IPC_PRIVATE, 4096, IPC_CREAT | 0600);
	if (shm < 0) {
		perror("shmget");
	} else if (!check_undo(sem)) {
		fputs("FAIL: semaphore undo or shared undo lifetime\n", stderr);
	} else if (!check_shm(shm, &marked)) {
		fputs("FAIL: shared memory removal or inherited attachment lifetime\n", stderr);
	} else {
		result = EXIT_SUCCESS;
		puts("PASS: SEM_UNDO, CLONE_SYSVSEM and IPC_RMID attachment lifetime");
	}
	/* IPC_RMID may have already destroyed the private segment. */
	if (shm >= 0 && !marked)
		(void)shmctl(shm, IPC_RMID, NULL);
	if (semctl(sem, 0, IPC_RMID) < 0) {
		perror("semctl IPC_RMID");
		result = EXIT_FAILURE;
	}
	return result;
}
