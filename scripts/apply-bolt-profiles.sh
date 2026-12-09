#!/usr/bin/env bash
# Apply verified training profiles only. Qualification runs separately.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
e="$root/bolt-apply-evidence"
tools="$root/bolt-host-input"
pgo="$root/pgo20-input"
profiles="$root/bolt-profile-input"
w="$(mktemp -d)"
stage=verify
mkdir -p "$e"
trap 'rc=$?; printf "%s\t%s\n" "$stage" "$rc" > "$e/exit.tsv"; rm -rf -- "$w"; exit "$rc"' EXIT
export LC_ALL=C
unset LLD_IN_TEST
expected=b718bcaf8c198c82f3021447d943401e3ab5bd54
tree=2e329bf0c089fef905d01851e016f8f884b3e805
printf '%s\n' "$expected" "$tree" | diff - "$tools/llvm-source.txt"
printf '%s  %s\n' \
    8f72287aacd492a17b272384b25c09ed8db6d060676d89f7b9e90611ebb3c456 "$tools/bolt-host-tools.tar.zst" \
    bd8f7db1cffa3decd5801976fdace3d29b331713604851a1be754944f272f827 "$pgo/clang-lld-pgo.tar.zst" \
    c2ce0f20f11400e47855f486db744eca58e24097b95ef5015bb00804f57f3afd "$profiles/profiles.tar.zst" \
    | sha256sum -c
printf '%s\n' 2a4726b11594dd57d0779d2685fad5c81e5ed553 | diff - "$profiles/common.sha"
printf '%s\n' bee4ca7338da9952ff2a5c040589fa92ccd34860 | diff - "$profiles/common-tree.expected"
grep -Eq '^53fb5309dab0d09fb1ef19a48fc7dcd5f7e9b1c3b858ff79ef0ed4e8036c5c6e ' "$profiles/annotation.sha256"
sha256sum "$tools/bolt-host-tools.tar.zst" "$pgo/clang-lld-pgo.tar.zst" \
    "$profiles/profiles.tar.zst" > "$e/inputs.sha256"
mkdir "$w/tools" "$w/pgo" "$w/profiles"
tar --zstd --no-same-owner --no-same-permissions -xf "$tools/bolt-host-tools.tar.zst" -C "$w/tools"
tar --zstd --no-same-owner --no-same-permissions -xf "$pgo/clang-lld-pgo.tar.zst" -C "$w/pgo"
tar --zstd --no-same-owner --no-same-permissions -xf "$profiles/profiles.tar.zst" -C "$w/profiles"
test -s "$pgo/LICENSE.TXT"
cp -a "$w/pgo" "$w/candidate"
bolt="$w/tools/bin/llvm-bolt"
"$bolt" --version > "$e/llvm-bolt-version.txt"
grep -Fx "BOLT revision $expected" "$e/llvm-bolt-version.txt"
for name in clang ld.lld; do
    stage="rewrite-$name"
    original="$(realpath "$w/pgo/bin/$name")"
    candidate="$(realpath "$w/candidate/bin/$name")"
    case "$original" in "$w/pgo/bin/"*) ;; *) exit 2;; esac
    case "$candidate" in "$w/candidate/bin/"*) ;; *) exit 2;; esac
    data="$w/profiles/$name.fdata"
    test -s "$data"
    sha256sum "$original" "$data" >> "$e/rewrite-inputs.sha256"
    /usr/bin/time -v -o "$e/$name-time.txt" timeout --kill-after=20s 12m \
        "$bolt" "$original" -o "$candidate.bolted" -data="$data" \
        --no-threads --sequential-disassembly -reorder-blocks=ext-tsp \
        -reorder-functions=hfsort -split-functions -split-all-cold -split-eh -dyno-stats \
        2>&1 | tee "$e/$name-rewrite.log"
    test -x "$candidate.bolted"
    if cmp -s "$original" "$candidate.bolted"; then
        echo "unchanged candidate executable: $name" >&2
        exit 1
    fi
    mv "$candidate.bolted" "$candidate"
    sha256sum "$candidate" >> "$e/rewrite-outputs.sha256"
done
stage=smoke
"$w/candidate/bin/clang" --version > "$e/candidate-clang.txt"
"$w/candidate/bin/ld.lld" --version > "$e/candidate-lld.txt"
bash "$root/scripts/check-pgo-targets.sh" "$w/candidate/bin/clang" > "$e/candidate-targets.txt"
printf '%s\n' 'int charon_bolt_smoke(void) { return 42; }' > "$w/a.c"
for dist in pgo candidate; do
    cc="$w/$dist/bin/clang"
    ld="$w/$dist/bin/ld.lld"
    timeout 30s "$cc" --target=aarch64-linux-gnu -ffreestanding -fno-stack-protector -O2 -c "$w/a.c" -o "$w/$dist.o"
    timeout 30s "$ld" -m aarch64elf -e charon_bolt_smoke "$w/$dist.o" -o "$w/$dist.elf"
done
readelf -hs "$w/candidate.elf" > "$e/arm64-smoke-elf.txt"
grep -Eq 'Machine:[[:space:]]+AArch64' "$e/arm64-smoke-elf.txt"
grep -q 'charon_bolt_smoke' "$e/arm64-smoke-elf.txt"
cmp "$w/pgo.o" "$w/candidate.o"
cmp "$w/pgo.elf" "$w/candidate.elf"
stage=package
dest="$root/bolt-apply-candidate"
mkdir "$dest"
tar -I 'zstd -T1 -3' -cf "$dest/clang-lld-bolt.tar.zst" -C "$w/candidate" bin lib/clang
cp "$pgo/LICENSE.TXT" "$dest/"
cp "$e/inputs.sha256" "$e/rewrite-outputs.sha256" "$dest/"
(cd "$dest"; sha256sum clang-lld-bolt.tar.zst > SHA256SUMS)
stage=complete
