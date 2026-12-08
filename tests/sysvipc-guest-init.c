// SPDX-License-Identifier: GPL-2.0-only
/* PID 1 in a disposable QEMU initramfs; never install on a device. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

static int wait_child(pid_t pid)
{
	int status;
	pid_t waited;

	if (pid < 0)
		return 125;
	do {
		waited = waitpid(pid, &status, 0);
	} while (waited < 0 && errno == EINTR);
	return waited == pid && WIFEXITED(status) ? WEXITSTATUS(status) : 125;
}

int main(void)
{
	const uid_t test_uid = 65534;
	struct utsname kernel;
	int serial, code = 1;
	pid_t child;

	if (getpid() != 1)
		return 2;
	serial = open("/dev/ttyAMA0", O_WRONLY | O_NOCTTY);
	if (serial < 0)
		goto poweroff;
	if (dup2(serial, STDOUT_FILENO) < 0 || dup2(serial, STDERR_FILENO) < 0)
		goto poweroff;
	if (serial > STDERR_FILENO)
		close(serial);
	if (uname(&kernel) < 0)
		goto poweroff;
	dprintf(STDOUT_FILENO, "CHARON_SYSVIPC_GUEST begin kernel=%s machine=%s\n",
		kernel.release, kernel.machine);
	child = fork();
	if (child == 0) {
		if (setgroups(0, NULL) < 0 || setgid(test_uid) < 0 || setuid(test_uid) < 0 ||
		    getuid() != test_uid || geteuid() != test_uid || getegid() != test_uid)
			_exit(126);
		execl("/sysvipc-smoke", "sysvipc-smoke", (char *)NULL);
		_exit(127);
	}
	code = wait_child(child);
	if (code == 0) {
		/* CAP_SYS_ADMIN is used only for ordinary namespace setup in this VM.
		 * The original smoke test above remains unprivileged.
		 */
		if (mount("proc", "/proc", "proc", MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC,
			  NULL) < 0) {
			perror("FAIL: guest proc mount");
			code = 125;
		} else {
			child = fork();
			if (child == 0) {
				execl("/sysvipc-namespace", "sysvipc-namespace",
				      "--disposable-guest", (char *)NULL);
				_exit(127);
			}
			code = wait_child(child);
			if (umount("/proc") < 0) {
				perror("FAIL: guest proc unmount");
				code = 125;
			}
		}
	}
	dprintf(STDOUT_FILENO, "CHARON_SYSVIPC_GUEST result=%s child_exit=%d\n",
		code == 0 ? "pass" : "fail", code);
poweroff:
	/* Only PID 1 in this disposable guest can reach this call. */
	reboot(RB_POWER_OFF);
	for (;;)
		pause();
}
