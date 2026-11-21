"""Offline test-only dependency seeding: verify locked versions and every copied RECORD hash."""

import base64
import hashlib
import importlib.metadata as metadata
import json
import re
import shutil
import sys
from pathlib import Path

from packaging.requirements import Requirement


def main():
    target = Path(sys.argv[1]).resolve()
    assert target.is_relative_to(Path(__file__).resolve().parents[1] / '.tools')
    source_site = Path(sys.prefix) / 'Lib/site-packages'
    target_site = target / 'runtime/Lib/site-packages'
    assert target_site.is_dir() and source_site.is_dir()
    text = re.sub(r'\\\s*\n\s*', ' ', (target / 'requirements.txt').read_text(encoding='utf-8'))
    rows = []
    for line in text.splitlines():
        if not line or line.startswith('#') or not line[0].isalnum(): continue
        req = Requirement(line.split(' --hash=')[0].strip())
        if req.marker and not req.marker.evaluate(): continue
        dist = metadata.distribution(req.name)
        assert dist.version in req.specifier, (req.name, dist.version, str(req.specifier))
        assert 'pynite' not in req.name.lower() and 'femaster' not in req.name.lower()
        copied = verified = omitted_scripts = 0
        for entry in dist.files or ():
            source = Path(dist.locate_file(entry)).resolve()
            if not source.is_relative_to(source_site.resolve()):
                if source.is_relative_to(Path(sys.prefix).resolve() / 'Scripts'):
                    omitted_scripts += 1
                    continue
                assert source.is_relative_to(Path(sys.prefix).resolve() / 'Include'), (req.name, str(entry))
                relative = source.relative_to(Path(sys.prefix).resolve())
                destination = target / 'runtime' / relative
            else:
                relative = source.relative_to(source_site.resolve())
                destination = target_site / relative
            if '__pycache__' in source.parts: continue
            assert source.suffix not in {'.pth', '.egg-link'}, relative
            data = source.read_bytes()
            if entry.hash:
                actual = base64.urlsafe_b64encode(hashlib.new(entry.hash.mode, data).digest()).rstrip(b'=').decode()
                assert actual == entry.hash.value, (req.name, str(relative))
                verified += 1
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            assert destination.read_bytes() == data
            copied += 1
        rows.append(dict(name=dist.metadata['Name'], version=dist.version, files_copied=copied,
            record_hashes_verified=verified, dependency_entrypoint_scripts_omitted=omitted_scripts))
    (target / 'dependency-seed.json').write_text(json.dumps(dict(
        method='Copied locked dependencies from development environment with RECORD hash checks; no registry install claimed',
        distributions=rows), indent=2), encoding='utf-8')
    print(f'Seeded {len(rows)} locked distributions; copied files and RECORD hashes verified.')


if __name__ == '__main__': main()
