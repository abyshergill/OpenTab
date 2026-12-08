"""Example plugin: import a local UTF-8 test log (tab-delimited, headings first)."""
from pathlib import Path


def import_log(sheet):
    path = sheet.choose_file('Choose a test log', 'Tab-delimited log (*.tsv *.txt)')
    if not path:
        return False
    with Path(path).open('rb') as f:
        raw = f.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError('Example connector accepts logs up to 1 MB.')
    sheet.paste(1, 1, raw.decode('utf-8-sig'), True)


def register(add_action):
    add_action('Import test log into active sheet…', import_log)
