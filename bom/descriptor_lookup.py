from pathlib import Path

def load_descriptors(config):
    if not config or not config.get('path'):
        return []
    from openpyxl import load_workbook
    wb = load_workbook(Path(config['path']), read_only=True, data_only=True)
    try:
        ws = wb[config['sheet']] if config.get('sheet') else wb.active
        rows = ws.iter_rows(min_row=int(config.get('header_row',1)), values_only=True)
        headers = list(next(rows))
        i = headers.index(config.get('substring_column','Filename Substring'))
        cols = [headers.index(c) for c in config.get('descriptor_columns',['Descriptor'])]
        return [(str(r[i]).strip(), ' | '.join(str(r[c]) for c in cols if r[c] is not None)) for r in rows if r[i] is not None and str(r[i]).strip()]
    finally:
        wb.close()

def find_descriptor(name, entries):
    matches = [(key, value) for key,value in entries if key.casefold() in name.casefold() and value]
    if not matches: return None
    longest = max(len(k) for k,v in matches)
    return ' | '.join(dict.fromkeys(v for k,v in matches if len(k)==longest))
