#!/usr/bin/env bash
# Exercise pinned BOLT tools against the PGO compiler without rebuilding either.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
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
stage=smoke
printf '%s\n' 'int charon_bolt_smoke(void) { return 42; }' > "$w/smoke.c"
timeout 30s "$w/clang/clang" --target=aarch64-linux-gnu -O2 -ffreestanding -fno-stack-protector -c "$w/smoke.c" -o "$w/smoke.o"
# Pinned LLD normally exits early without running process destructors.
# Take its one-iteration normal-exit path only during profile collection.
LLD_IN_TEST=1 timeout 30s "$w/ld.lld/ld.lld" -m aarch64elf -e charon_bolt_smoke "$w/smoke.o" -o "$w/smoke.elf"
readelf -hs "$w/smoke.elf" > "$e/arm64-smoke-elf.txt"
grep -Eq 'Machine:[[:space:]]+AArch64' "$e/arm64-smoke-elf.txt"
grep -q 'charon_bolt_smoke' "$e/arm64-smoke-elf.txt"
stage=merge
shopt -s nullglob
for name in clang ld.lld; do
    profiles=("$w/profiles/$name.fdata"*)
    if (( ${#profiles[@]} == 0 )); then
        printf 'missing BOLT runtime profile: %s\n' "$name" >&2
        exit 1
    fi
    for p in "${profiles[@]}"; do
        if [[ ! -s "$p" ]]; then
            printf 'empty BOLT runtime profile: %s\n' "$name" >&2
            exit 1
        fi
    done
    timeout 30s "$merge" "${profiles[@]}" > "$w/$name.merged.fdata" 2> "$e/$name-merge.log"
    test -s "$w/$name.merged.fdata"
    printf '%s\t%s\t%s\n' "$name" "${#profiles[@]}" "$(stat -c %s "$w/$name.merged.fdata")"
done > "$e/smoke-profiles.tsv"
stage=complete
