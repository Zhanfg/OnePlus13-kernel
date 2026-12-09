# TMPFS ACL and XATTR: stock vs opt-in 4K Debug Images

Use the [stock Debug Image](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48087134821) (ZIP SHA-256 `a815d49744646ec6a1fc463eb669fc1b858acc946a86e608bf5c02e115111990`) and [TMPFS ACL lab Image](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48277228741) (ZIP SHA-256 `c0ed31a312b180af6f9dc039359899aff0632ff5ec932990fcc14920b0fdf833`). Verify ZIPs and save the Image members as `stock-Image` and `acl-Image`. Do not flash either Image.

```sh
python3 scripts/run-tmpfs-acl-118.py <input-dir> <new-output-dir>
```

Only a new 1 MiB scratch tmpfs mounted nodev, nosuid and noexec is exercised; QEMU has no disk, NIC or shared directory. Stock returns `EOPNOTSUPP` for both attributes. The candidate creates, lists, reads and removes a small binary `user.*` attribute. For the POSIX ACL, fresh children close the inherited fixture descriptor, drop supplementary groups and all UID/GID slots, and set no-new-privileges. The named user can read exactly the payload but cannot write; a different user remains denied. After ACL removal both users are denied. Scratch tmpfs unmount and shutdown are clean.

Compiler/linker and common source pins match stock. Only TMPFS ACL and selected XATTR differ in Image IKCONFIG; 16,923 export/CRC rows, module order and built-in list are byte-identical. Serial SHA-256: stock `2a56cc335138ef716c5b7640d4cfa1625aac83afff8a8993eaf60de170f797fb`; candidate `e25434b5ac15c5d5c308fd81dfa2807a046190fda78dadbe05fba00b65bfe54c`. This validates the normal POSIX access checks in the isolated guest, not an Android SELinux domain, vendor module compatibility, or a production configuration.
