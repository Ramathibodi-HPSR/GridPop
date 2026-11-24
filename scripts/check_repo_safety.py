"""Safety check: no individual-level data, identifiers or oversized files may be committed.

Checks every file git would commit (tracked or untracked, not ignored), or only the staged
files with --staged (used by the pre-commit hook in .githooks/):
  1. no file under data/ except the documented public ones;
  2. no notebook output containing hashed identifiers (40-64 hex characters), IP addresses,
     e-mail addresses or identifier columns (pid, tran_id, hn, responseID, IPAddress, ...);
  3. no CSV with an identifier column header;
  4. no XLSX containing IP addresses, e-mail addresses, hashed identifiers or lists of sample
     values ("Categorical with N unique values: [...]") such as generated data dictionaries;
  5. no file larger than 50 MB.
Exit code 1 if any check fails. Adapted from the EOL repository's check of the same name.

Usage: python3 scripts/check_repo_safety.py [--staged]
"""
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_DATA = set()  # nothing under data/ may be committed in GridPop
HEX_ID = re.compile(r'\b[0-9a-f]{40,64}\b')
IPV4 = re.compile(r'(?<![\d.])(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?![\d.])')
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
SAMPLE_LIST = re.compile(r'unique values:\s*\[')
ID_NAMES = r'pid|cpid|pid_h|tran_id|hn|an|cid|person_id|responseID|collectorID|IPAddress|emailAddress|fname|lname'
ID_HEADER_CELL = re.compile(rf'<th[^>]*>\s*({ID_NAMES})\s*</th>', re.I)
ID_CSV_HEADER = re.compile(rf'(^|[,"])({ID_NAMES})([,"]|$)', re.I)
MAX_MB = 50


def candidate_files(staged):
    if staged:
        cmd = ['git', 'diff', '--cached', '--name-only', '--diff-filter=ACMR']
    else:
        cmd = ['git', 'ls-files', '--cached', '--others', '--exclude-standard']
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    return [f for f in out if (ROOT / f).is_file()]


def text_problems(text):
    found = []
    for name, pattern in (('hashed identifiers', HEX_ID), ('IP addresses', IPV4), ('e-mail addresses', EMAIL)):
        n = len(pattern.findall(text))
        if n:
            found.append(f'{n} {name}')
    return found


def check_notebook(path):
    try:
        nb = json.loads(path.read_text(encoding='utf8'))
    except (ValueError, UnicodeDecodeError):
        # An empty file has nothing to leak; anything else unreadable needs a manual look
        return [] if path.stat().st_size == 0 else ['not a readable notebook; check it by hand']
    outs = json.dumps([c.get('outputs', []) for c in nb.get('cells', [])], ensure_ascii=False)
    found = text_problems(outs)
    cols = sorted({m.group(1) for m in ID_HEADER_CELL.finditer(outs)})
    if cols:
        found.append('identifier columns ' + ', '.join(cols))
    return found


def check_xlsx(path):
    try:
        with zipfile.ZipFile(path) as z:
            xml = ''.join(z.read(n).decode('utf8', 'replace') for n in z.namelist()
                          if n.startswith('xl/worksheets/') or n == 'xl/sharedStrings.xml')
    except zipfile.BadZipFile:
        return []
    found = text_problems(xml)
    if SAMPLE_LIST.search(xml):
        found.append('lists of sample values')
    return found


def main():
    staged = '--staged' in sys.argv[1:]
    problems = []
    files = candidate_files(staged)
    for f in files:
        p = ROOT / f
        if f.startswith('data/') and f not in ALLOWED_DATA:
            problems.append(f'restricted data path: {f}')
        if p.stat().st_size > MAX_MB * 1e6:
            problems.append(f'file larger than {MAX_MB} MB: {f}')
        found = []
        if f.endswith('.ipynb'):
            found = check_notebook(p)
        elif f.endswith('.csv'):
            with p.open(encoding='utf8', errors='replace') as fh:
                if ID_CSV_HEADER.search(fh.readline().strip()):
                    found = ['an identifier column']
        elif f.endswith('.xlsx'):
            found = check_xlsx(p)
        if found:
            problems.append(f'{f}: ' + '; '.join(found))
    for line in problems:
        print('FAIL ', line)
    print(f'{len(files)} files checked; {len(problems)} problems')
    sys.exit(1 if problems else 0)


if __name__ == '__main__':
    main()
