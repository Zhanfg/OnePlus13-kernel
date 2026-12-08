# SYSVIPC runtime smoke test

A configuration or CRC result cannot establish SysV IPC behavior. This small
test checks ordinary semaphore undo, undo shared across a clone and released
by the last owner, and shared-memory removal deferred until the last inherited
attachment is detached. It creates only private objects, uses non-blocking
semaphore operations, and removes its objects. It does not require root,
change sysctls or namespaces, inspect another process, or load modules.

```sh
cc -std=c11 -Wall -Wextra -Werror -O2 tests/sysvipc-smoke.c -o /tmp/sysvipc-smoke
/tmp/sysvipc-smoke
```

Host CI checks the harness on the runner kernel. A future separately authorized
guest or device check must rerun the binary on the target kernel, record the
kernel identity, and keep namespace transitions, teardown races, target
firmware KMI and release acceptance as separate gates. Exit 77 explicitly
means the caller could not use the semaphore API, not that the test passed.
