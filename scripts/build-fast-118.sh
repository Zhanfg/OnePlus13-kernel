#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${CHARON_MODE:-fast}"
profile="${OEM118_PROFILE:-stock}"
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
source_sha=2a4726b11594dd57d0779d2685fad5c81e5ed553
toolbase=https://github.com/cctv18/oneplus_sm8650_toolchain/releases/download/LLVM-Clang18-r510928
stage download
printf '%s\n' "$source_sha" > "$e/common.sha"
git -C "$root" rev-parse HEAD > "$e/control.sha"
printf '%s\n' "$mode" > "$e/mode.txt"
printf '%s\n' "$profile" > "$e/profile.txt"
curl -fLsS --retry 3 --proto '=https' "https://codeload.github.com/cctv18/android_kernel_common_oneplus_sm8750/tar.gz/$source_sha" -o "$w/common.tar.gz" & p1=$!
aria2c --console-log-level=warn --summary-interval=0 -x 16 -s 16 -k 1M -d "$w" -o clang.zip "$toolbase/clang-r510928.zip" > "$e/clang-download.log" 2>&1 & p2=$!
aria2c --console-log-level=warn --summary-interval=0 -x 16 -s 16 -k 1M -d "$w" -o tools.zip "$toolbase/build-tools.zip" > "$e/tools-download.log" 2>&1 & p3=$!
wait "$p1"; wait "$p2"; wait "$p3"
(cd "$w"; sha256sum -c <<'SUM'
1221635c13d02c5f0c8abb93f38f5d43f5e2f86906ae2e18894ce63e90264164  clang.zip
9a1a48cdbaababdfbbec9bee06198c60eb12369188b0f24428fb790c488d00ec  tools.zip
SUM
sha256sum common.tar.gz clang.zip tools.zip) > "$e/download.sha256"
mkdir -p "$w/common" "$w/clang18" "$w/build-tools"
tar -xzf "$w/common.tar.gz" --strip-components=1 -C "$w/common"
unzip -q "$w/clang.zip" -d "$w/clang18"
unzip -q "$w/tools.zip" -d "$w"
rm "$w/common.tar.gz" "$w/clang.zip" "$w/tools.zip"
endstage
stage configure
cd "$w/common"
test "$(awk '/^VERSION =/{print $3}' Makefile)" = 6
test "$(awk '/^PATCHLEVEL =/{print $3}' Makefile)" = 6
test "$(awk '/^SUBLEVEL =/{print $3}' Makefile)" = 118
export PATH="$w/clang18/bin:$w/build-tools/bin:$w/build-tools/path/linux-x86:$PATH"
test -x "$w/clang18/bin/clang"
clang --version > "$e/clang.txt"
ld.lld --version > "$e/lld.txt"
sha256sum "$(command -v clang)" "$(command -v ld.lld)" > "$e/compiler.sha256"
export CCACHE_DIR="$root/.ccache-fast"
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
if [[ "$profile" == memory-lz4 ]]; then
 python3 - "$cfg" <<'CONFIG'
import sys
from pathlib import Path
p=Path(sys.argv[1]); s=p.read_text()
anchor="CONFIG_ZRAM=m\n"
assert s.count(anchor)==1
assert not any(l.startswith("CONFIG_ZRAM_DEF_COMP_") for l in s.splitlines())
p.write_text(s.replace(anchor,anchor+"CONFIG_ZRAM_DEF_COMP_LZ4=y\n",1))
CONFIG
fi
diff -u "$e/source.gki_defconfig" "$cfg" > "$e/config.diff" || test "$?" = 1
args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=ccache clang" LD=ld.lld HOSTLD=ld.lld O=out)
make "${args[@]}" gki_defconfig 2>&1 | tee "$e/config.log"
cp out/.config "$e/final.config"
python3 "$root/scripts/check-oem118-memory.py" "$e/final.config" "$profile" | tee "$e/memory-validation.txt"
make "${args[@]}" savedefconfig 2>&1 | tee "$e/savedefconfig.log"
diff -u "$cfg" out/defconfig > "$e/savedefconfig.diff" || { cat "$e/savedefconfig.diff"; exit 1; }
endstage
stage compile
if [[ "$mode" == debug ]]; then
 make "${args[@]}" V=1 -j"$(nproc)" Image modules 2>&1 | tee "$e/build.log"
else
 make "${args[@]}" -j"$(nproc)" Image 2>&1 | tee "$e/build.log"
fi
test -s out/arch/arm64/boot/Image
mkdir -p "$root/outputs"
cp out/arch/arm64/boot/Image "$root/outputs/Image"
sha256sum "$root/outputs/Image" > "$e/Image.sha256"
bash scripts/extract-ikconfig "$root/outputs/Image" > "$e/image.config"
python3 "$root/scripts/check-oem118-memory.py" "$e/image.config" "$profile" > "$e/image-validation.txt"
for f in Module.symvers System.map modules.order modules.builtin; do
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
