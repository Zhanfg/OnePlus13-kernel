#!/usr/bin/env bash
# Exercise pinned BOLT tools against the PGO compiler without rebuilding either.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
phase="${1:-smoke}"
case "$phase" in smoke|train) ;; *) exit 2;; esac
e="$root/bolt-instrument-evidence"
mkdir -p "$e"
w="$(mktemp -d)"
stage=inputs
sampler=
trap 'rc=$?; printf "%s\t%s\n" "$stage" "$rc" > "$e/exit.tsv"; if [[ -n "$sampler" ]]; then kill "$sampler" 2>/dev/null || true; wait "$sampler" 2>/dev/null || true; fi; rm -rf -- "$w"; exit "$rc"' EXIT
export LC_ALL=C
tools="$root/bolt-host-input"
pgo="$root/pgo20-input"
expected=b718bcaf8c198c82f3021447d943401e3ab5bd54
tree=2e329bf0c089fef905d01851e016f8f884b3e805
printf '%s\n' "$expected" "$tree" | diff - "$tools/llvm-source.txt"
printf '%s  %s\n' 8f72287aacd492a17b272384b25c09ed8db6d060676d89f7b9e90611ebb3c456 "$tools/bolt-host-tools.tar.zst" | sha256sum -c
(cd "$pgo"; sha256sum -c SHA256SUMS)
printf '%s  %s\n' bd8f7db1cffa3decd5801976fdace3d29b331713604851a1be754944f272f827 "$pgo/clang-lld-pgo.tar.zst" | sha256sum -c
sha256sum "$pgo/clang-lld-pgo.tar.zst" "$tools/bolt-host-tools.tar.zst" > "$e/inputs.sha256"
mkdir "$w/tools" "$w/pgo" "$w/profiles"
tar --zstd --no-same-owner --no-same-permissions -xf "$tools/bolt-host-tools.tar.zst" -C "$w/tools"
tar --zstd --no-same-owner --no-same-permissions -xf "$pgo/clang-lld-pgo.tar.zst" -C "$w/pgo"
bolt="$w/tools/bin/llvm-bolt"
merge="$w/tools/bin/merge-fdata"
test -s "$w/tools/lib/libbolt_rt_instr.a"
"$bolt" --version > "$e/llvm-bolt-version.txt"
grep -Fx "BOLT revision $expected" "$e/llvm-bolt-version.txt"
sample_resources() {
    local ts key value fields
    while :; do
        ts="$(date -u +%FT%TZ)"
        fields="$(awk '/^(MemAvailable|SwapFree):/ {printf "%s%sKiB ", $1, $2}' /proc/meminfo)"
        for key in memory.current memory.max memory.events; do
            if [[ -r "/sys/fs/cgroup/$key" ]]; then
                value="$(tr '\n' ',' < "/sys/fs/cgroup/$key")"
                fields+="$key=$value "
            fi
        done
        printf 'BOLT_RESOURCES %s %s\n' "$ts" "$fields"
        sleep 5
    done
}
sample_resources > >(tee "$e/resources.log") &
sampler=$!
stage=relocations
for name in clang ld.lld; do
    original="$(realpath "$w/pgo/bin/$name")"
    case "$original" in "$w/pgo/bin/"*) ;; *) exit 2;; esac
    readelf -h "$original" > "$e/$name-elf.txt"
    readelf -SW "$original" > "$e/$name-sections.txt"
    grep -Eq '[[:space:]]\.rela\.text[[:space:]]' "$e/$name-sections.txt"
done
for name in clang ld.lld; do
    stage="instrument-$name"
    original="$(realpath "$w/pgo/bin/$name")"
    mkdir "$w/$name"
    instrumented="$w/$name/$name"
    /usr/bin/time -v -o "$e/$name-time.txt" timeout --kill-after=15s 8m "$bolt" "$original" -o "$instrumented" \
      --no-threads --sequential-disassembly --instrument --instrumentation-file="$w/profiles/$name.fdata" \
      --instrumentation-file-append-pid --instrumentation-binpath="$instrumented" 2>&1 | tee "$e/$name-instrument.log"
    test -x "$instrumented"
done
if [[ "$phase" == smoke ]]; then
stage=smoke
printf '%s\n' 'int charon_bolt_smoke(void) { return 42; }' > "$w/smoke.c"
timeout 30s "$w/clang/clang" --target=aarch64-linux-gnu -O2 -ffreestanding -fno-stack-protector -c "$w/smoke.c" -o "$w/smoke.o"
# Pinned LLD normally exits early without running process destructors.
# Take its one-iteration normal-exit path only during profile collection.
LLD_IN_TEST=1 timeout 30s "$w/ld.lld/ld.lld" -m aarch64elf -e charon_bolt_smoke "$w/smoke.o" -o "$w/smoke.elf"
readelf -hs "$w/smoke.elf" > "$e/arm64-smoke-elf.txt"
grep -Eq 'Machine:[[:space:]]+AArch64' "$e/arm64-smoke-elf.txt"
grep -q 'charon_bolt_smoke' "$e/arm64-smoke-elf.txt"
else

stage=prepare-kernel
export CHARON_BATCH=stock CHARON_CLANG_MAJOR=20 CCACHE_DISABLE=1
export KBUILD_BUILD_USER=charon KBUILD_BUILD_HOST=ci KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='Wed Aug 26 16:57:22 UTC 2026'
bash "$root/scripts/prepare-fast-118.sh" "$w/kernel" "$e"
bootstrap="$(cat "$w/kernel/compiler-bindir")"
export PATH="$bootstrap:$w/kernel/build-tools/bin:$w/kernel/build-tools/path/linux-x86:$PATH"
common="$w/kernel/common"
patch="$root/tooling/abi/0001-counted-by-genksyms-experiment.patch"
(cd "$common"; git apply --check "$patch"; git apply "$patch")
sha256sum "$patch" > "$e/annotation.sha256"
ln -s "$w/pgo/lib" "$w/lib"
export BASE_CLANG="$w/pgo/bin/clang" BASE_LLD="$w/pgo/bin/ld.lld"
export TRAIN_CLANG="$w/clang/clang" TRAIN_LLD="$w/ld.lld/ld.lld"
export BOLT_TRAIN_EVENTS="$e/training-invocations.tsv"
mkdir "$w/wrappers"
cat > "$w/wrappers/clang" <<'WRAPPER'
#!/usr/bin/env bash
set -eu
compile=0
for arg; do [[ "$arg" != -c ]] || compile=1; done
if (( compile )); then
    for arg; do
        arg_no_search="/${arg#/}"
        case "$arg_no_search" in
            */init/main.c|*/mm/page_alloc.c|*/fs/namei.c|*/kernel/sched/core.c|*/net/ipv4/tcp.c|*/drivers/interconnect/core.c|*/io_uring/uring_cmd.c)
                printf 'clang\t%s\n' "$arg" >> "$BOLT_TRAIN_EVENTS"
                exec "$TRAIN_CLANG" "$@";;
        esac
    done
fi
exec "$BASE_CLANG" "$@"
WRAPPER
cat > "$w/wrappers/ld.lld" <<'WRAPPER'
#!/usr/bin/env bash
set -eu
previous=
for arg; do
    if [[ "$previous" == -o ]]; then
        case "${arg##*/}" in
            vmlinux|vmlinux.o|.tmp_vmlinux*)
                printf 'ld.lld\t%s\n' "${arg##*/}" >> "$BOLT_TRAIN_EVENTS"
                LLD_IN_TEST=1 exec "$TRAIN_LLD" "$@";;
        esac
    fi
    previous="$arg"
done
exec "$BASE_LLD" "$@"
WRAPPER
chmod +x "$w/wrappers/"*
python3 "$root/scripts/configure-memory-118.py" "$common/arch/arm64/configs/gki_defconfig" stock
args=(-C "$common" ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- "HOSTCC=$BASE_CLANG" "HOSTCXX=$w/pgo/bin/clang++" "HOSTLD=$BASE_LLD")
stage=compile-training
make "${args[@]}" "O=$w/objects" "CC=$w/wrappers/clang" "LD=$BASE_LLD" gki_defconfig > "$e/clang-config.log" 2>&1
cp "$w/objects/.config" "$e/clang-training.config"
/usr/bin/time -v -o "$e/clang-training.time" timeout --kill-after=25s 10m make "${args[@]}" "O=$w/objects" "CC=$w/wrappers/clang" "LD=$BASE_LLD" -j2 init/main.o mm/page_alloc.o fs/namei.o kernel/sched/core.o net/ipv4/tcp.o drivers/interconnect/core.o io_uring/uring_cmd.o 2>&1 | tee "$e/clang-training.log"
test "$(awk -F '\t' '$1=="clang"{print $2}' "$BOLT_TRAIN_EVENTS" | sort -u | wc -l)" = 7
stage=link-training
make "${args[@]}" "O=$w/image" "CC=$BASE_CLANG" "LD=$w/wrappers/ld.lld" gki_defconfig > "$e/link-config.log" 2>&1
cmp "$e/clang-training.config" "$w/image/.config"
python3 "$root/scripts/check-oem118-memory.py" "$w/image/.config" stock > "$e/training-config-check.txt"
/usr/bin/time -v -o "$e/link-training.time" timeout --kill-after=25s 55m make "${args[@]}" "O=$w/image" "CC=$BASE_CLANG" "LD=$w/wrappers/ld.lld" -j2 Image 2>&1 | tee "$e/link-training.log"
test -s "$w/image/arch/arm64/boot/Image"
test -s "$w/image/vmlinux.symvers"
grep -Fx "$(printf 'ld.lld\tvmlinux')" "$BOLT_TRAIN_EVENTS"
sha256sum "$w/image/arch/arm64/boot/Image" "$w/image/vmlinux.symvers" > "$e/training-build.sha256"
fi
stage=merge
shopt -s nullglob
mkdir "$w/merged"
for name in clang ld.lld; do
    profiles=("$w/profiles/$name.fdata"*)
    if (( ${#profiles[@]} == 0 || ${#profiles[@]} > 32 )); then
        printf 'unexpected BOLT runtime profile count: %s\n' "$name" >&2
        exit 1
    fi
    for p in "${profiles[@]}"; do
        if [[ ! -s "$p" ]]; then
            printf 'empty BOLT runtime profile: %s\n' "$name" >&2
            exit 1
        fi
    done
    timeout --kill-after=10s 2m "$merge" "${profiles[@]}" > "$w/merged/$name.fdata" 2> "$e/$name-merge.log"
    test -s "$w/merged/$name.fdata"
    printf '%s\t%s\t%s\n' "$name" "${#profiles[@]}" "$(stat -c %s "$w/merged/$name.fdata")"
done > "$e/$phase-profiles.tsv"
if [[ "$phase" == train ]]; then
    stage=package
    mkdir "$root/bolt-training-profiles"
    tar -I 'zstd -T1 -3' -cf "$root/bolt-training-profiles/profiles.tar.zst" -C "$w/merged" clang.fdata ld.lld.fdata
    cp "$e/inputs.sha256" "$e/common.sha" "$e/common-tree.expected" "$e/annotation.sha256" "$e/train-profiles.tsv" "$root/bolt-training-profiles/"
    (cd "$root/bolt-training-profiles"; sha256sum profiles.tar.zst > SHA256SUMS)
fi
stage=complete
