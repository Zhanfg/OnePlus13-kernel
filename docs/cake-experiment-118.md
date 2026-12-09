# Charon 6.6.118 CAKE module experiment

The opt-in `cake-lab` lane builds the existing Linux CAKE queue discipline
from the pinned Charon common source. It does not replace the current queue
discipline or set per-interface, system, Android or user defaults. It adds no
kernel source patch and does not enable a built-in CAKE.

The exact stock fast-lane defconfig and exact official OEM common defconfig
each accept one source line, `CONFIG_NET_SCH_CAKE=m`, without altering any
other line. This does not mean the full OEM lane accepts the configuration:
the experiment runs only on the common-source Debug build. The experiment
checks the stored CAKE Kconfig, Makefile and implementation Git blobs,
normalizes the baseline and candidate on one runner, then checks that the
candidate's actual Image differs in only the CAKE symbol. Preserving signing,
module versioning, 4K and hardening options is mandatory. Ordinary
`modules_install` handles signing and installation; signer presence alone is
not independent signature verification.

After a successful build, compare the archived module table and expected
module list delta against the existing stock Debug build. Verify the matching
module and kernel before isolated guest use. Separate guest attach and
traffic behavior from later OEM/KMI validation and true device performance.
The evidence bundle and the short-retention Image and module are internal
research inputs, not flashable releases. No OTA, cache writes, automatic
loading, or flashing belongs to this lane.
