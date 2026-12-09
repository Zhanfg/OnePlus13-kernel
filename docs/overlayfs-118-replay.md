# OverlayFS scratch copy-up and deletion replay

Use the same exact stock and opt-in ACL Images as the [TMPFS ACL replay](tmpfs-acl-118-replay.md). Both archived Image configs have `CONFIG_OVERLAY_FS=y`, and their OverlayFS symbols match exactly. No kernel is rebuilt or modified by this test.

```sh
python3 scripts/run-overlayfs-118.py <input-dir> <new-output-dir>
```

The runner verifies each Image digest. Both ARM64 QEMU guests have no NIC, external disk, or host share. A read-only tmpfs lower and a separate temporary upper/work are created exclusively inside each guest with nodev, nosuid and noexec. The test checks copy-up without changing the lower bytes, an upper-only creation, and deletion of a lower-origin entry that remains absent from the merged view after remount but remains intact in the lower. A separate lower-only, read-only overlay over two in-guest lower directories rejects writes with EROFS. Every mount is cleaned up and both guests shut down.

With stock tmpfs the kernel reports its own fallback (`failed to set xattr on upper`, redirect_dir=nofollow and uuid=null); the same fixture on the ACL/XATTR Image does not emit those warnings. The replay expects that distinction but does not change any OverlayFS option to force it. Neither result establishes Android system-partition compatibility or container-wide isolation. No existing filesystem is touched.

Serial SHA-256: stock `a1566db1806e7bc17462e4b742ae8c70456242344e6f7c6e9591dc9581383d7d`; ACL `66eed2d4fd452ac2f49391d13c432e1d43952f05f26f2474468a17b49c3fdf58`.
