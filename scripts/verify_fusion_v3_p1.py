#!/usr/bin/env python3
"""Verify resolved Kconfig / raw Image and record phase-one evidence."""
import argparse
import gzip
import json
import pathlib
import re
import sys

def config(data):
    if data.startswith(b'\x1f\x8b'):
        data = gzip.decompress(data)
    marker = b'IKCFG_ST'
    if marker in data:
        start = data.index(marker) + len(marker)
        end = data.index(b'IKCFG_ED', start)
        data = gzip.decompress(data[start:end])
    values = {}
    for line in data.decode('utf-8').splitlines():
        m = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        n = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
        if m:
            values[m[1]] = m[2]
        elif n:
            values[n[1]] = 'n'
    if not values:
        raise ValueError('No actual Kconfig values found')
    return values

def verify(actual, requested):
    return {k: {'requested': v, 'actual': actual.get(k, 'absent'),
                'pass': actual.get(k) == v} for k, v in requested.items()}

def main():
    p = argparse.ArgumentParser()
    p.add_argument('actual', type=pathlib.Path)
    p.add_argument('fragment', type=pathlib.Path)
    p.add_argument('--report', type=pathlib.Path, required=True)
    a = p.parse_args()
    result = verify(config(a.actual.read_bytes()), config(a.fragment.read_bytes()))
    a.report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return 0 if all(v['pass'] for v in result.values()) else 1

if __name__ == '__main__':
    sys.exit(main())
