"""Write the installed SDK's per-operation and per-API translation audit."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from simplecadapi.recording import serializer

from simplecadapi_translators.freecad_translator.capabilities import (
    OP_SUPPORT as FREECAD,
)
from simplecadapi_translators.freecad_translator.emitters.registry import (
    EMITTER_METHOD_BY_OP as FREECAD_EMITTERS,
)
from simplecadapi_translators.solidworks_translator.capabilities import (
    OP_SUPPORT as SOLIDWORKS,
)
from simplecadapi_translators.solidworks_translator.emitters.registry import (
    EMITTER_METHOD_BY_OP as SOLIDWORKS_EMITTERS,
)


def classify(op, name, capabilities, emitters):
    support = capabilities.get(op)
    if op.endswith('_rsketch'):
        return ('promoted_profile', 'Editable Sketcher where mapped. Unmapped constraints are recorded.'
                if name == 'freecad' else support.reason)
    if op not in emitters:
        return 'unsupported', support.reason if support else 'No graph emitter.'
    if op.startswith('make_select_'):
        if name == 'solidworks' and op not in ('make_select_redge', 'make_select_rface'):
            return 'metadata_only', 'Canonical reference recorded. Native geometry resolution depends on the consuming feature.'
        return 'gsm_reference', 'Geometric reference for a consuming feature. It has no independent dimension.'
    if support:
        return support.level.value, support.reason
    return 'unclassified', 'The emitter has no published capability contract.'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    backend_configs = {'freecad': (FREECAD, FREECAD_EMITTERS), 'solidworks': (SOLIDWORKS, SOLIDWORKS_EMITTERS)}
    public = serializer.PUBLIC_API_COVERAGE
    reverse = {}
    for api, entry in public.items():
        if isinstance(entry, dict) and isinstance(entry.get('op'), str):
            reverse.setdefault(entry['op'], []).append(api)
    records = []
    for op in serializer.CANONICAL_OP_SET:
        if op == 'reference_definition' or any(fragment in op for fragment in ('rassembly', 'rconnectorref', 'rscalarlimit')):
            continue
        record = {'canonical_op': op, 'recorded_apis': ' | '.join(sorted(reverse.get(op, ())))}
        for name, (caps, emitters) in backend_configs.items():
            record[name], record[name + '_notes'] = classify(op, name, caps, emitters)
        records.append(record)
    with (args.output / 'capabilities.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    summary = {'canonical_part_operations': len(records), 'assessment': 'Static adapter routes. Native runtime can fail or degrade individual variants.',
               **{name: dict(Counter(record[name] for record in records)) for name in backend_configs}}
    (args.output / 'capabilities.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
