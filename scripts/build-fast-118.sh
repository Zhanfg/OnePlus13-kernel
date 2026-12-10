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
stage preflight-environment
python3 "$root/preflight/runner.py" --report "$e/preflight-host.json" environment --path "$root" --min-gib 8 --require python3 curl aria2c tar unzip ccache make bison flex git
endstage
stage download
git -C "$root" rev-parse HEAD > "$e/control.sha"
printf '%s\n' "$mode" > "$e/mode.txt"
printf '%s\n' "$profile" > "$e/profile.txt"
bash "$root/scripts/prepare-fast-118.sh" "$w" "$e"
endstage
stage preflight-configure
cd "$w/common"
if [[ "${CHARON_ABI_VARIANT:-native}" == annotation ]]; then
 test "$major" = 20
 git apply --check "$root/tooling/abi/0001-counted-by-genksyms-experiment.patch"
 git apply "$root/tooling/abi/0001-counted-by-genksyms-experiment.patch"
 cp "$root/tooling/abi/0001-counted-by-genksyms-experiment.patch" "$e/annotation-experiment.patch"
fi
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
python3 "$root/preflight/runner.py" --report "$e/preflight-toolchain.json" environment --path "$w" --min-gib 5 --clang-path "$bindir/clang" --major "$major" --require ld.lld make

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
if [[ "${CHARON_MEMORY_DEFAULT_OFF:-0}" == 1 ]]; then
 test "${CHARON_BATCH:-}" = memory
 test "$mode:$profile:$major:$tune" = debug:stock:18:generic
 grep -qx 'CONFIG_CRYPTO_LZ4KD=m' "$cfg"
 grep -qx 'CONFIG_CRYPTO_ZSTD_PAGE=m' "$cfg"
 sed -i -e '/^CONFIG_CRYPTO_LZ4KD=m$/d' -e '/^CONFIG_CRYPTO_ZSTD_PAGE=m$/d' "$cfg"
fi
diff -u "$e/source.gki_defconfig" "$cfg" > "$e/config.diff" || test "$?" = 1
args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=ccache clang" LD=ld.lld HOSTLD=ld.lld O=out)
if [[ "${CHARON_ABI_LAB:-0}" == 1 ]]; then args+=("KBUILD_SYMTYPES=1"); fi
if [[ "$tune" == oryon-1 ]]; then args+=("KCFLAGS=-mtune=oryon-1"); fi
make "${args[@]}" gki_defconfig 2>&1 | tee "$e/config.log"
cp out/.config "$e/final.config"
python3 "$root/scripts/check-oem118-memory.py" "$e/final.config" "$profile" | tee "$e/memory-validation.txt"
make "${args[@]}" savedefconfig 2>&1 | tee "$e/savedefconfig.log"
cp out/defconfig "$e/preflight-canonical.defconfig"
diff -u "$cfg" out/defconfig > "$e/savedefconfig.diff" || test "$?" = 1
cp out/defconfig "$e/preflight-roundtrip.config"
make "${args[@]}" KCONFIG_CONFIG="$e/preflight-roundtrip.config" olddefconfig 2>&1 | tee "$e/preflight-roundtrip.log"
cmp "$e/final.config" out/.config
python3 "$root/preflight/runner.py" --report "$e/preflight-config.json" config --final "$e/final.config" --roundtrip "$e/preflight-roundtrip.config" --source "$cfg" --canonical "$e/preflight-canonical.defconfig"
if [[ "${CHARON_MEMORY_DEFAULT_OFF:-0}" == 1 ]]; then
 python3 "$root/scripts/check-memory-default-off.py" config "$root/memory-reference" "$e"
fi
if [[ "${CHARON_TARGETED_PREFLIGHT:-0}" == 1 ]]; then
 endstage
 stage preflight-targeted
 python3 "$root/preflight/impact.py" --source "$w/common" --out "$w/common/out" --config "$e/final.config" --plan "$root/preflight/targets.json" --report "$e/preflight-targeted.json" -- make "${args[@]}"
fi
if [[ "${CHARON_PREFLIGHT_ONLY:-0}" == 1 ]]; then
 endstage
 stage preflight-complete
 exit 0
fi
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
 if [[ "${CHARON_ABI_LAB:-0}" == 1 ]]; then
  test -s out/Module.symvers
  mkdir -p "$e/symtypes"
  find out/drivers/interconnect out/io_uring -type f -name '*.symtypes' -print0 | while IFS= read -r -d '' f; do
   cp --parents "$f" "$e/symtypes/"
  done
  test -n "$(find "$e/symtypes" -type f -print -quit)"
  for typ in icc_onecell_data icc_node icc_path io_uring_cmd io_kiocb io_ring_ctx; do
   printf '\n=== %s ===\n' "$typ" >> "$e/layout.txt"
   pahole -C "$typ" out/vmlinux >> "$e/layout.txt" 2>&1 || printf 'type inspection unavailable\n' >> "$e/layout.txt"
  done
 fi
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
