"""Validate an XLSX candidate against the official ZIP response and pinned SHA-256."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
from zipfile import ZipFile
import zlib

from preprocess import WORKBOOK_SHA256

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_URL = 'https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('mirror_url')
    args = parser.parse_args()
    candidate = args.candidate.resolve(strict=True)
    if not candidate.is_relative_to(ROOT / '.tmp'):
        parser.error('Candidate must reside inside .tmp')
    upstream = ROOT / '.tmp/full-uci.zip'
    if not upstream.exists():
        upstream = ROOT / 'data/raw/online-retail-ii.zip'
    staged = ROOT / '.tmp/verified-mirror.xlsx'
    if candidate.suffix == '.zip':
        with ZipFile(candidate) as archive:
            members = [name for name in archive.namelist() if name.lower().endswith('/online_retail_ii.xlsx')
                       or name.lower() == 'online_retail_ii.xlsx']
            if len(members) != 1:
                raise ValueError('Expected exactly one candidate workbook')
            with archive.open(members[0]) as member, staged.open('wb') as stream:
                shutil.copyfileobj(member, stream)
    else:
        shutil.copyfile(candidate, staged)

    official_response = upstream.read_bytes()
    fields = struct.unpack('<IHHHHHIIIHH', official_response[:30])
    signature, _, flags, compression, _, _, crc, compressed, original, name_len, extra_len = fields
    if (signature != 0x04034B50 or flags or compression or compressed != original
            or official_response[30:30 + name_len] != b'online_retail_II.xlsx'):
        raise ValueError('Unexpected layout of official ZIP response')
    start = 30 + name_len + extra_len
    prefix = official_response[start:start + original]
    workbook = staged.read_bytes()
    digest = hashlib.sha256(workbook).hexdigest()
    if len(workbook) != original or zlib.crc32(workbook) != crc or digest != WORKBOOK_SHA256:
        raise ValueError(f'Candidate differs from the UCI workbook: {len(workbook)} bytes, SHA-256 {digest}')
    if len(prefix) < 5_000_000 or not workbook.startswith(prefix):
        raise ValueError('Candidate could not be matched to acquired UCI workbook bytes')
    staged.replace(ROOT / 'data/raw/verified-mirror.xlsx')
    details = dict(
        publisher='UCI Machine Learning Repository',
        official_archive_reference=OFFICIAL_URL,
        mirror_download_url=args.mirror_url,
        workbook_sha256=digest,
        published_sha256_reference='https://raw.githubusercontent.com/DiogoRibeiro7/data/main/datasets/online-retail-ii/metadata.yaml',
        workbook_bytes=original,
        official_workbook_crc32=f'{crc:08x}',
        official_prefix_bytes_verified=len(prefix),
    )
    (ROOT / 'audit/acquisition.json').write_text(json.dumps(details, indent=2) + '\n')
    print(json.dumps(details, indent=2))


if __name__ == '__main__':
    main()
