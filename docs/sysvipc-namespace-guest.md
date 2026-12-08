# SYSVIPC namespace guest validation

The draft build workflow's `sysvipc_guest` lane runs only on the two
isolated SYSVIPC profiles. The disposable supervisor runs the original smoke
test at UID 65534 first. A separate child uses the guest's normal capabilities
to create fresh IPC namespaces and switch using its own namespace descriptor.
Its read-only procfs mount is inside the disposable guest; QEMU attaches no
network or drive. There is no system configuration or firmware change.

Each of 16 cycles checks that the new namespace cannot look up the original
semaphore or shared-memory identifiers, that an attached mapping survives
the switch and is removed on its last detach, and that the old semaphore's
SEM_UNDO is restored. Resources left behind in the second namespace exercise
normal last-reference exit. This is not a cleanup-race or leak measurement.
The test requires an exact serial pass marker and a clean VM shutdown.
Compare the original SYSVIPC profile against both padding modes of the
experimental profile. A host build or host refusal is not a guest pass.
