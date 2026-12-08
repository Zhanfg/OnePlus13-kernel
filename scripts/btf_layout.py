"""Narrow BTF v1 layout summary; never return member offsets or raw BTF."""
import hashlib
import json
import struct


MAX_BTF = 32 * 1024 * 1024
TARGETS = {b"task_struct", b"mm_struct", b"module"}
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

    found = {}
    while pos < end:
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
        if kind == 4 and (tag := name(offset)) in TARGETS:
            if tag in found:
                raise ValueError("ambiguous BTF layout for selected struct")
            if not size or not count:
                raise ValueError("empty BTF layout for selected struct")
            fields = []
            for idx in range(count):
                member, _, encoded = struct.unpack_from(endian + "III", data, pos + 12 * idx)
                bit, width = ((encoded & 0xFFFFFF, encoded >> 24)
                              if info & (1 << 31) else (encoded, 0))
                if bit > size * 8 or width > size * 8 - bit:
                    raise ValueError("BTF member exceeds declared struct")
                fields.append((name(member).hex(), bit, width))
            tag_text = tag.decode("ascii")
            found[tag] = {
                "size_bytes": size,
                "member_count": count,
                "member_layout_sha256": hashlib.sha256(
                    json.dumps(fields, separators=(",", ":")).encode("ascii")
                ).hexdigest(),
                "sysvshm_present": any(field[0] == b"sysvshm".hex() for field in fields)
                if tag_text == "task_struct" else None,
            }
        pos += payload

    if found.keys() != TARGETS:
        raise ValueError("missing selected BTF struct")
    return {key.decode("ascii"): found[key] for key in sorted(found)}
