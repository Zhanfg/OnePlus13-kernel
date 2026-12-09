#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$root/tmpfs-acl-work"
evidence="$root/tmpfs-acl-evidence"
payload="$root/tmpfs-acl-guest-inputs"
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
for item in '2fb08d05d158014bb74c2ce7da6c1158f5578dd5 fs/Kconfig' \
            '4226225d43f25582d1933ef2a5826d0ceab51823 mm/shmem.c'; do
    read -r expected path <<< "$item"
    test "$(git hash-object "$path")" = "$expected"
    printf '%s\t%s\n' "$expected" "$path"
done > "$evidence/tmpfs-source-blobs.tsv"
cfg=arch/arm64/configs/gki_defconfig
stage=configure
args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=$bindir/clang" "LD=$bindir/ld.lld" "HOSTLD=$bindir/ld.lld" O=out)
cp "$cfg" "$evidence/source.gki_defconfig"
make "${args[@]}" gki_defconfig > "$evidence/stock-config.log" 2>&1
cp out/.config "$evidence/stock.config"
python3 "$root/scripts/tmpfs-acl-config-118.py" overlay "$cfg"
diff -u "$evidence/source.gki_defconfig" "$cfg" > "$evidence/tmpfs-acl.diff" || test "$?" = 1
make "${args[@]}" gki_defconfig > "$evidence/config.log" 2>&1
cp out/.config "$evidence/final.config"
python3 "$root/scripts/tmpfs-acl-config-118.py" verify "$evidence/stock.config" "$evidence/final.config" | tee "$evidence/config-check.txt"
make "${args[@]}" savedefconfig > "$evidence/savedefconfig.log" 2>&1
diff -u "$cfg" out/defconfig > "$evidence/savedefconfig.diff"
stage=build
/usr/bin/time -v -o "$evidence/compile-time.txt" make "${args[@]}" -j"$(nproc)" Image modules 2>&1 | tee "$evidence/build.log"
test -s out/arch/arm64/boot/Image
bash scripts/extract-ikconfig out/arch/arm64/boot/Image > "$evidence/image.config"
python3 "$root/scripts/tmpfs-acl-config-118.py" verify "$evidence/stock.config" "$evidence/image.config" | tee "$evidence/image-check.txt"
for path in Module.symvers vmlinux.symvers modules.order modules.builtin; do
    test -s "out/$path"
    cp "out/$path" "$evidence/$path"
done
mkdir "$payload"
cp out/arch/arm64/boot/Image "$payload/Image"
printf '%s\n' 'Research Image for an isolated guest. Do not flash.' > "$payload/DO_NOT_FLASH.txt"
(cd "$payload"; sha256sum Image) > "$evidence/guest-inputs.sha256"
stage=complete
