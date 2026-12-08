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
