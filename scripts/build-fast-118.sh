#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${CHARON_MODE:-fast}"
profile="${OEM118_PROFILE:-stock}"
major="${CHARON_CLANG_MAJOR:-18}"
tune="${CHARON_TUNE:-generic}"
case "$major:$tune" in 18:generic|19:generic|19:oryon-1|20:generic) ;; *) exit 2;; esac
case "$mode" in fast|debug) ;; *) exit 2;; esac
case "$profile" in stock|memory-lz4) ;; *) exit 2;; esac
e="$root/evidence"
w="$root/fast-work"
mkdir -p "$e" "$w"
phase=prepare
start=$SECONDS
trap 'rc=$?; printf "%s\t%s\t%s\n" "$phase" "$rc" "$((SECONDS-start))" > "$e/exit.tsv"; ccache -s > "$e/ccache-final.txt" 2>&1 || true; exit "$rc"' EXIT
stage() { phase="$1"; printf "%s\t%s\n" "$phase" "$SECONDS" >> "$e/stages.tsv"; echo "::group::$phase"; }
endstage() { echo "::endgroup::"; }
stage download
git -C "$root" rev-parse HEAD > "$e/control.sha"
printf '%s\n' "$mode" > "$e/mode.txt"
printf '%s\n' "$profile" > "$e/profile.txt"
bash "$root/scripts/prepare-fast-118.sh" "$w" "$e"
endstage
stage configure
cd "$w/common"
test "$(awk '/^VERSION =/{print $3}' Makefile)" = 6
test "$(awk '/^PATCHLEVEL =/{print $3}' Makefile)" = 6
test "$(awk '/^SUBLEVEL =/{print $3}' Makefile)" = 118
bindir="$(cat "$w/compiler-bindir")"
export PATH="$bindir:$w/build-tools/bin:$w/build-tools/path/linux-x86:$PATH"
test -x "$bindir/clang"
test -x "$bindir/ld.lld"
test "$(command -v clang)" = "$bindir/clang"
test "$(command -v ld.lld)" = "$bindir/ld.lld"
clang --version > "$e/clang.txt"
grep -Eq "clang version $major[.]" "$e/clang.txt"
printf '%s\n' "$major" > "$e/compiler-major.txt"
printf '%s\n' "$tune" > "$e/tune.txt"
if [[ "$tune" == oryon-1 ]]; then
 clang --target=aarch64-linux-gnu -mtune=oryon-1 -Werror -x c -c /dev/null -o "$w/tune-test.o" 2>&1 | tee "$e/tune-probe.log"
fi
ld.lld --version > "$e/lld.txt"
sha256sum "$(command -v clang)" "$(command -v ld.lld)" > "$e/compiler.sha256"
export CCACHE_DIR="${CHARON_CCACHE_DIR:-$root/.ccache-fast}"
export CCACHE_CONFIGPATH="$w/ccache.conf"
printf '%s\n' 'compiler_check = content' 'max_size = 3G' 'compression = true' > "$CCACHE_CONFIGPATH"
export CCACHE_BASEDIR="$w" CCACHE_COMPILERCHECK=content
export KBUILD_BUILD_USER=charon KBUILD_BUILD_HOST=ci KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='Wed Aug 26 16:57:22 UTC 2026'
mkdir -p "$CCACHE_DIR"
ccache -s > "$e/ccache-initial.txt"
ccache -z
if [[ "$mode" == debug ]]; then export CCACHE_LOGFILE="$e/ccache.log"; fi
cfg=arch/arm64/configs/gki_defconfig
cp "$cfg" "$e/source.gki_defconfig"
python3 "$root/scripts/configure-memory-118.py" "$cfg" "$profile"
diff -u "$e/source.gki_defconfig" "$cfg" > "$e/config.diff" || test "$?" = 1
args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=ccache clang" LD=ld.lld HOSTLD=ld.lld O=out)
if [[ "$tune" == oryon-1 ]]; then args+=("KCFLAGS=-mtune=oryon-1"); fi
make "${args[@]}" gki_defconfig 2>&1 | tee "$e/config.log"
cp out/.config "$e/final.config"
python3 "$root/scripts/check-oem118-memory.py" "$e/final.config" "$profile" | tee "$e/memory-validation.txt"
make "${args[@]}" savedefconfig 2>&1 | tee "$e/savedefconfig.log"
diff -u "$cfg" out/defconfig > "$e/savedefconfig.diff" || { cat "$e/savedefconfig.diff"; exit 1; }
endstage
stage compile
if [[ "$mode" == debug ]]; then
 /usr/bin/time -v -o "$e/compile-time.txt" make "${args[@]}" V=1 -j"$(nproc)" Image modules 2>&1 | tee "$e/build.log"
else
 /usr/bin/time -v -o "$e/compile-time.txt" make "${args[@]}" -j"$(nproc)" Image 2>&1 | tee "$e/build.log"
fi
test -s out/arch/arm64/boot/Image
mkdir -p "$root/outputs"
cp out/arch/arm64/boot/Image "$root/outputs/Image"
sha256sum "$root/outputs/Image" > "$e/Image.sha256"
bash scripts/extract-ikconfig "$root/outputs/Image" > "$e/image.config"
python3 "$root/scripts/check-oem118-memory.py" "$e/image.config" "$profile" > "$e/image-validation.txt"
stat -c %s "$root/outputs/Image" > "$e/Image.bytes"
for f in Module.symvers vmlinux.symvers System.map modules.order modules.builtin; do
 if [[ -s "out/$f" ]]; then cp "out/$f" "$e/$f"; fi
done
endstage
if [[ "$mode" == debug ]]; then
 stage modules-install
 make "${args[@]}" V=1 -j"$(nproc)" INSTALL_MOD_PATH="$w/install" modules_install 2>&1 | tee "$e/install.log"
 test -s out/vmlinux
 test -s out/Module.symvers
 mkdir -p "$root/debug-outputs"
 # Compress before staging to avoid duplicating the large ELF.
 zstd -T2 -3 -f out/vmlinux -o "$root/debug-outputs/vmlinux.zst"
 tar -I 'zstd -T2 -3' -cf "$root/debug-outputs/modules.tar.zst" -C "$w/install" lib/modules
 sha256sum "$root/debug-outputs/"* > "$e/debug.sha256"
 endstage
fi
stage complete
printf '%s\n' 'Research image only; no target firmware KMI acceptance or device validation. Do not flash.' > "$root/outputs/DO_NOT_FLASH.txt"
endstage
