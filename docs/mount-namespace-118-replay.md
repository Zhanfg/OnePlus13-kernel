# Mount namespace isolation on the pinned 4K guest pair

Use the exact stock and opt-in TMPFS ACL Images from the [TMPFS ACL replay](tmpfs-acl-118-replay.md). After verifying the source ZIPs, save the two Images as `stock-Image` and `acl-Image`. They are guest inputs only; do not flash.

```sh
python3 scripts/run-mount-namespace-118.py <input-dir> <new-output-dir>
```

Only each ARM64 guest's temporary filesystems are used, with no NIC, disk or host share. A child with non-root real/effective/saved IDs and no supplementary groups confirms `unshare(CLONE_NEWNS)` is denied with EPERM. A separate privileged fixture process inherits the parent's shared scratch mount, creates a different mount namespace, and makes its own mounts private. The parent stays shared. While the child has its own TMPFS mounted at the same path, the parent retains the original contents and cannot see the child's marker. Synchronization uses ordinary pipes. The child unmounts and sees the inherited contents again. The parent view never changes; both guests cleanly unmount and power off.

Serial SHA-256: stock `d95cd9073d1055039aad650137881eff9a260bf24caddab0e6fedef49ac6ae60`; ACL `be010faa4af77b27b63155bfe27f8d1150e078ac2bd286eb358934458f548b04`. This tests mount namespaces and private propagation, not user namespaces, a container system's full policy, host/phone isolation, or vendor ABI.
