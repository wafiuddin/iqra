#!/usr/bin/env python3
"""Install Iqra's optional engines locally; never modifies system packages."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / '.tools'
KEPUBIFY_VERSION = 'v4.0.4'
EPUBCHECK_VERSION = '5.4.0'
EPUBCHECK_SHA256 = '33350c61038e71dfb3d45a76aed04bf5481e6d5500cb780f6e98db8bbd15a28c'


def download(url: str, target: Path, checksum: str | None = None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and (not checksum or sha256(target) == checksum):
        print('Already installed:', target.relative_to(ROOT), flush=True)
        return
    temporary = target.with_suffix(target.suffix + '.part')
    print('Downloading:', target.name, flush=True)
    try:
        subprocess.run(['curl', '--fail', '--location', '--retry', '3', '--connect-timeout', '30',
                        '--max-time', '600', '--silent', '--show-error', url, '--output', str(temporary)], check=True)
        if checksum and sha256(temporary) != checksum:
            raise RuntimeError('Checksum mismatch for ' + target.name)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def json_url(url: str) -> object:
    # curl uses the OS trust store on macOS as well as Linux.
    result = subprocess.run(['curl', '--fail', '--location', '--max-time', '90', '--silent',
                             '--show-error', url], check=True, capture_output=True)
    return json.loads(result.stdout)


def safe_member(root: Path, name: str) -> Path:
    target = (root / name).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        raise RuntimeError('Archive contains an unsafe path')
    return target


def install_kepubify() -> None:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {'arm64': 'arm64', 'aarch64': 'arm64', 'x86_64': '64bit', 'amd64': '64bit'}.get(machine)
    if system not in ('darwin', 'linux', 'windows') or arch is None:
        raise RuntimeError('Install kepubify manually on this platform and make it available on PATH.')
    suffix = '.exe' if system == 'windows' else ''
    filename = 'kepubify-' + system + '-' + arch + suffix
    target = TOOLS / ('kepubify' + suffix)
    download('https://github.com/pgaskin/kepubify/releases/download/' + KEPUBIFY_VERSION + '/' + filename, target)
    target.chmod(0o755)
    subprocess.run([str(target), '--version'], check=True)


def install_ocr(languages: list[str]) -> None:
    for language in sorted(set(languages + ['osd'])):
        if not language or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789' for c in language):
            raise ValueError('Invalid OCR language code')
        download('https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/' + language + '.traineddata',
                 TOOLS / 'tessdata' / (language + '.traineddata'))


def java_works() -> bool:
    try:
        return subprocess.run(['java', '-version'], capture_output=True, timeout=15).returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def install_java() -> Path | None:
    existing = list((TOOLS / 'java').glob('**/bin/java'))
    if existing:
        return existing[0]
    if java_works():
        return None
    operating_system = {'Darwin': 'mac', 'Linux': 'linux', 'Windows': 'windows'}.get(platform.system())
    arch = {'arm64': 'aarch64', 'aarch64': 'aarch64', 'x86_64': 'x64', 'AMD64': 'x64'}.get(platform.machine())
    if operating_system not in ('mac', 'linux') or not arch:
        raise RuntimeError('Install Java 17+ manually to use EPUBCheck on this platform.')
    result = json_url('https://api.adoptium.net/v3/assets/latest/17/hotspot?architecture=' + arch +
                      '&image_type=jre&os=' + operating_system + '&vendor=eclipse')
    package = result[0]['binary']['package']
    archive = TOOLS / 'downloads' / package['name']
    download(package['link'], archive, package['checksum'])
    destination = TOOLS / 'java'
    destination.mkdir(exist_ok=True)
    # Copy regular files only; executable permissions are retained. No archive
    # links are followed, and traversal paths are rejected.
    with tarfile.open(archive, 'r:gz') as bundle:
        for member in bundle.getmembers():
            target = safe_member(destination, member.name)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(member) as source, target.open('wb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(member.mode & 0o777)
    executable = next(destination.glob('**/bin/java'))
    subprocess.run([str(executable), '-version'], check=True)
    return executable


def install_validation() -> None:
    archive = TOOLS / 'downloads' / ('epubcheck-' + EPUBCHECK_VERSION + '.zip')
    download('https://github.com/w3c/epubcheck/releases/download/v' + EPUBCHECK_VERSION + '/' + archive.name,
             archive, EPUBCHECK_SHA256)
    destination = TOOLS / 'epubcheck'
    if not (destination / 'epubcheck.jar').exists():
        destination.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                parts = Path(member.filename).parts
                name = str(Path(*parts[1:])) if parts and parts[0].startswith('epubcheck-') else member.filename
                if name == '.':
                    continue
                target = safe_member(destination, name)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(member) as source, target.open('wb') as output:
                        shutil.copyfileobj(source, output)
    java = install_java()
    subprocess.run([str(java) if java else 'java', '-jar', str(destination / 'epubcheck.jar'), '--version'], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages', default='eng', help='Comma-separated Tesseract language codes, e.g. eng,msa,chi_sim')
    parser.add_argument('--with-validation', action='store_true', help='Also install EPUBCheck and a local Java runtime if needed')
    options = parser.parse_args()
    TOOLS.mkdir(exist_ok=True)
    install_kepubify()
    install_ocr(options.languages.split(','))
    if options.with_validation:
        install_validation()
    print('Local conversion tools are ready.', flush=True)


if __name__ == '__main__':
    main()
