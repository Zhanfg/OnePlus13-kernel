#!/usr/bin/env bash
set -euo pipefail
evidence="$1"
cache="$2"
target=//common:kernel_aarch64
bazel=(tools/bazel "--output_user_root=$cache")
flags=(--config=stamp --nozstd_dwarf_compression)
printf '%s\n' "$target" > "$evidence/common-build-target.txt"
"${bazel[@]}" build "${flags[@]}" "$target"
"${bazel[@]}" cquery "${flags[@]}" --output=files "$target" > "$evidence/common-outputs.txt"
resolve_output() {
  local name="$1" matches=()
  mapfile -t matches < <(awk -F/ -v name="$name" '$NF == name' "$evidence/common-outputs.txt" | sort -u)
  if (("${#matches[@]}" != 1)) || [[ ! -s "${matches[0]}" ]]; then
    printf 'Expected one nonempty %s output from %s\n' "$name" "$target" >&2
    return 1
  fi
  realpath -- "${matches[0]}"
}
resolve_output Image > "$evidence/common-image.path"
# Different Kleaf revisions may declare either of these symbol files.
# Preserve their names and never replace one with the other silently.
for name in Module.symvers vmlinux.symvers; do
  if awk -F/ -v name="$name" '$NF == name {found=1} END {exit !found}' "$evidence/common-outputs.txt"; then
    symbols="$(resolve_output "$name")"
    cp -- "$symbols" "$evidence/$name"
    (cd "$evidence" && sha256sum "$name" > "$name.sha256")
  fi
done
