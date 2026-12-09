#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
queue="${1:?expected cake or pie}"
module="sch_$queue"
case "$queue" in
    cake) source_blobs=('85984c91cf51fe85b987076046efd76f27a80246 net/sched/sch_cake.c') ;;
    pie) source_blobs=('48c5ab8ec143c1de91dd1f02f676012ec5b53e68 net/sched/sch_pie.c'
                       '01cbc66825a40bd21c0a044b1180cbbc346785df include/net/pie.h') ;;
    *) printf 'Unknown queue: %s\n' "$queue" >&2; exit 2 ;;
esac
work="$root/$queue-work"
evidence="$root/$queue-evidence"
payload="$root/$queue-guest-inputs"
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
            "${source_blobs[@]}"; do
    read -r expected path <<< "$item"
    test "$(git hash-object "$path")" = "$expected"
    printf '%s\t%s\n' "$expected" "$path"
done > "$evidence/$queue-source-blobs.tsv"
cfg=arch/arm64/configs/gki_defconfig
stage=configure
args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=$bindir/clang" "LD=$bindir/ld.lld" "HOSTLD=$bindir/ld.lld" O=out)
cp "$cfg" "$evidence/source.gki_defconfig"
make "${args[@]}" gki_defconfig > "$evidence/stock-config.log" 2>&1
cp out/.config "$evidence/stock.config"
python3 "$root/scripts/cake-config-118.py" --queue "$queue" overlay "$cfg"
diff -u "$evidence/source.gki_defconfig" "$cfg" > "$evidence/$queue.diff" || test "$?" = 1
make "${args[@]}" gki_defconfig > "$evidence/$queue-config.log" 2>&1
cp out/.config "$evidence/$queue.config"
python3 "$root/scripts/cake-config-118.py" --queue "$queue" verify "$evidence/stock.config" "$evidence/$queue.config" | tee "$evidence/config-check.txt"
make "${args[@]}" savedefconfig > "$evidence/savedefconfig.log" 2>&1
diff -u "$cfg" out/defconfig > "$evidence/savedefconfig.diff"
stage=build
/usr/bin/time -v -o "$evidence/compile-time.txt" make "${args[@]}" -j"$(nproc)" Image modules 2>&1 | tee "$evidence/build.log"
test -s out/arch/arm64/boot/Image
test -s out/net/sched/$module.ko
bash scripts/extract-ikconfig out/arch/arm64/boot/Image > "$evidence/image.config"
python3 "$root/scripts/cake-config-118.py" --queue "$queue" verify "$evidence/stock.config" "$evidence/image.config" | tee "$evidence/image-check.txt"
for path in Module.symvers vmlinux.symvers modules.order modules.builtin; do
    test -s "out/$path"
    cp "out/$path" "$evidence/$path"
done
test "$(grep -Ec "(^|/)net/sched/$module\.(o|ko)$" out/modules.order)" = 1
if [[ "$queue" == pie ]]; then
    # FQ-PIE is not built; PIE itself declares exactly these three helper exports.
    awk -F '\t' '$3 == "net/sched/sch_pie" { print $2 "\t" $4 "\t" $5 }' out/Module.symvers \
        | LC_ALL=C sort > "$evidence/pie-exports.tsv"
    printf '%s\tEXPORT_SYMBOL_GPL\t\n' pie_calculate_probability pie_drop_early pie_process_dequeue \
        | diff -u - "$evidence/pie-exports.tsv"
    if grep -Eq '(^|/)net/sched/sch_fq_pie\.(o|ko)$' out/modules.order; then
        echo "unexpected FQ-PIE module" >&2
        exit 1
    fi
fi
stage=module-install
make "${args[@]}" -j"$(nproc)" INSTALL_MOD_PATH="$work/install" modules_install > "$evidence/install.log" 2>&1
mapfile -t modules < <(find "$work/install/lib/modules" -type f -name "$module.ko")
test "${#modules[@]}" = 1
test -s "${modules[0]}"
readelf -h "${modules[0]}" > "$evidence/$module.elf.txt"
grep -q 'AArch64' "$evidence/$module.elf.txt"
test "$(modinfo -F name "${modules[0]}")" = "$module"
test -n "$(modinfo -F signer "${modules[0]}")"
modinfo "${modules[0]}" | sed '/^filename:/d' > "$evidence/$module.modinfo.txt"
mkdir "$payload"
cp out/arch/arm64/boot/Image "$payload/Image"
cp "${modules[0]}" "$payload/$module.ko"
printf '%s\n' 'Research Image and module; isolated guest input only. Do not flash.' > "$payload/DO_NOT_FLASH.txt"
(cd "$payload"; sha256sum Image "$module.ko") > "$evidence/guest-inputs.sha256"
stage=complete
