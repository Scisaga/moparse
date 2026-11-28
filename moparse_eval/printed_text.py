"""Primary printed ranges for T, independently of successful field interpretation."""

from collections import defaultdict

from .source_spans import _parts


def _location(source):
    return (source.get('path'), tuple(source.get('lines', ())), source.get('cell'),
            source.get('native_path') if not source.get('cell') else None,
            source.get('block') if not source.get('lines') else None)


def _parts_at(atom, locate=_location):
    origins = [s for s, _ in _parts(atom)]
    origins.extend(row['source'] for row in atom.get('origins', []))
    return {locate(s) for s in origins}


def complete_literal_owners(atoms, inventory, coverage):
    """Reassemble an incompletely projected physical item once at its source.

    Multi-source atoms retain their previous allocation. Only uncovered cuts
    may augment such an allocation; a shared label cannot buy a second vote.
    """
    sources = {s['id']: s for s in inventory['sources']}
    duties = {s['id']: s for s in inventory['obligations']}
    affected = {}
    for row in coverage['dispositions']:
        if row['interpretation_rule'] == 'all_selected_literal_text' and row['status'] == 'pending':
            entry = sources[duties[row['obligation_id']]['source_id']]
            affected[_location(entry['source'])] = (entry, row['unexplained_ranges'])
    if not affected:
        return atoms
    shared = set()
    for atom in atoms:
        locations = _parts_at(atom)
        if len(locations) > 1:
            shared.update(locations)
    added = {}
    for key, (entry, gaps) in affected.items():
        whole = key not in shared
        ranges = [entry] if whole else gaps
        added[key] = [{'id': f"printed:{entry['id']}:{i}", 'role': 'literal', 'kind': 'text',
                       'source': r['source'], 'text': r['text'],
                       'printed_extent': 'whole' if whole else 'residue'} for i, r in enumerate(ranges)]
    result, emitted = [], set()
    for atom in atoms:
        key = _location(atom['source'])
        if key in added and key not in shared:
            if key not in emitted:
                result.extend(added[key])
                emitted.add(key)
        else:
            result.append(atom)
    for key, group in added.items():
        if key not in emitted:
            result.extend(group)
    return result


def physical_text_atoms(atoms, regions, projection=None):
    """Allocate each printed range once. Field and relation projections keep their own origins."""
    from .three_layer import canonical

    # Markdown paragraphs from one native block have distinct inclusive
    # block-local lines. An enclosing whole region must share their capacity.
    local_ranges = defaultdict(set)
    for region in regions:
        source = region['source']
        if source.get('block') and not source.get('lines') and not source.get('cell') and region.get('text', '').strip():
            local_ranges[_location(source)].add(tuple(source.get('block_lines', ())))
    disjoint = set()
    for key, bounds in local_ranges.items():
        if not bounds or any(len(b) != 2 for b in bounds):
            continue
        ranges = sorted(bounds)
        if all(first[1] < second[0] for first, second in zip(ranges, ranges[1:])):
            disjoint.add(key)

    def locate(source):
        key = _location(source)
        return (*key, tuple(source.get('block_lines', ()))) if key in disjoint else key

    by_region = defaultdict(list)
    for atom in atoms:
        for key in _parts_at(atom, locate):
            by_region[key].append(atom)
    projection = projection or {}
    proofs = {}
    for item in [*projection.get('source_cells', []), *projection.get('source_fragments', [])]:
        source = item['source']
        span = source.get('cell_text_span', source.get('text_span', (0, len(item['text']))))
        proofs.setdefault((locate(source), item['text'], tuple(span)), source)
    ordered = defaultdict(list)
    for region in regions:
        source = region['source']
        if (not region.get('text', '').strip()
                or region.get('kind', region.get('source_kind')) == 'table' and not source.get('cell')):
            continue
        key = locate(source)
        span = source.get('cell_text_span', source.get('text_span', (0, len(region['text']))))
        if origin := proofs.get((key, region['text'], tuple(span))):
            region = {**region, 'source': origin}
        ordered[key].append(region)
    unique_regions = []
    for group in ordered.values():
        # Native syntax may expose several cuts of one original paragraph.
        # Its full source fragment owns their punctuation and intervening space.
        whole = [r for r in group if not r['source'].get('text_span') and not r['source'].get('cell_text_span')]
        # Prefer an actual enclosing block to one of its derived line windows.
        full = next(iter(whole), None)
        if full and not full['source'].get('lines') and any(r['source'].get('block_lines') for r in whole):
            full = max(whole, key=lambda r: (not r['source'].get('block_lines'), len(r['text'])))
        if full is not None:
            unique_regions.append(full)
        else:
            distinct = {}
            for r in group:
                s = r['source']
                distinct.setdefault(tuple(s.get('cell_text_span', s.get('text_span'))), r)
            for (a, b), r in distinct.items():
                if not any(x <= a and b <= y and (a, b) != (x, y) for x, y in distinct):
                    unique_regions.append(r)
    originals = {locate(r['source']): r['text'] for r in unique_regions}
    # Reuse a cross-block sentence only when its original slices partition
    # every participating physical block exactly once.
    joined = {key for key, local in by_region.items() if any(a.get('source_fragments') for a in local)}
    for key in tuple(joined):
        spans, raw = [], originals.get(key, '')
        for atom in by_region[key]:
            for source, value in _parts(atom):
                if locate(source) == key:
                    a, b = source.get('text_span', (0, len(raw)))
                    if raw[a:b] == value:
                        spans.append((a, b))
        cursor = 0
        for a, b in sorted(spans):
            if a != cursor:
                cursor = -1
                break
            cursor = b
        if cursor != len(raw) or not raw:
            joined.discard(key)
    while incomplete := {key for key in joined if any(_parts_at(atom, locate) - joined for atom in by_region[key])}:
        joined.difference_update(incomplete)
    remaining = set(joined)
    while remaining:
        group, frontier = set(), {remaining.pop()}
        members = {}
        while frontier:
            key = frontier.pop()
            if key in group:
                continue
            group.add(key)
            for atom in by_region[key]:
                members[atom['id']] = atom
                frontier.update(_parts_at(atom, locate) - group)
        remaining.difference_update(group)
        # An analysis join may insert a space between English blocks. That
        # separator has no physical character to own a vote in either input.
        if sum(len(canonical(originals[k])) for k in group) != sum(len(canonical(n['text'])) for n in members.values()):
            joined.difference_update(group)
    result, seen = [], set()
    emitted = set()
    for region in unique_regions:
        raw, source = region.get('text', ''), region['source']
        key = locate(source)
        seen.add(key)
        local = by_region[key]
        if key in joined:
            for atom in local:
                if atom['id'] not in emitted:
                    result.append(atom)
                    emitted.add(atom['id'])
            continue
        if (len(local) == 1 and local[0]['text'] == raw and len(_parts_at(local[0], locate)) == 1
                and local[0].get('projection_kind') != 'bounded_alias' and not local[0].get('source_fragments')):
            result.append(local[0])
        else:
            result.append({'id': f'physical:{len(result)}', 'text': raw, 'role': 'literal', 'kind': 'text',
                           'source': source, 'physical_range': True, 'syntax_kind': region.get('source_kind', region.get('kind')),
                           'field_projection_ids': [item['id'] for item in local]})
    # Some native formats expose original intervals only in the literal bank.
    for atom in atoms:
        if _parts_at(atom, locate).isdisjoint(seen):
            result.append(atom)
    return result
