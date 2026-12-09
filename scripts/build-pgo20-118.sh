#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
phase="${1:?train, optimize, bolt, replay19 replaybolt, or reprobolt}"
case "$phase" in train|optimize|bolt|replay19|replaybolt|reprobolt) ;; *) exit 2;; esac
e="$root/pgo-evidence"
w="$root/pgo-work"
mkdir -p "$e" "$w"
stage=prepare
start=$SECONDS
repro_key_dir=
trap 'rc=$?; if [[ -n "$repro_key_dir" ]]; then rm -rf -- "$repro_key_dir" "$w/kernel-repro-fixed"; fi; printf "%s\t%s\t%s\n" "$stage" "$rc" "$((SECONDS-start))" > "$e/exit.tsv"; df -h > "$e/disk-final.txt"; exit "$rc"' EXIT
export CHARON_CLANG_MAJOR=20 CCACHE_DISABLE=1
if [[ "$phase" == replaybolt || "$phase" == reprobolt ]]; then unset LLD_IN_TEST; fi
stage=prepare
bash "$root/scripts/prepare-fast-118.sh" "$w" "$e"
bootstrap="$(cat "$w/compiler-bindir")"
export PATH="$bootstrap:$w/build-tools/bin:$w/build-tools/path/linux-x86:$PATH"
"$bootstrap/clang" --version | tee "$e/bootstrap.txt"
grep -q b718bcaf8c198c82f3021447d943401e3ab5bd54 "$e/bootstrap.txt"
test -x "$bootstrap/llvm-profdata"
test -x "$bootstrap/ld.lld"
stage=source-compatibility
(cd "$w/common"; git apply --check "$root/tooling/abi/0001-counted-by-genksyms-experiment.patch"; git apply "$root/tooling/abi/0001-counted-by-genksyms-experiment.patch")
cp "$root/tooling/abi/0001-counted-by-genksyms-experiment.patch" "$e/annotation.patch"
if [[ "$phase" != replay19 && "$phase" != replaybolt && "$phase" != reprobolt ]]; then
 stage=llvm-source
 git init -q "$w/llvm-source"
 git -C "$w/llvm-source" remote add origin https://android.googlesource.com/toolchain/llvm-project
 git -C "$w/llvm-source" fetch --depth=1 --filter=blob:none origin b718bcaf8c198c82f3021447d943401e3ab5bd54
 git -C "$w/llvm-source" checkout -q --detach FETCH_HEAD
 test "$(git -C "$w/llvm-source" rev-parse HEAD)" = b718bcaf8c198c82f3021447d943401e3ab5bd54
 git -C "$w/llvm-source" rev-parse HEAD HEAD^{tree} > "$e/llvm-source.txt"
 test "$(git -C "$w/llvm-source" rev-parse HEAD^{tree})" = 2e329bf0c089fef905d01851e016f8f884b3e805
fi
jobs="$(nproc)"
if [[ "$phase" == bolt ]]; then
 # Keep the hosted runner responsive during potentially memory-heavy tool builds.
 (( jobs <= 2 )) || jobs=2
 printf 'BOLT lane parallelism: %s\n' "$jobs" | tee "$e/bolt-parallelism.txt"
fi
common=(-G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_C_COMPILER=$bootstrap/clang" "-DCMAKE_CXX_COMPILER=$bootstrap/clang++" -DLLVM_ENABLE_LLD=ON "-DLLVM_ENABLE_PROJECTS=clang;lld" "-DLLVM_TARGETS_TO_BUILD=ARM;AArch64;X86" -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_ENABLE_ASSERTIONS=OFF -DLLVM_PARALLEL_LINK_JOBS=1 -DLLVM_BUILD_RUNTIME=OFF)
export KBUILD_BUILD_USER=charon KBUILD_BUILD_HOST=ci KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='Wed Aug 26 16:57:22 UTC 2026'
# Keep all ancillary tools identical, without ccache. Use each candidate compiler and linker by absolute path.
kernel() {
 local label="$1" bindir="$2" profile="$3" output="$w/kernel-$1"
 local cfg="$w/common/arch/arm64/configs/gki_defconfig"
 if [[ "$phase" == reprobolt ]]; then
  output="$w/kernel-repro-fixed"
 fi
 cp "$w/original.config" "$cfg"
 python3 "$root/scripts/configure-memory-118.py" "$cfg" "$profile"
 local -a args=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=$bindir/clang" "LD=$bindir/ld.lld" "HOSTCC=$bindir/clang" "HOSTCXX=$bindir/clang++" "HOSTLD=$bindir/ld.lld" "O=$output")
 cd "$w/common"
 test ! -e "$output"
 make "${args[@]}" gki_defconfig > "$e/$label-config.log" 2>&1
 make "${args[@]}" savedefconfig > "$e/$label-savedefconfig.log" 2>&1
 diff -u "$cfg" "$output/defconfig" > "$e/$label-savedefconfig.diff"
 if [[ "$phase" == reprobolt ]]; then
  # A supplied path skips Kbuild's default key generation, which may
  # regenerate certs/signing_key.pem after a clean output-directory build.
  local key="$repro_key_dir/active.pem"
  if [[ "$label" != fixed-key ]]; then
   (
    umask 077
    cd "$repro_key_dir"
    openssl req -new -x509 -nodes -sha256 -days 1 -batch -newkey rsa:2048 \
     -subj '/CN=Charon disposable build reproducibility control/' \
     -keyout active.key -out active.crt 2>openssl.log
    cat active.crt active.key > active.pem
    rm -f active.key
   )
  fi
  test -s "$key"
  scripts/config --file "$output/.config" --set-str MODULE_SIG_KEY "$key"
  make "${args[@]}" olddefconfig > "$e/$label-key-config.log" 2>&1
  grep -Fxq "CONFIG_MODULE_SIG_KEY=\"$key\"" "$output/.config"
 fi
 cp "$output/.config" "$e/$label.config"
 python3 "$root/scripts/check-oem118-memory.py" "$e/$label.config" "$profile" > "$e/$label-config-validation.txt"
 /usr/bin/time -v -o "$e/$label-time.txt" make "${args[@]}" -j"$jobs" Image 2>&1 | tee "$e/$label-build.log"
 test -s "$output/arch/arm64/boot/Image"
 sha256sum "$output/arch/arm64/boot/Image" > "$e/$label-image.sha256"
 stat -c %s "$output/arch/arm64/boot/Image" > "$e/$label-image.bytes"
 test -s "$output/vmlinux.symvers"
 cp "$output/vmlinux.symvers" "$e/$label.symvers"
 bash scripts/extract-ikconfig "$output/arch/arm64/boot/Image" > "$e/$label-image.config"
 python3 "$root/scripts/check-oem118-memory.py" "$e/$label-image.config" "$profile" > "$e/$label-image-validation.txt"
 if [[ "$phase" == reprobolt ]]; then
  grep -Fxq "CONFIG_MODULE_SIG_KEY=\"$repro_key_dir/active.pem\"" "$e/$label-image.config"
  grep -qx 'CONFIG_MODULE_SIG=y' "$output/.config"
  grep -qx 'CONFIG_MODULE_SIG_ALL=y' "$output/.config"
  test -s "$output/certs/signing_key.x509"
  sha256sum "$output/certs/signing_key.x509" | cut -d ' ' -f1 > "$e/$label-public-cert.sha256"
  openssl x509 -in "$repro_key_dir/active.crt" -outform DER | sha256sum | cut -d ' ' -f1 > "$e/$label-input-public-cert.sha256"
  cmp "$e/$label-input-public-cert.sha256" "$e/$label-public-cert.sha256"
  python3 "$root/scripts/hash-bolt-kernel-sections.py" "$output/vmlinux" > "$e/$label-sections.json"
 fi
 if [[ "$phase" == replaybolt ]]; then
  local type
  grep -qx 'CONFIG_DEBUG_INFO_BTF=y' "$output/.config"
  for type in task_struct mm_struct sk_buff bio net_device module; do
   pahole -F btf -C "$type" "$output/vmlinux" > "$e/$label-$type.layout"
   grep -Eq "^struct $type[[:space:]]*\\{" "$e/$label-$type.layout"
   grep -Eq 'size: [1-9][0-9]*' "$e/$label-$type.layout"
  done
 fi
 cd "$root"
 rm -rf "$output"
}
cp "$w/common/arch/arm64/configs/gki_defconfig" "$w/original.config"
unpack20() {
 local dir="$1"
 (cd "$root/pgo20-input"; sha256sum -c SHA256SUMS)
 mkdir -p "$dir"
 tar -I zstd --no-same-owner --no-same-permissions -xf "$root/pgo20-input/clang-lld-pgo.tar.zst" -C "$dir"
 test -x "$dir/bin/clang" && test -x "$dir/bin/ld.lld"
 "$dir/bin/clang" --version | tee "$e/pgo20-clang.txt"
 grep -q 'clang version 20\.' "$e/pgo20-clang.txt"
 bash "$root/scripts/check-pgo-targets.sh" "$dir/bin/clang" > "$e/pgo20-targets.txt"
}
if [[ "$phase" == replay19 ]]; then
 stage=replay-compilers
 unpack20 "$w/replay20"
 archive="$root/pgo19-input/clang-lld-pgo.tar.zst"
 printf '%s  %s\n' ab6615a62c46291ff5d1fc7ee5d2006c5079cd1f79edaa2c236a8614c5d9d829 "$archive" | sha256sum -c
 mkdir -p "$w/replay19"
 tar -I zstd --no-same-owner --no-same-permissions -xf "$archive" -C "$w/replay19"
 printf '%s  %s\n' 32df9773d486ec07ebc3de59c6376ef3fdd000f44ee3c82c1214febb8f98127b "$w/replay19/bin/clang" 40cdcb64cc1178c45032995267c47de957cfe2d42a4ae94aa8e259a58bb506e0 "$w/replay19/bin/ld.lld" | sha256sum -c
 bash "$root/scripts/check-pgo-targets.sh" "$w/replay19/bin/clang" > "$e/pgo19-targets.txt"
 sha256sum "$w/replay19/bin/clang" "$w/replay19/bin/ld.lld" "$w/replay20/bin/clang" "$w/replay20/bin/ld.lld" > "$e/replay-compiler.sha256"
 stage=replay-paired
 kernel control-1 "$w/replay19/bin" memory-lz4
 kernel optimized-1 "$w/replay20/bin" memory-lz4
 kernel optimized-2 "$w/replay20/bin" memory-lz4
 kernel control-2 "$w/replay19/bin" memory-lz4
 python3 "$root/scripts/compare-pgo20-118.py" "$e" --cross-version | tee "$e/comparison.json"
 for trial in optimized-1 optimized-2 control-2; do cmp "$e/control-1.symvers" "$e/$trial.symvers"; done
elif [[ "$phase" == replaybolt ]]; then
 stage=replay-bolt-inputs
 archive="$root/pgo20-input/clang-lld-pgo.tar.zst"
 printf '%s  %s\n' bd8f7db1cffa3decd5801976fdace3d29b331713604851a1be754944f272f827 "$archive" | sha256sum -c
 unpack20 "$w/replay20"
 (cd "$root/pgo20-bolt-input"; sha256sum -c SHA256SUMS)
 mkdir -p "$w/replaybolt"
 tar -I zstd --no-same-owner --no-same-permissions -xf "$root/pgo20-bolt-input/clang-lld-bolt.tar.zst" -C "$w/replaybolt"
 printf '%s  %s\n' \
  fa87d73377732dca3506516937e376ec222d0a49fa6b6e783431cb332d8bec4d "$w/replaybolt/bin/clang" \
  22838fb45e29e9aad577ac5e9264da1a29bf47e667fd1e4a62aa722f452053b8 "$w/replaybolt/bin/ld.lld" | sha256sum -c
 sha256sum "$w/replay20/bin/clang" "$w/replay20/bin/ld.lld" "$w/replaybolt/bin/clang" "$w/replaybolt/bin/ld.lld" > "$e/replay-compiler.sha256"
 sha256sum "$archive" "$root/pgo20-bolt-input/clang-lld-bolt.tar.zst" > "$e/replay-archives.sha256"
 "$w/replaybolt/bin/clang" --version > "$e/replay-bolt-clang.txt"
 "$w/replaybolt/bin/ld.lld" --version > "$e/replay-bolt-lld.txt"
 bash "$root/scripts/check-pgo-targets.sh" "$w/replaybolt/bin/clang" > "$e/replay-bolt-targets.txt"
 pahole --version > "$e/replay-pahole.txt"
 printf '%s\n' control-1 optimized-1 optimized-2 control-2 > "$e/trial-order.txt"
 printf 'jobs=%s ccache=disabled source_config=memory-lz4\n' "$jobs" > "$e/trial-settings.txt"
 stage=control-1
 kernel control-1 "$w/replay20/bin" memory-lz4
 stage=optimized-1
 kernel optimized-1 "$w/replaybolt/bin" memory-lz4
 stage=optimized-2
 kernel optimized-2 "$w/replaybolt/bin" memory-lz4
 stage=control-2
 kernel control-2 "$w/replay20/bin" memory-lz4
 stage=replay-bolt-compare
 python3 "$root/scripts/compare-pgo20-118.py" "$e" | tee "$e/comparison.json"
 for trial in optimized-1 optimized-2 control-2; do
  cmp "$e/control-1.symvers" "$e/$trial.symvers"
  cmp "$e/control-1-image.config" "$e/$trial-image.config"
  for type in task_struct mm_struct sk_buff bio net_device module; do
   diff -u "$e/control-1-$type.layout" "$e/$trial-$type.layout"
  done
 done
 python3 - "$e" <<'PYREPRO'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
def digest(n):
    return (root / (n + "-image.sha256")).read_text().split()[0]
report = {"same_trial_variant_image_hash": {
    "pgo": digest("control-1") == digest("control-2"),
    "bolt": digest("optimized-1") == digest("optimized-2"),
}, "image_hashes": {n: digest(n) for n in ("control-1", "optimized-1", "optimized-2", "control-2")},
    "sampled_btf_layouts_equal": True,
    "full_kmi_or_device_validated": False}
(root / "reproducibility.json").write_text(json.dumps(report, indent=2) + "\n")
PYREPRO
elif [[ "$phase" == reprobolt ]]; then
 stage=repro-bolt-inputs
 (cd "$root/pgo20-bolt-input"; sha256sum -c SHA256SUMS)
 mkdir -p "$w/reprobolt"
 tar -I zstd --no-same-owner --no-same-permissions -xf "$root/pgo20-bolt-input/clang-lld-bolt.tar.zst" -C "$w/reprobolt"
 printf '%s  %s\n' \
  fa87d73377732dca3506516937e376ec222d0a49fa6b6e783431cb332d8bec4d "$w/reprobolt/bin/clang" \
  22838fb45e29e9aad577ac5e9264da1a29bf47e667fd1e4a62aa722f452053b8 "$w/reprobolt/bin/ld.lld" | sha256sum -c
 repro_key_dir="$(mktemp -d "$w/repro-key.XXXXXX")"
 for trial in fresh-key-1 fixed-key fresh-key-2; do
  stage="repro-$trial"
  kernel "$trial" "$w/reprobolt/bin" memory-lz4
 done
 stage=repro-report
 for trial in fixed-key fresh-key-2; do
  cmp "$e/fresh-key-1-image.config" "$e/$trial-image.config"
  cmp "$e/fresh-key-1.symvers" "$e/$trial.symvers"
 done
 python3 "$root/scripts/hash-bolt-kernel-sections.py" --compare "$e" > "$e/key-control-reproducibility.json"
elif [[ "$phase" == bolt ]]; then
 stage=bolt-tools
 printf 'BOLT stage: %s\n' "$stage"
 unpack20 "$w/pgo20"
 # BOLT executable/runtime built from the exact same LLVM revision, not a different system package.
 cmake -S "$w/llvm-source/llvm" -B "$w/bolt-tools" -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_C_COMPILER=$bootstrap/clang" "-DCMAKE_CXX_COMPILER=$bootstrap/clang++" -DLLVM_ENABLE_LLD=ON -DLLVM_ENABLE_PROJECTS=bolt -DLLVM_TARGETS_TO_BUILD=X86 -DBOLT_ENABLE_RUNTIME=ON -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_PARALLEL_LINK_JOBS=1 2>&1 | tee "$e/bolt-cmake.log"
 /usr/bin/time -v -o "$e/bolt-tools-time.txt" cmake --build "$w/bolt-tools" --parallel "$jobs" --target llvm-bolt merge-fdata bolt_rt 2>&1 | tee "$e/bolt-tools-build.log"
 bolt="$w/bolt-tools/bin/llvm-bolt"
 merge="$w/bolt-tools/bin/merge-fdata"
 test -x "$bolt" && test -x "$merge" && test -s "$w/bolt-tools/lib/libbolt_rt_instr.a"
 "$bolt" --version | tee "$e/bolt-version.txt"
 stage=bolt-instrument
 printf 'BOLT stage: %s\n' "$stage"
 cp -a "$w/pgo20" "$w/bolt-clang-train"
 cp -a "$w/pgo20" "$w/bolt-lld-train"
 cp -a "$w/pgo20" "$w/bolt-optimized"
 mkdir -p "$w/bolt-profiles"
 for spec in clang:bolt-clang-train ld.lld:bolt-lld-train; do
  name="${spec%%:*}"; td="${spec#*:}"
  original="$(realpath "$w/pgo20/bin/$name")"
  target="$(realpath "$w/$td/bin/$name")"
  case "$target" in "$w/$td/bin/"*) ;; *) exit 2;; esac
  readelf -SW "$original" > "$e/$name-sections.txt"
  grep -q '\.rela\.text' "$e/$name-sections.txt"
  "$bolt" "$original" -o "$target.instrumented" --instrument --instrumentation-file="$w/bolt-profiles/$name.fdata" --instrumentation-file-append-pid --instrumentation-binpath="$target" 2>&1 | tee "$e/$name-instrument.log"
  mv "$target.instrumented" "$target"
 done
 stage=bolt-clang-training
 printf 'BOLT stage: %s\n' "$stage"
 # Limit per-process instrumentation profiles to representative real kernel TUs.
 cd "$w/common"
 cp "$w/original.config" arch/arm64/configs/gki_defconfig
 trainout="$w/bolt-train-objects"
 trainbin="$w/bolt-clang-train/bin"
 ka=(ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "CC=$trainbin/clang" "LD=$w/pgo20/bin/ld.lld" "HOSTCC=$w/pgo20/bin/clang" "HOSTCXX=$w/pgo20/bin/clang++" "HOSTLD=$w/pgo20/bin/ld.lld" "O=$trainout")
 make "${ka[@]}" gki_defconfig 2>&1 | tee "$e/bolt-clang-config.log"
 make "${ka[@]}" -j2 init/main.o mm/page_alloc.o fs/namei.o kernel/sched/core.o net/ipv4/tcp.o drivers/interconnect/core.o io_uring/uring_cmd.o 2>&1 | tee "$e/bolt-clang-training.log"
 cd "$root"
 rm -rf "$trainout"
 stage=bolt-lld-training
 printf 'BOLT stage: %s\n' "$stage"
 # Full real Image link using instrumented LLD; clang remains PGO-only.
 kernel bolt-link-training "$w/bolt-lld-train/bin" stock
 stage=bolt-merge-optimize
 printf 'BOLT stage: %s\n' "$stage"
 for name in clang ld.lld; do
  mapfile -d '' -t profiles < <(find "$w/bolt-profiles" -type f -name "$name.fdata*" -size +0c -print0)
  test "${#profiles[@]}" -gt 0
  printf '%s\t%s\n' "$name" "${#profiles[@]}" >> "$e/bolt-profile-counts.tsv"
  "$merge" "${profiles[@]}" > "$e/$name.merged.fdata" 2> "$e/$name-merge.log"
  test -s "$e/$name.merged.fdata"
  original="$(realpath "$w/pgo20/bin/$name")"; target="$(realpath "$w/bolt-optimized/bin/$name")"
  case "$target" in "$w/bolt-optimized/bin/"*) ;; *) exit 2;; esac
  "$bolt" "$original" -o "$target.bolted" -data="$e/$name.merged.fdata" -reorder-blocks=ext-tsp -reorder-functions=hfsort -split-functions -split-all-cold -split-eh -dyno-stats 2>&1 | tee "$e/$name-bolt.log"
  mv "$target.bolted" "$target"
 done
 bash "$root/scripts/check-pgo-targets.sh" "$w/bolt-optimized/bin/clang" > "$e/bolt-targets.txt"
 "$w/bolt-optimized/bin/ld.lld" --version > "$e/bolt-lld-version.txt"
 stage=bolt-paired
 printf 'BOLT stage: %s\n' "$stage"
 kernel control-1 "$w/pgo20/bin" memory-lz4
 kernel optimized-1 "$w/bolt-optimized/bin" memory-lz4
 kernel optimized-2 "$w/bolt-optimized/bin" memory-lz4
 kernel control-2 "$w/pgo20/bin" memory-lz4
 python3 "$root/scripts/compare-pgo20-118.py" "$e" | tee "$e/comparison.json"
 for trial in optimized-1 optimized-2 control-2; do cmp "$e/control-1.symvers" "$e/$trial.symvers"; done
 stage=bolt-package
 printf 'BOLT stage: %s\n' "$stage"
 mkdir -p "$root/pgo20-bolt-candidate"
 tar -I 'zstd -T2 -3' -cf "$root/pgo20-bolt-candidate/clang-lld-bolt.tar.zst" -C "$w/bolt-optimized" bin lib/clang
 cp "$w/llvm-source/LICENSE.TXT" "$root/pgo20-bolt-candidate/"
 (cd "$root/pgo20-bolt-candidate"; sha256sum clang-lld-bolt.tar.zst > SHA256SUMS)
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
 cmake -S "$w/llvm-source/llvm" -B "$w/optimized" "${common[@]}" -DLLVM_ENABLE_LTO=Thin "-DLLVM_PROFDATA_FILE=$root/pgo-profile/kernel.profdata" "-DCMAKE_EXE_LINKER_FLAGS=-Wl,--emit-relocs" 2>&1 | tee "$e/cmake-optimized.log"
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
 python3 "$root/scripts/compare-pgo20-118.py" "$e" | tee "$e/comparison.json"
 for trial in optimized-1 optimized-2 control-2; do cmp "$e/control-1.symvers" "$e/$trial.symvers"; done
 stage=package
 mkdir -p "$root/pgo20-candidate"
 # Stage the newly built tools and resource headers, preserving symlinks.
 tar -I 'zstd -T2 -3' -cf "$root/pgo20-candidate/clang-lld-pgo.tar.zst" -C "$w/optimized" bin lib/clang
 cp "$w/llvm-source/LICENSE.TXT" "$root/pgo20-candidate/"
 (cd "$root/pgo20-candidate"; sha256sum clang-lld-pgo.tar.zst > SHA256SUMS)
fi
stage=complete
