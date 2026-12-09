#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$root/cake-work"
evidence="$root/cake-evidence"
payload="$root/cake-guest-inputs"
mkdir -p "$work" "$evidence"
stage=prepare
trap 'rc=$?; printf "%s\t%s\n" "$stage" "$rc" > "$evidence/exit.tsv"; exit "$rc"' EXIT
export CHARON_CLANG_MAJOR=18 CCACHE_DISABLE=1
git -C "$root" rev-parse HEAD > "$evidence/control.sha"
bash "$root/scripts/prepare-fast-118.sh" "$work" "$evidence"
bindir="$(cat "$work/compiler-bindir")"
export PATH="$bindir:$work/build-tools/bin:$work/build-tools/path/linux-x86:$PATH"
export KBUILD_BUILD_USER=charon KBUILD_BUILD_HOST=ci KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='Wed Aug 26 16:57:22 UTC 2026'
"$bindir/clang" --version > "$evidence/clang.txt"
grep -Eq 'clang version 18[.]' "$evidence/clang.txt"
sha256sum "$bindir/clang" "$bindir/ld.lld" > "$evidence/compiler.sha256"
cd "$work/common"
for item in '470c70deffe2d21c002d61febfb71349101f072c net/sched/Kconfig' \
            'b5fd49641d9103b14242585990b98b6665ba13f6 net/sched/Makefile' \
            '85984c91cf51fe85b987076046efd76f27a80246 net/sched/sch_cake.c'; do
    read -r expected path <<< "$item"
    test "$(git hash-object "$path")" = "$expected"
    printf '%s\t%s\n' "$expected" "$path"
done > "$evidence/cake-source-blobs.tsv"
cfg=arch/arm64/configs/gki_defconfig
stage=configure
args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=$bindir/clang" "LD=$bindir/ld.lld" "HOSTLD=$bindir/ld.lld" O=out)
cp "$cfg" "$evidence/source.gki_defconfig"
make "${args[@]}" gki_defconfig > "$evidence/stock-config.log" 2>&1
cp out/.config "$evidence/stock.config"
python3 "$root/scripts/cake-config-118.py" overlay "$cfg"
diff -u "$evidence/source.gki_defconfig" "$cfg" > "$evidence/cake.diff" || test "$?" = 1
make "${args[@]}" gki_defconfig > "$evidence/cake-config.log" 2>&1
cp out/.config "$evidence/cake.config"
python3 "$root/scripts/cake-config-118.py" verify "$evidence/stock.config" "$evidence/cake.config" | tee "$evidence/config-check.txt"
make "${args[@]}" savedefconfig > "$evidence/savedefconfig.log" 2>&1
diff -u "$cfg" out/defconfig > "$evidence/savedefconfig.diff"
stage=build
/usr/bin/time -v -o "$evidence/compile-time.txt" make "${args[@]}" -j"$(nproc)" Image modules 2>&1 | tee "$evidence/build.log"
test -s out/arch/arm64/boot/Image
test -s out/net/sched/sch_cake.ko
bash scripts/extract-ikconfig out/arch/arm64/boot/Image > "$evidence/image.config"
python3 "$root/scripts/cake-config-118.py" verify "$evidence/stock.config" "$evidence/image.config" | tee "$evidence/image-check.txt"
for path in Module.symvers vmlinux.symvers modules.order modules.builtin; do
    test -s "out/$path"
    cp "out/$path" "$evidence/$path"
done
test "$(grep -Ec '(^|/)net/sched/sch_cake\.(o|ko)$' out/modules.order)" = 1
stage=module-install
make "${args[@]}" -j"$(nproc)" INSTALL_MOD_PATH="$work/install" modules_install > "$evidence/install.log" 2>&1
mapfile -t modules < <(find "$work/install/lib/modules" -type f -name sch_cake.ko)
test "${#modules[@]}" = 1
test -s "${modules[0]}"
readelf -h "${modules[0]}" > "$evidence/sch_cake.elf.txt"
grep -q 'AArch64' "$evidence/sch_cake.elf.txt"
test "$(modinfo -F name "${modules[0]}")" = sch_cake
test -n "$(modinfo -F signer "${modules[0]}")"
modinfo "${modules[0]}" | sed '/^filename:/d' > "$evidence/sch_cake.modinfo.txt"
mkdir "$payload"
cp out/arch/arm64/boot/Image "$payload/Image"
cp "${modules[0]}" "$payload/sch_cake.ko"
printf '%s\n' 'Research Image and module; isolated guest input only. Do not flash.' > "$payload/DO_NOT_FLASH.txt"
(cd "$payload"; sha256sum Image sch_cake.ko) > "$evidence/guest-inputs.sha256"
stage=complete
