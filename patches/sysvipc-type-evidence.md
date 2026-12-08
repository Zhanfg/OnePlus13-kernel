# SYSVIPC type evidence (isolated common builds)

Opt-in workflow input `kmi_symtypes=true` is accepted only on the existing
`prefeature-kmi-control` and `sysvipc-only-kmi-control` profiles. Both use
separately pinned common sources and must run on the same control commit for
the intended comparison.

The [pinned OEM Kleaf code](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/kernel_platform/build/kernel/kleaf/impl/kernel_build.bzl)
declares a symtypes directory output when KBUILD_SYMTYPES is enabled. The
diagnostic uses that output of the same isolated 4K compile, and archives
only selected reference paths, a digest of each observed task_struct record,
and the presence/absence of its sysvshm member. It never archives raw type
dumps or kernel binaries. No dependency is inferred for module_layout if no
path is observed, and this does not measure actual compiled type layout or
establish compatible CRCs, target firmware KMI, or device behavior.

Compare both JSON reports, final IKCONFIG and the exported CRC evidence
before selecting a next source-level experiment. The feature and hardening
configuration are unchanged by enabling this evidence switch.

The same opt-in now also emits `selected-btf-layout.json` from the build's
own vmlinux, without archiving the executable or raw BTF. For task_struct,
mm_struct and module, it records the size, member count and a canonical
digest of direct member names and positions; the digest excludes BTF type
IDs, which may be renumbered. The task_struct row also records whether
sysvshm is present. Raw member definitions and positions are not emitted.
This is direct layout evidence only, not a comparison of all transitive
types or permission to accept different CRCs.

Linux BTF can contain several complete type records with the same name. The
report keeps their distinct structural summaries and the original record
count. It identifies the task and module through the first parameter of
wake_up_process and module_layout, respectively, and mm_struct through the
selected task's mm member. If a reference is missing or ambiguous, no layout
is selected for that anchor; the diagnostic does not choose a record by
name or order alone.

Separately, `sysvipc_guest=true` is an explicit opt-in on the SYSVIPC-only
isolated common profile. Once final Image config checks pass, QEMU boots
that exact Image on a disposable ARM64 virt board without disks or a NIC.
A minimal initramfs creates only guest console nodes and runs the same
host smoke harness as uid/gid 65534. The archive keeps bounded pass/failure
markers, not Image, initramfs or raw console output. Passing the guest test
does not demonstrate PJZ110 boot, shipping vendor module compatibility,
namespace lifecycle coverage, or Android platform behavior.

The isolated `sysvipc-task-storage` profile selects an experimental Charon
revision with the same SYSVIPC features on. It tests moving per-task IPC state
into the same allocation after the runtime vendor area, without adding fields
to the module-visible task_struct or changing CRC generation, usercopy or
signing. Guest mode on this profile requires two independent successful boots
of the same Image: no vendor padding and an explicit nonzero vendor padding.
The private allocator must confirm the expected mode in each boot. Compare
the exact export table and anchored direct layout against the pre-feature
control; no name- or size-only comparison can authorize a merge or flash.
