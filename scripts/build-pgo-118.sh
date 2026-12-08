#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
phase="${1:?train, optimize or replay-18}"
case "$phase" in train|optimize|replay-18) ;; *) exit 2;; esac
e="$root/pgo-evidence"
w="$root/pgo-work"
mkdir -p "$e" "$w"
stage=prepare
start=$SECONDS
trap 'rc=$?; printf "%s\t%s\t%s\n" "$stage" "$rc" "$((SECONDS-start))" > "$e/exit.tsv"; df -h > "$e/disk-final.txt"; exit "$rc"' EXIT
if [[ "$phase" == replay-18 ]]; then
 stage=replay-artifact
 archive="$root/pgo-replay/clang-lld-pgo.tar.zst"
 # Independently verified archive from this repository's successful run 48113896999.
 # Never trust the checksum file shipped alongside its own candidate.
 printf '%s  %s\n' ab6615a62c46291ff5d1fc7ee5d2006c5079cd1f79edaa2c236a8614c5d9d829 "$archive" |
   sha256sum -c > "$e/replay-archive-validation.txt"
 export CHARON_CLANG_MAJOR=18 CCACHE_DISABLE=1
else
 export CHARON_CLANG_MAJOR=19
fi
stage=prepare
bash "$root/scripts/prepare-fast-118.sh" "$w" "$e"
bootstrap="$(cat "$w/compiler-bindir")"
export PATH="$bootstrap:$w/build-tools/bin:$w/build-tools/path/linux-x86:$PATH"
"$bootstrap/clang" --version | tee "$e/bootstrap.txt"
if [[ "$phase" != replay-18 ]]; then
 grep -q b3a530ec6537146650e42be89f1089e9a3588460 "$e/bootstrap.txt"
 test -x "$bootstrap/llvm-profdata"
 test -x "$bootstrap/ld.lld"
 stage=llvm-source
 git init -q "$w/llvm-source"
 git -C "$w/llvm-source" remote add origin https://android.googlesource.com/toolchain/llvm-project
 git -C "$w/llvm-source" fetch --depth=1 --filter=blob:none origin b3a530ec6537146650e42be89f1089e9a3588460
 git -C "$w/llvm-source" checkout -q --detach FETCH_HEAD
 test "$(git -C "$w/llvm-source" rev-parse HEAD)" = b3a530ec6537146650e42be89f1089e9a3588460
 git -C "$w/llvm-source" rev-parse HEAD HEAD^{tree} > "$e/llvm-source.txt"
 test "$(git -C "$w/llvm-source" rev-parse HEAD^{tree})" = 391201a1ef81e19a21483dae831b7bce79ca51f7
fi
jobs="$(nproc)"
common=(-G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_C_COMPILER=$bootstrap/clang" "-DCMAKE_CXX_COMPILER=$bootstrap/clang++" -DLLVM_ENABLE_LLD=ON "-DLLVM_ENABLE_PROJECTS=clang;lld" "-DLLVM_TARGETS_TO_BUILD=ARM;AArch64;X86" -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_ENABLE_ASSERTIONS=OFF -DLLVM_PARALLEL_LINK_JOBS=1 -DLLVM_BUILD_RUNTIME=OFF)
export KBUILD_BUILD_USER=charon KBUILD_BUILD_HOST=ci KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='Wed Aug 26 16:57:22 UTC 2026'
# Keep all ancillary tools identical, without ccache. Use each candidate compiler and linker by absolute path.
kernel() {
 local label="$1" bindir="$2" profile="$3" output="$w/kernel-$1"
 local cfg="$w/common/arch/arm64/configs/gki_defconfig"
 cp "$w/original.config" "$cfg"
 python3 "$root/scripts/configure-memory-118.py" "$cfg" "$profile"
 local -a args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=$bindir/clang" "LD=$bindir/ld.lld" "HOSTCC=$bindir/clang" "HOSTCXX=$bindir/clang++" "HOSTLD=$bindir/ld.lld" "O=$output")
 cd "$w/common"
 test ! -e "$output"
 make "${args[@]}" gki_defconfig > "$e/$label-config.log" 2>&1
 cp "$output/.config" "$e/$label.config"
 python3 "$root/scripts/check-oem118-memory.py" "$e/$label.config" "$profile" > "$e/$label-config-validation.txt"
 make "${args[@]}" savedefconfig > "$e/$label-savedefconfig.log" 2>&1
 diff -u "$cfg" "$output/defconfig" > "$e/$label-savedefconfig.diff"
 /usr/bin/time -v -o "$e/$label-time.txt" make "${args[@]}" -j"$jobs" Image 2>&1 | tee "$e/$label-build.log"
 test -s "$output/arch/arm64/boot/Image"
 sha256sum "$output/arch/arm64/boot/Image" > "$e/$label-image.sha256"
 stat -c %s "$output/arch/arm64/boot/Image" > "$e/$label-image.bytes"
 test -s "$output/vmlinux.symvers"
 cp "$output/vmlinux.symvers" "$e/$label.symvers"
 bash scripts/extract-ikconfig "$output/arch/arm64/boot/Image" > "$e/$label-image.config"
 python3 "$root/scripts/check-oem118-memory.py" "$e/$label-image.config" "$profile" > "$e/$label-image-validation.txt"
 cd "$root"
 rm -rf "$output"
}
cp "$w/common/arch/arm64/configs/gki_defconfig" "$w/original.config"
if [[ "$phase" == replay-18 ]]; then
 stage=replay-compilers
 candidate="$w/replay-compiler/bin"
 mkdir -p "$w/replay-compiler"
 tar -I zstd --no-same-owner --no-same-permissions -xf "$archive" -C "$w/replay-compiler"
 printf '%s  %s\n' \
   32df9773d486ec07ebc3de59c6376ef3fdd000f44ee3c82c1214febb8f98127b "$candidate/clang" \
   40cdcb64cc1178c45032995267c47de957cfe2d42a4ae94aa8e259a58bb506e0 "$candidate/ld.lld" |
   sha256sum -c > "$e/replay-binaries-validation.txt"
 grep -q 'clang version 18\.' "$e/bootstrap.txt"
 "$candidate/clang" --version > "$e/optimized-clang.txt"
 grep -q 'clang version 19\.' "$e/optimized-clang.txt"
 sha256sum "$bootstrap/clang" "$bootstrap/ld.lld" "$candidate/clang" "$candidate/ld.lld" > "$e/replay-compiler.sha256"
 bash "$root/scripts/check-pgo-targets.sh" "$bootstrap/clang" > "$e/replay-control-targets.txt"
 bash "$root/scripts/check-pgo-targets.sh" "$candidate/clang" > "$e/replay-optimized-targets.txt"
 printf 'control=clang18-r510928\noptimized=clang19-pgo-thinlto-run-48113896999\norder=ABBA\nworkload=cold-make-Image-memory-lz4\ncache=off\n' > "$e/replay-inputs.txt"
 stage=replay-paired
 kernel control-1 "$bootstrap" memory-lz4
 kernel optimized-1 "$candidate" memory-lz4
 kernel optimized-2 "$candidate" memory-lz4
 kernel control-2 "$bootstrap" memory-lz4
 stage=replay-compare
 sha256sum "$e"/{control-1,optimized-1,optimized-2,control-2}.symvers > "$e/replay-symvers.sha256"
 python3 "$root/scripts/compare-pgo-118.py" "$e" | tee "$e/comparison.json"
 for trial in optimized-1 optimized-2 control-2; do
   cmp "$e/control-1.symvers" "$e/$trial.symvers"
 done
elif [[ "$phase" == train ]]; then
 stage=instrumented
 # Reuse the matching Android Clang as bootstrap, but compile new instrumented host binaries from source.
 cmake -S "$w/llvm-source/llvm" -B "$w/instrumented" "${common[@]}" -DLLVM_BUILD_INSTRUMENTED=IR 2>&1 | tee "$e/cmake-instrumented.log"
 /usr/bin/time -v -o "$e/instrumented-time.txt" cmake --build "$w/instrumented" --parallel "$jobs" --target clang lld clang-resource-headers 2>&1 | tee "$e/instrumented-build.log"
 stage=instrumented-targets
 bash "$root/scripts/check-pgo-targets.sh" "$w/instrumented/bin/clang" 2>&1 | tee "$e/instrumented-targets.txt"
 stage=train-kernel
 mkdir -p "$w/profiles"
 export LLVM_PROFILE_FILE="$w/profiles/%4m.profraw"
 kernel training "$w/instrumented/bin" stock
 unset LLVM_PROFILE_FILE
 stage=merge-profile
 find "$w/profiles" -type f -name '*.profraw' -size +0c > "$e/profile-inputs.txt"
 test -s "$e/profile-inputs.txt"
 mkdir -p "$root/pgo-profile"
 "$bootstrap/llvm-profdata" merge -f "$e/profile-inputs.txt" -o "$root/pgo-profile/kernel.profdata"
 test -s "$root/pgo-profile/kernel.profdata"
 "$bootstrap/llvm-profdata" show "$root/pgo-profile/kernel.profdata" > "$e/profile-summary.txt"
 (cd "$root/pgo-profile"; sha256sum kernel.profdata > SHA256SUMS)
else
 stage=profile-check
 (cd "$root/pgo-profile"; sha256sum -c SHA256SUMS)
 stage=optimized
 cmake -S "$w/llvm-source/llvm" -B "$w/optimized" "${common[@]}" -DLLVM_ENABLE_LTO=Thin "-DLLVM_PROFDATA_FILE=$root/pgo-profile/kernel.profdata" 2>&1 | tee "$e/cmake-optimized.log"
 /usr/bin/time -v -o "$e/optimized-time.txt" cmake --build "$w/optimized" --parallel "$jobs" --target clang lld clang-resource-headers 2>&1 | tee "$e/optimized-build.log"
 stage=optimized-targets
 bash "$root/scripts/check-pgo-targets.sh" "$w/optimized/bin/clang" 2>&1 | tee "$e/optimized-targets.txt"
 "$w/optimized/bin/clang" --version > "$e/optimized-clang.txt"
 sha256sum "$w/optimized/bin/clang" "$w/optimized/bin/ld.lld" > "$e/optimized-compiler.sha256"
 stage=paired-test
 # Use a different configuration from training, with the same profile for both sides.
 # Reverse order on the repeat to reduce order/thermal effects.
 kernel control-1 "$bootstrap" memory-lz4
 kernel optimized-1 "$w/optimized/bin" memory-lz4
 kernel optimized-2 "$w/optimized/bin" memory-lz4
 kernel control-2 "$bootstrap" memory-lz4
 python3 "$root/scripts/compare-pgo-118.py" "$e" | tee "$e/comparison.json"
 stage=package
 mkdir -p "$root/pgo-candidate"
 # Stage the newly built tools and resource headers, preserving symlinks.
 tar -I 'zstd -T2 -3' -cf "$root/pgo-candidate/clang-lld-pgo.tar.zst" -C "$w/optimized" bin lib/clang
 cp "$w/llvm-source/LICENSE.TXT" "$root/pgo-candidate/"
 (cd "$root/pgo-candidate"; sha256sum clang-lld-pgo.tar.zst > SHA256SUMS)
fi
stage=complete
