#!/usr/bin/env bash
# Diagnostic host-only stage; never downloads a kernel or runs BOLT training.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$root/bolt-tools-work"
e="$root/bolt-tools-evidence"
mkdir -p "$e"
llvm=b718bcaf8c198c82f3021447d943401e3ab5bd54
tree=2e329bf0c089fef905d01851e016f8f884b3e805

case "${1:?prepare or compile}" in
prepare)
	mkdir "$work"
	cd "$work"
	mapfile -t pin < <(python3 - "$root/sources/common-118.json" <<'PY'
import json, re, sys
v = json.load(open(sys.argv[1]))["compiler_candidates"]["20"]
assert v["url"] == "https://github.com/cctv18/oneplus_sm8650_toolchain/releases/download/LLVM-Clang20-r547379/clang-r547379.zip"
assert re.fullmatch("[a-f0-9]{64}", v["sha256"])
print(v["url"])
print(v["sha256"])
PY
	)
	test "${#pin[@]}" -eq 2
	curl -fLsS --retry 3 --proto '=https' "${pin[0]}" -o bootstrap.zip
	printf '%s  bootstrap.zip\n' "${pin[1]}" | sha256sum -c | tee "$e/bootstrap-digest.txt"
	unzip -q bootstrap.zip -d bootstrap
	rm bootstrap.zip
	mapfile -t compilers < <(find "$work/bootstrap" -path '*/bin/clang' -print)
	test "${#compilers[@]}" -eq 1
	bindir="$(dirname "${compilers[0]}")"
	"$bindir/clang" --version | tee "$e/bootstrap.txt"
	grep -Fq "$llvm" "$e/bootstrap.txt"
	test -x "$bindir/ld.lld"
	printf '%s\n' "$bindir" > "$work/bootstrap-bindir"
	git init -q source
	git -C source fetch --depth=1 --filter=blob:none https://android.googlesource.com/toolchain/llvm-project "$llvm"
	git -C source checkout -q --detach FETCH_HEAD
	test "$(git -C source rev-parse HEAD)" = "$llvm"
	test "$(git -C source rev-parse 'HEAD^{tree}')" = "$tree"
	git -C source rev-parse HEAD 'HEAD^{tree}' > "$e/llvm-source.txt"
	export PATH="$bindir:$PATH"
	cmake -S source/llvm -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
		"-DCMAKE_C_COMPILER=$bindir/clang" "-DCMAKE_CXX_COMPILER=$bindir/clang++" \
		-DLLVM_ENABLE_LLD=ON -DLLVM_ENABLE_PROJECTS=bolt -DLLVM_TARGETS_TO_BUILD=X86 \
		-DBOLT_ENABLE_RUNTIME=ON -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF \
		-DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_PARALLEL_LINK_JOBS=1 2>&1 | tee "$e/cmake.log"
	df -Pk . > "$e/disk-prepare.txt"
	;;
compile)
	cd "$work"
	export PATH="$(cat bootstrap-bindir):$PATH"
	test -s build/build.ninja
	sample() {
		printf '\n%s\n' "$(date -u +%FT%TZ)"
		grep -E '^(MemAvailable|SwapFree):' /proc/meminfo
		df -Pk .
		cat /sys/fs/cgroup/memory.events 2>/dev/null || true
	}
	(
		while :; do
			sample
			sleep 30
		done
	) >> "$e/resources.txt" &
	monitor=$!
	trap 'kill "$monitor" 2>/dev/null || true; wait "$monitor" 2>/dev/null || true; sample >> "$e/resources.txt"' EXIT
	rc=0
	/usr/bin/time -v -o "$e/build-time.txt" timeout --signal=TERM --kill-after=20s 45m \
		cmake --build build --parallel 1 --target llvm-bolt merge-fdata bolt_rt \
		2>&1 | tee "$e/build-tools.log" || rc=$?
	printf 'compile\t%s\n' "$rc" > "$e/result.tsv"
	[ "$rc" -eq 0 ] || exit "$rc"
	test -x build/bin/llvm-bolt
	test -x build/bin/merge-fdata
	test -s build/lib/libbolt_rt_instr.a
	build/bin/llvm-bolt --version | tee "$e/llvm-bolt-version.txt"
	out="$root/bolt-tools-checkpoint"
	mkdir "$out"
	tar -I 'zstd -T1 -3' -cf "$out/bolt-host-tools.tar.zst" -C build \
		bin/llvm-bolt bin/merge-fdata lib/libbolt_rt_instr.a
	(cd "$out"; sha256sum bolt-host-tools.tar.zst > SHA256SUMS)
	cp "$e/llvm-source.txt" "$e/bootstrap.txt" "$out"
	;;
*) exit 2 ;;
esac
