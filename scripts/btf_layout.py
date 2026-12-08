"""Narrow BTF v1 layout summary; never return member offsets or raw BTF."""
import hashlib
import json
import struct


MAX_BTF = 32 * 1024 * 1024
TARGETS = {b"task_struct", b"mm_struct", b"module"}
ANCHORS = {b"wake_up_process": b"task_struct", b"module_layout": b"module"}
REF_KINDS = {2, 8, 9, 10, 11, 18}
MAX_VARIANTS_PER_NAME = 64
# Fixed payload sizes, or per-entry sizes for kinds that have vlen records.
FIXED = {1: 4, 2: 0, 3: 12, 7: 0, 8: 0, 9: 0, 10: 0, 11: 0, 12: 0,
         14: 4, 16: 0, 17: 4, 18: 0}
VARIABLE = {4: 12, 5: 12, 6: 8, 13: 8, 15: 12, 19: 12}


def summarize_btf(data):
    if len(data) < 24 or len(data) > MAX_BTF or data[:2] not in (b"\x9f\xeb", b"\xeb\x9f"):
        raise ValueError("invalid BTF section")
    endian = "<" if data[:2] == b"\x9f\xeb" else ">"
    _, version, flags, header, type_off, type_len, str_off, str_len = struct.unpack_from(
        endian + "HBBIIIII", data
    )
    pos, end = header + type_off, header + type_off + type_len
    strings, string_end = header + str_off, header + str_off + str_len
    if (version != 1 or flags or not 24 <= header <= pos < end <= strings < string_end <= len(data)
            or data[strings] != 0 or data[string_end - 1] != 0):
        raise ValueError("invalid BTF header, type span, or string span")

    def name(offset):
        start = strings + offset
        if not strings <= start < string_end:
            raise ValueError("BTF name offset out of range")
        stop = data.find(b"\0", start, string_end)
        if stop < 0:
            raise ValueError("unterminated BTF name")
        return data[start:stop]

    found = {tag: {} for tag in TARGETS}
    referents = {}
    prototypes = {}
    functions = {anchor: [] for anchor in ANCHORS}
    mm_members = {}
    type_id = 0
    while pos < end:
        type_id += 1
        if pos + 12 > end:
            raise ValueError("truncated BTF type")
        offset, info, size = struct.unpack_from(endian + "III", data, pos)
        kind, count = (info >> 24) & 31, info & 0xFFFF
        pos += 12
        if kind in FIXED:
            payload = FIXED[kind]
        elif kind in VARIABLE:
            payload = VARIABLE[kind] * count
        else:
            raise ValueError(f"unsupported BTF kind {kind}")
        if pos + payload > end:
            raise ValueError("truncated BTF type payload")
        if kind in REF_KINDS:
            referents[type_id] = size
        elif kind == 12 and (function := name(offset)) in ANCHORS:
            functions[function].append(size)
        elif kind == 13 and count:
            prototypes[type_id] = struct.unpack_from(endian + "II", data, pos)[1]
        elif kind == 4 and (tag := name(offset)) in TARGETS:
            if len(found[tag]) >= MAX_VARIANTS_PER_NAME:
                raise ValueError("too many selected BTF records")
            if not size or not count:
                raise ValueError("empty BTF layout for selected struct")
            fields = []
            for idx in range(count):
                member, member_type, encoded = struct.unpack_from(endian + "III", data, pos + 12 * idx)
                bit, width = ((encoded & 0xFFFFFF, encoded >> 24)
                              if info & (1 << 31) else (encoded, 0))
                if bit > size * 8 or width > size * 8 - bit:
                    raise ValueError("BTF member exceeds declared struct")
                member_name = name(member)
                fields.append((member_name.hex(), bit, width))
                if tag == b"task_struct" and member_name == b"mm":
                    if type_id in mm_members:
                        raise ValueError("ambiguous mm member within one task_struct record")
                    mm_members[type_id] = member_type
            found[tag][type_id] = {
                "size_bytes": size,
                "member_count": count,
                "member_layout_sha256": hashlib.sha256(
                    json.dumps(fields, separators=(",", ":")).encode("ascii")
                ).hexdigest(),
                "sysvshm_present": any(field[0] == b"sysvshm".hex() for field in fields)
                if tag == b"task_struct" else None,
            }
        pos += payload

    if not all(found.values()):
        raise ValueError("missing selected BTF struct")

    def resolve(start, tag):
        seen = set()
        while start in referents and start not in seen:
            seen.add(start)
            start = referents[start]
        return start if start in found[tag] else None

    def arguments(function, tag):
        return [resolve(prototypes.get(proto), tag) for proto in functions[function]]

    anchor_records = {
        b"task_struct": ("wake_up_process parameter 1", arguments(b"wake_up_process", b"task_struct")),
        b"module": ("module_layout parameter 1", arguments(b"module_layout", b"module")),
    }
    anchor_records[b"mm_struct"] = (
        "wake_up_process parameter 1 member mm",
        [resolve(mm_members.get(task), b"mm_struct") for task in anchor_records[b"task_struct"][1]],
    )

    def key(row):
        return row["size_bytes"], row["member_layout_sha256"]

    report = {}
    for tag in sorted(TARGETS):
        source, ids = anchor_records[tag]
        rows = found[tag]
        all_variants = {key(row): row for row in rows.values()}
        selected = {key(rows[i]): rows[i] for i in ids if i is not None}
        status = ("unavailable" if not ids or None in ids else
                  "unique_layout" if len(selected) == 1 else "ambiguous")
        report[tag.decode("ascii")] = {
            "named_record_count": len(rows),
            "variants": [all_variants[variant] for variant in sorted(all_variants)],
            "anchor": source,
            "anchor_status": status,
            "anchored_layout": next(iter(selected.values())) if status == "unique_layout" else None,
        }
    return report
