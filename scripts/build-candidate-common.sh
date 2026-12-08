#!/usr/bin/env bash
set -euo pipefail
evidence="$1"
cache="$2"
target=//common:kernel_aarch64
bazel=(tools/bazel "--output_user_root=$cache")
flags=(--config=stamp --nozstd_dwarf_compression)
if [[ "${3:-0}" == 1 ]]; then
  flags+=(--kbuild_symtypes)
fi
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
# OEM Kleaf qualifies the aggregate with the target name. Map only the
# known names, retain the query output, and reject ambiguous declarations.
has_output() {
  awk -F/ -v name="$1" '$NF == name {found=1} END {exit !found}' "$evidence/common-outputs.txt"
}
aggregate=()
for name in Module.symvers "${target##*:}_Module.symvers"; do
  if has_output "$name"; then
    aggregate+=("$name")
  fi
done
if (("${#aggregate[@]}" > 1)); then
  printf 'Ambiguous aggregate Module.symvers outputs from %s\n' "$target" >&2
  exit 1
fi
copy_symbols() {
  local source="$1" dest="$2" symbols
  symbols="$(resolve_output "$source")"
  cp -- "$symbols" "$evidence/$dest"
  printf '%s\n' "$source" > "$evidence/$dest.source"
  (cd "$evidence" && sha256sum "$dest" > "$dest.sha256")
}
if (("${#aggregate[@]}" == 1)); then
  copy_symbols "${aggregate[0]}" Module.symvers
fi
if has_output vmlinux.symvers; then
  copy_symbols vmlinux.symvers vmlinux.symvers
fi
# Hash declared vmlinux sections in place; do not archive the executable,
# section bytes, System.map, signing material or additional module output.
if has_output vmlinux; then
  vmlinux="$(resolve_output vmlinux)"
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  layout=()
  if [[ "${3:-0}" == 1 ]]; then
    layout=(--layout-output "$evidence/selected-btf-layout.json")
  fi
  python3 "$script_dir/hash-elf-sections.py" "${layout[@]}" "$vmlinux" > "$evidence/vmlinux-sections.json"
fi
if [[ "${3:-0}" == 1 ]]; then
  test -s "$evidence/selected-btf-layout.json"
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  # Pinned OEM Kleaf declares this tree artifact from the same kernel build.
  python3 "$script_dir/summarize-genksyms.py" \
    bazel-bin/common/kernel_aarch64/symtypes > "$evidence/selected-symtypes.json"
fi
