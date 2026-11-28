"""Source-bound document responsibilities and their coverage."""

from __future__ import annotations

import copy
import re

from .enumeration_context import category_record_labels, list_record_axes, printed_list_ancestors
from .financial_group_context import field_caption_dimensions
from .requirement_ast import (
    build_document_ast,
    validate_content_ast,
)
from .source_requirements import original_source_cuts

def _location(source):
    return tuple((key, tuple(source[key]) if isinstance(source.get(key), list) else source.get(key))
                 for key in ('path', 'lines', 'cell', 'block', 'native_path'))


def _same_record(left, right):
    return (left.get('path') == right.get('path') and left.get('lines') == right.get('lines') and all(
        left.get(key) == right.get(key) for key in ('cell', 'native_path', 'block_lines') if key in left or key in right)
        and not ('block' in left and 'block' in right and left['block'] != right['block']))


def _list_scope_proof(issue, ast):
    """Authenticate a printed list ancestry, rather than waive a reason name.

    The existing document comparison owns the complete parent's words, the
    child's words, exact ancestor chain and order. This proves preservation
    only; it does not interpret a condition as an occurred business event.
    """
    if issue.get('reason') != 'list_group_scope_interpretation_unsupported' or not ast:
        return None
    blocks = ast['children']
    own = [(i, b) for i, b in enumerate(blocks) if _same_record(b['source'], issue.get('source', {}))]
    if len(own) != 1:
        return None
    index, child = own[0]
    if child['role'] not in {'item', 'image_caption'} or not child['parents'] or issue.get('parent') not in child['parents']:
        return None
    chain = []
    for depth, name in enumerate(child['parents']):
        matches = [(i, b) for i, b in enumerate(blocks[:index])
            if b['role'] == 'item' and b['scope'] == child['scope']
            and b['parents'] == child['parents'][:depth] and b.get('content')
            and ''.join(n['text'] for n in b['content']['children']) == ''.join(name.split())]
        if not matches:
            return None
        i, parent = matches[-1]
        if chain and i <= chain[-1][0]:
            return None
        if name == issue['parent'] and not _same_record(parent['source'], issue.get('parent_source') or {}):
            return None
        chain.append((i, parent))
    return {'child': child['source'], 'parents': [b['source'] for _, b in chain]}


def _grammar_limit(issue, ast=None):
    # A bounded sentence reader declares its failed interpretation explicitly.
    # This classifies analysis only: exact original ownership, linked source
    # obligations, quantities and structure are checked separately below.
    if _list_scope_proof(issue, ast):
        return True
    if issue.get('reason') == 'enumeration_introduction_roles_unresolved' and ast:
        return any(b.get('printed_introduction', {}).get('source') == issue.get('source') for b in ast['children'])
    if issue.get('comparison_domain') == 'sentence_interpretation':
        return (issue.get('kind') in {'narrative', 'cjk_narrative', 'proposition', 'coordinated_modal_actions'}
                and set(issue.get('layers', ['B', 'L'])) <= {'B', 'L'})
    reason = issue.get('reason', '')
    return reason.startswith(('cjk_narrative_', 'narrative_', 'quoted_nominal_', 'entity_assignment_',
                              'business_preamble_', 'business_clause_', 'prose_clause_')) or reason in {
        'source_obligation_pending', 'source_has_no_supported_semantic_disposition',
        'cjk_measurement_sequence_incomplete', 'proposition_syntax_unsupported', 'proposition_object_unresolved',
        'cjk_circumstance_nominal_operation_unresolved'}


def _original_content_sources(source):
    """Project a joined analysis cut back onto each actual source fragment."""
    return original_source_cuts(source)


def _mixed_page_note(issue):
    outside = issue.get('outside_selection', [])
    return bool(issue.get('reason') == 'input_scope_context' and outside
                and all(d.get('kind') == 'mixed_page_selection_declaration' for d in outside))


def _complete_change_span(fact):
    logic = fact.get('logic', {})
    if logic.get('kind') != 'year_on_year_change':
        return None
    clause = fact.get('statement_source', {})
    origins = [fact.get('subject_source'), logic.get('operator_source'), fact.get('value_source'), logic.get('unit_source')]
    if not clause or not all(s and s.get('text_span') and _contains(clause, s) for s in origins):
        return None
    spans = [s['text_span'] for s in origins]
    a, b = clause['text_span']
    if spans[0][0] != a or spans[-1][1] != b or any(left[1] != right[0] for left, right in zip(spans, spans[1:])):
        return None
    return clause


def _isolated_change(fact, issues):
    clause = _complete_change_span(fact)
    if clause is None:
        return None
    a, b = clause['text_span']
    for issue in issues:
        if issue.get('reason') != 'cjk_measurement_sequence_incomplete' or not _contains(issue['source'], clause):
            continue
        fragments = [f.get('source') for f in issue.get('fragments', [])]
        if fragments and all(s and _contains(issue['source'], s) and s.get('text_span')
                             and (s['text_span'][1] <= a or b <= s['text_span'][0]) for s in fragments):
            return clause
    return None


def _tiled_owners(span, content, typed):
    """Get every owner of a contiguous source interval containing prose and a typed clause."""
    if not content or not typed or not span.get('text_span'):
        return []
    a, b = span['text_span']
    pieces = sorted((max(a, s['text_span'][0]), min(b, s['text_span'][1]), kind, ids)
                    for kind, parts in (('content', content), ('typed', typed)) for s, ids in parts
                    if s.get('text_span') and _same_record(s, span) and s['text_span'][0] < b and s['text_span'][1] > a)
    if {k for _, _, k, _ in pieces} != {'content', 'typed'}:
        return []
    cursor, owners = a, set()
    for start, stop, _, ids in pieces:
        if start != cursor:
            return []
        cursor = stop
        owners.update(ids)
    return sorted(owners) if cursor == b else []


def _fallback_blocks(ast, issues, facts=()):
    from .quantity import exact_number

    indices = [index for index, block in enumerate(ast['children'])
            if block['role'] in {'text', 'item', 'heading', 'image_caption'}
            and any(_same_record(block['source'], origin) and _grammar_limit(issue, ast)
                    for issue in issues for origin in _original_content_sources(issue.get('source', {})))
            and not any(_same_record(block['source'], origin) and not (_grammar_limit(issue, ast) or _mixed_page_note(issue))
                        for issue in issues for origin in _original_content_sources(issue.get('source', {})))]
    # A newly preserved list chain must not swallow an already typed field,
    # financial series or identity. Those records retain their binding gate.
    indices = [i for i in indices if not (
        any(_list_scope_proof(issue, ast) and _same_record(ast['children'][i]['source'], issue['source']) for issue in issues)
        and any(_same_record(ast['children'][i]['source'], fact.get('source', {}))
                and not _isolated_change(fact, issues) and (fact.get('role') in {'metric', 'identity'}
                     or exact_number(fact.get('value', '')) is not None and fact.get('qualifiers', {}).get('unit'))
                for fact in facts))]
    # Replacing just the tail of a joined, partly interpreted assertion would
    # retain its typed assertion as well and count the same responsibility
    # twice. Expand through that actual joined statement, never through a
    # neighbouring literal or a textual hit from a different source.
    for fact in facts:
        statement = fact.get('statement_source', fact.get('source', {}))
        if not statement.get('joined_fragments'):
            continue
        parts = _original_content_sources(statement)
        own = [i for i, b in enumerate(ast['children']) if any(_same_record(b['source'], s) for s in parts)]
        if (not any(i in indices for i in own) or not own
                or any(ast['children'][i]['role'] not in {'text', 'item'} for i in own)
                or any(ast['children'][i]['scope'] != ast['children'][own[0]]['scope']
                       or ast['children'][i]['parents'] != ast['children'][own[0]]['parents'] for i in own)
                or own != list(range(min(own), max(own) + 1))
                or any(not _grammar_limit(issue, ast) and any(_same_record(origin, part)
                    for origin in _original_content_sources(issue.get('source', {})) for part in parts) for issue in issues)):
            continue
        indices.extend(i for i in own if i not in indices)
    return sorted(indices)


def _contains(source, origin):
    if not _same_record(source, origin):
        return False
    return (source.get('text_span') is None or origin.get('text_span') is not None
            and source['text_span'][0] <= origin['text_span'][0] <= origin['text_span'][1] <= source['text_span'][1])


def _glossary_anchors(unit, facts, bindings):
    """Keep source-proved definitions when adjacent commentary needs paragraph comparison."""
    from .field_sequence_requirements import _DEFINITION_CONTEXT, _DEFINITION_HEAD, bound_numbered_definitions
    from .source_requirements import bound_glossary_field, plan_mixed_source

    text, origin = unit['text'], unit['source']
    if '=' not in text or not (_DEFINITION_CONTEXT.match(text) or re.match(r'(?:Notes?|Glossary|Definitions?|释义|釋義|注释|註釋)\s*[:：]', text, re.I)):
        return []
    plan = plan_mixed_source(text, origin)
    offset = origin.get('text_span', [0])[0]
    whole = {**origin, 'text_span': [offset, offset + len(text)]}
    parts = plan['fragments'] if plan and plan['rule_id'] == 'explicit_glossary_note' else [
        {'text': text, 'source': whole, 'syntax': 'sentence'}]
    local = [f for f in facts if not f.get('logic') and f['id'] in bindings and _same_record(origin, f['source'])]
    anchors = []
    for part in parts:
        value, source = part['text'], part['source']
        span = source['text_span']
        if part['syntax'] == 'glossary_definition':
            field = bound_glossary_field(part, local)
            if field is None:
                return []
            found = [field]
        elif (owner := _DEFINITION_CONTEXT.match(value)) and _DEFINITION_HEAD.match(value, owner.end()):
            found = bound_numbered_definitions(value, source, local)
            if not found:
                return []
        else:
            continue
        start, end = span
        if not anchors and part['syntax'] == 'glossary_definition':
            start = offset
        if anchors and not text[anchors[-1][1]-offset:start-offset].strip(' ;；\t\n'):
            anchors[-1][1] = end
            anchors[-1][2].extend(f['id'] for f in found)
        else:
            anchors.append([start, end, [f['id'] for f in found]])
    return [({**origin, 'text_span': [a, b]}, ident) for a, b, ids in anchors for ident in ids]


def _fixed_content_requirements(ast, indices, facts, issues, units, relations):
    """Subtract complete quantities and self-contained nominal compositions.

    Plain SVO guesses remain replaced by the approved whole-content contract.
    The bounded composed-nominal/attachment contract keeps its typed sentence
    only with a proved printed boundary and no external field-label owner.
    """
    typed = [(part, fact['id']) for fact in facts if fact.get('logic', {}).get('kind') == 'quantity_assertion'
             for part in _original_content_sources(fact['logic']['sequence_source'])]
    isolated = [(source, f['id']) for f in facts if (source := _isolated_change(f, issues))]
    bindings = {e.get('fact_id') for e in relations if e['type'] == 'field_binding'}
    for index in indices:
        isolated.extend(_glossary_anchors(units[index], facts, bindings))
    for fact in facts:
        boundary = fact.get('statement_boundary_evidence', {})
        sentence = boundary.get('sentence_source', {})
        semantic = fact.get('source', {})
        operators = fact.get('logic', {}).get('operator_path', [])
        if (fact.get('logic', {}).get('kind') != 'narrative_leaf' or len(operators) != 1
                or operators[0].get('kind') != 'proposition'
                or fact.get('field_label_evidence')
                or not (fact.get('object_phrase') or {}).get('compound')
                or not fact.get('prepositional_complements')
                or boundary.get('kind') != 'complete_printed_proposition_sentence'
                or boundary.get('semantic_source') != semantic
                or not sentence.get('text_span') or not semantic.get('text_span')
                or not _contains(sentence, semantic)):
            continue
        for unit in units:
            if not _same_record(unit['source'], sentence):
                continue
            raw = unit['text']
            offset = unit['source'].get('text_span', [0])[0]
            a, b = sentence['text_span']
            x, y = semantic['text_span']
            if (0 <= a - offset <= x - offset <= y - offset <= b - offset <= len(raw)
                    and not raw[a - offset:x - offset].strip()
                    and re.fullmatch(r'[.!?。！？]["”’」』）)\]]*\s*', raw[y - offset:b - offset])):
                typed.append((copy.deepcopy(sentence), fact['id']))
                break
    result, anchors = [], []
    for index in indices:
        block = ast['children'][index]
        whole = block['content']['source']['text_span']
        complete = [(source, ident) for source, ident in typed if source
                       and _contains(block['content']['source'], source)
                       and not any(_same_record(source, part) and part.get('text_span') is not None
                           and max(source['text_span'][0], part['text_span'][0])
                               < min(source['text_span'][1], part['text_span'][1])
                           for issue in issues for part in _original_content_sources(issue.get('source', {})))]
        complete.extend((s, ident) for s, ident in isolated if _contains(block['content']['source'], s))
        cuts = sorted({tuple(source['text_span']) for source, _ident in complete})
        spans, cursor = [], whole[0]
        for start, end in cuts:
            if cursor < start:
                spans.append([cursor, start])
            cursor = max(cursor, end)
        if cursor < whole[1]:
            spans.append([cursor, whole[1]])
        tokens = block['content']['children']
        def piece(start, end, ident, *, tokens=tokens, block=block, index=index, **extra):
            leaves = [copy.deepcopy(n) for n in tokens if start <= n['source']['text_span'][0] < end]
            if not leaves:
                return None
            source = {**copy.deepcopy(block['content']['source']), 'text_span': [start, end]}
            return {**copy.deepcopy(block), 'source': source,
                'requirement_id': ident, 'block_index': index, **extra,
                'content': {'kind': 'content_sequence', 'source': source, 'children': leaves}}
        own = [p for a, b in spans if (p := piece(a, b, f'content:{index}:{a}:{b}'))]
        result.extend(own)
        if own:
            for start, end in cuts:
                anchors.append(piece(start, end, f'typed-order:{index}:{start}:{end}',
                    comparison_role='typed_order_anchor', typed_requirement_ids=sorted({
                        ident for origin, ident in complete if origin['text_span'] == [start, end]})))
    return result, anchors


def document_order_requirements(graph):
    if 'continuous_original_document_orders' in graph:
        return graph['continuous_original_document_orders'] + graph['continuous_extra_document_orders']
    """Fix reading-order endpoints from exclusive source partitions, before retrieval."""
    content = graph['source_form_requirements']
    anchors = graph['source_form_order_anchors']
    rows = sorted([*content, *anchors], key=lambda b: (b['block_index'], b['source']['text_span'][0]))
    orders = []

    def edge(ident, left, right, role):
        return {'id': ident, 'role': role,
            'left': left['requirement_id'], 'right': right['requirement_id'],
            'sources': [copy.deepcopy(left['source']), copy.deepcopy(right['source'])]}

    for index, (left, right) in enumerate(zip(content, content[1:], strict=False)):
        if left['block_index'] == right['block_index'] and rows.index(right) != rows.index(left) + 1:
            continue  # Its actual mixed neighbours own this partition order.
        orders.append(edge(f'L:content-order:{index}', left, right, 'content_order'))
    for index, (left, right) in enumerate(zip(rows, rows[1:], strict=False)):
        if (left['block_index'] == right['block_index']
                and sum(b.get('comparison_role') == 'typed_order_anchor' for b in (left, right)) == 1):
            orders.append(edge(f'L:mixed-order:{index}', left, right, 'mixed_typed_content_order'))
    return orders


def navigation_order_requirements(graph, *, retained_fact_ids=None):
    """Ordered navigation identities; page values never select their position."""
    retained = retained_fact_ids
    if retained is None:
        retained = graph.get('comparison_coverage', {}).get('retained_semantic_requirements', {}).get('B')
    facts = graph.get('nodes', graph.get('business', []))
    entries = [f for f in facts if f.get('semantic_type') == 'toc_page'
               and (retained is None or f['id'] in retained)]
    entries.sort(key=lambda f: (f['source'].get('lines', [0])[0], f['source'].get('text_span', [0])[0]))
    return [{'id': f'L:navigation-order:{i}', 'role': 'navigation_order',
             'left': {'title': left['subject'], 'parent_path': copy.deepcopy(left['identity_facets']['toc_parent'])},
             'right': {'title': right['subject'], 'parent_path': copy.deepcopy(right['identity_facets']['toc_parent'])},
             'sources': [copy.deepcopy(left['source']), copy.deepcopy(right['source'])]}
            for i, (left, right) in enumerate(zip(entries, entries[1:], strict=False))
            if left.get('directory_evidence') == right.get('directory_evidence')]


def _expected_units(expected):
    units = []
    for target in expected['targets']:
        scopes = target.get('selected_heading_context')
        scope = [item['text'] for item in scopes] if scopes is not None else target.get('context', [])
        if target.get('cells'):
            for cell in target['cells']:
                units.append({**cell, 'kind': 'table_cell', 'text': cell.get('text', ''), 'scope': scope,
                    'table_source': target['reference'],
                    'source': {**target['reference'], 'cell': cell.get('id', cell.get('native_path')),
                               'row': cell.get('row'), 'column': cell.get('col'),
                               **({'native_path': cell['native_path']} if cell.get('native_path') is not None else {})},
                    'parents': target.get('parents', [])})
        else:
            units.append({'kind': target['kind'], 'text': target.get('raw_text', target['text']),
                          'list_span': target.get('list_span'),
                          'source': target['reference'], 'scope': scope, 'parents': target.get('parents', [])})
    return units


def _list_row_location(source):
    return _location(source), tuple(source.get('block_lines', ()))


def _parallel_field_owners(units, facts, relations=None):
    """Verify a complete row against its own fields and a distinct sibling's printed headers."""
    from .field_sequence_requirements import repeated_column_schemas

    fields = {}
    for fact in facts:
        if isinstance(fact.get('role_basis'), dict) and 'parallel_list_columns' in fact['role_basis']:
            fields.setdefault(_list_row_location(fact['source']), []).append(fact)
    if not fields:
        return {}
    entries = [(u.get('kind'), u.get('text', ''), u.get('parents', []),
                u.get('list_span') or u.get('syntax_evidence', {}).get('list_span'), u['source']) for u in units]
    peers = {_list_row_location(source): peer for source, peer in repeated_column_schemas(entries)}
    bindings = {}
    for edge in relations or ():
        if edge['type'] == 'field_binding':
            bindings.setdefault(edge.get('fact_id'), []).append(edge)
    result = {}
    for unit in units:
        loc = _list_row_location(unit['source'])
        if loc not in fields:
            continue
        peer, own, raw = peers.get(loc), fields[loc], unit['text']
        if not peer or len(own) != len(peer['columns']):
            raise ValueError('record columns require the complete schema of a different adjoining sibling')
        base = unit['source'].get('text_span', [0])[0]
        slots = []
        for fact, (column, column_source) in zip(own, peer['columns'].items(), strict=True):
            row = fact['attribute_source']
            label = fact.get('subject_source', {})
            value = fact.get('value_source', {})
            if not all(_same_record(unit['source'], s) and s.get('text_span') for s in (row, label, value)):
                raise ValueError('record field uses a different row or column')
            def literal(origin):
                a, b = origin['text_span']
                return raw[a - base:b - base]
            proof = fact['role_basis']['parallel_list_columns']
            if (fact['subject'] != column or literal(label) != column or literal(row) != fact['attribute']
                    or proof != {'row': peer['row'], 'row_source': peer['row_source'], 'column': column, 'column_source': column_source}
                    or literal(value) != fact['value']):
                raise ValueError('record field or peer evidence differs from the printed row')
            if fact.get('raw_value') is not None and literal(fact['source']) != fact['raw_value']:
                raise ValueError('record value lies outside its declared field')
            ids = [fact['id']]
            if relations is not None:
                edge, = bindings.get(fact['id'], [])
                if (edge['right'].get('subject') != column or edge['right'].get('attribute') != fact['attribute']
                        or edge['right'].get('qualifiers', {}) != fact.get('qualifiers', {})):
                    raise ValueError('record field binding conflicts with its axes')
                ids.append(edge['id'])
            slots.append((label['text_span'][0], ids))
        result[loc] = [(base, slots[0][0], [i for _, ids in slots for i in ids]),
                       *((a, slots[n+1][0] if n+1 < len(slots) else base + len(raw), ids)
                         for n, (a, ids) in enumerate(slots))]
    return result


def _row_declaration(units, index):
    """Read the declaration immediately above this list and the row's open parents."""
    from .enumeration_context import same_printed_stream

    unit = units[index]
    band = unit.get('list_span') or unit.get('syntax_evidence', {}).get('list_span')
    if not band:
        return None, []
    names = unit.get('parents', [])
    parents = []
    for prior in reversed(units[:index]):
        if prior.get('scope', []) != unit.get('scope', []) or not same_printed_stream(prior['source'], unit['source']):
            break
        if prior['kind'] == 'text':
            if len(parents) == len(names):
                return prior, list(reversed(parents))
            break
        other_band = prior.get('list_span') or prior.get('syntax_evidence', {}).get('list_span')
        if prior['kind'] not in {'item', 'list_item', 'parent_label'} or other_band != band:
            break
        depth = len(names) - len(parents) - 1
        if depth >= 0 and prior.get('parents', []) == names[:depth] and prior['text'] == names[depth]:
            parents.append({'text': prior['text'], 'source': prior['source']})
    return None, []


def _explicit_field_owners(units, facts, relations=None):
    """Keep closed records with explicit column and row identities as independently gradable facts."""
    from .field_sequence_requirements import _RECORD_ENTITY, read_field_sequence_requirements, read_labelled_record
    from .compact_requirements import read_compact_requirements, read_compact_schema
    from .series_requirements import _DATED_CHANGE, _PAIRED_CHANGE, read_series_context, read_series_requirements, repeated_change_columns

    by_source = {}
    for fact in facts:
        if fact.get('value_source'):
            by_source.setdefault(_list_row_location(fact['source']), []).append(fact)
    bindings = {e['fact_id']: e for e in relations or () if e['type'] == 'field_binding' and e.get('fact_id')}
    peers = {_list_row_location(s): peer for s, peer in repeated_change_columns(
        (u.get('kind'), u.get('text', ''), u.get('parents', []), u.get('list_span') or u.get('syntax_evidence', {}).get('list_span'),
         u['source']) for u in units)}
    result = {}
    for index, unit in enumerate(units):
        key, text = _list_row_location(unit['source']), unit.get('text', '')
        if key not in by_source:
            continue
        question = any(f.get('semantic_type') == 'printed_choice_answer' for f in by_source[key])
        if not question and not re.search(r'[;；]', text):
            continue
        dated_change = (re.match(r'^[^:：;；]+[:：]\s*(?:[於于])?(?:19|20)\d{2}年', text)
                        and re.search(r'[;；]\s*(?:[變变]化|[變变][動动])(?:率|金[額额])', text))
        blank_note = re.search(r'[;；]\s*(?:[說说]明|附[註注])\s*[:：]?\s*(?:原表留空|--|—|–)[。.]?$', text)
        compact_row = any(f.get('compact_column') for f in by_source[key])
        if question:
            decoded = read_labelled_record(text, unit['source'])
            if len(decoded['facts']) != 1 or decoded['facts'][0].get('rule_id') != 'printed_polar_question':
                continue
            field = decoded['facts'][0]
            if not any(all(f.get(k) == field[k] for k in ('attribute_source', 'value_source', 'role_basis'))
                       for f in by_source[key]):
                continue
        elif compact_row:
            header, parents = _row_declaration(units, index)
            if not header:
                continue
            schema = read_compact_schema(header['text'], header['source'])
            if not schema.get('schema') or not schema['text_projection_complete'] or schema['blockers']:
                continue
            decoded = read_compact_requirements(text, unit['source'], schema=schema, parents=parents)
        elif _DATED_CHANGE.search(text) or _PAIRED_CHANGE.search(text) or key in peers or dated_change or blank_note:
            context, parents = None, []
            if _PAIRED_CHANGE.search(text) or dated_change:
                header, parents = _row_declaration(units, index)
                if header:
                    declared = read_series_context(header['text'], header['source'])
                    if declared.get('matched') and not declared['blockers']:
                        context = declared
            decoded = read_series_requirements(text, unit['source'], context=context, peer_change=peers.get(key),
                                               parents=[p['text'] for p in parents], parent_declarations=parents)
            if dated_change and len({f['qualifiers']['period'] for f in decoded['facts'] if f['qualifiers'].get('period')}) < 2:
                continue
            if blank_note and sum(bool(f['qualifiers'].get('period')) for f in decoded['facts']) < 2:
                continue
        elif re.search(r'[;；]\s*附[註注](?:[（(]如[適适]用[）)])?\s*[:：]', text) and not re.match(r'(?:合|[总總]|小)[计計]\s*[;；]',text):
            decoded = read_field_sequence_requirements(text, unit['source'])
            if len({f['qualifiers']['period'] for f in decoded['facts'] if f['qualifiers'].get('period')}) < 2:
                continue
        elif (_RECORD_ENTITY.fullmatch(re.split('[:：;；]', text, maxsplit=1)[0].strip())
              or re.match(r'(?:姓名|[職职][務务]|Person name|Position)\s*[:：]|(?:合|[总總]|小)[计計]\s*[;；]', text, re.I)
              or re.match(r'[^;；:：]+[:：]\s*持股[總总][數数]', text)):
            decoded = read_labelled_record(text, unit['source'])
        elif re.search(r'[;；]\s*(?:Year Ended|As (?:of|at))\s+', text, re.I):
            decoded = read_field_sequence_requirements(text, unit['source'])
            periods = [f['qualifiers']['period'] for f in decoded['facts'] if f['qualifiers'].get('period')]
            if len(set(periods)) < 2 or len(periods) != len(set(periods)):
                continue
        elif '、' in text and re.search(r'(?:19|20)\d{2}年', text):
            decoded = read_labelled_record(text, unit['source'])
            if not decoded['facts'] or not all(f.get('qualifiers', {}).get('period') or f.get('qualifiers', {}).get('column_group_start')
                    or f.get('semantic_type') == 'printed_unspecified_value' for f in decoded['facts']):
                continue
        else:
            # A closed, explicitly delimited record proves its own fields.
            # The source checks below keep neighboring prose and partial rows separate.
            decoded = read_labelled_record(text, unit['source'])
            if (not decoded['facts'] or not all(f.get('rule_id') == 'printed_financial_label_scalar_record'
                    for f in decoded['facts'])):
                continue
        if not decoded['text_projection_complete'] or decoded['blockers'] or not decoded['facts']:
            continue
        slots, offset = [], unit['source'].get('text_span', [0])[0]
        start = offset
        for original in decoded['facts']:
            matches = [f for f in by_source[key] if f.get('value_source') == original['value_source']
                       and f.get('attribute') == original['attribute'] and f.get('value') == original['value']
                       and all(f.get('qualifier_sources', {}).get(role) == origin
                               for role, origin in original.get('qualifier_sources', {}).items())]
            if len(matches) != 1:
                break
            fact, = matches
            if (basis := original.get('role_basis', {}).get('peer_change_columns')) and fact.get('role_basis', {}).get('peer_change_columns') != basis:
                raise ValueError('change column does not belong to the adjoining printed two-period table')
            ids = [fact['id']]
            if relations is not None:
                edge = bindings.get(fact['id'])
                if not edge or edge['right'].get('qualifiers', {}) != fact.get('qualifiers', {}):
                    break
                ids.append(edge['id'])
            stop = fact['source']['text_span'][1]
            if slots and stop == start and any(
                    original.get('value_source') == prior.get('value_source') and prior['attribute'] != original['attribute']
                    for prior in decoded['facts']):
                slots[-1][2].extend(ids)
                continue
            if stop <= start:
                break
            slots.append((start, stop, ids))
            start = stop
        else:
            lo, _, ids = slots[-1]
            slots[-1] = (lo, offset + len(text), ids)
            result[key] = slots
    return result


def attach_document_ast(graph, expected):
    units = _expected_units(expected)
    graph['comparison_contract'] = 'document_ast'
    facts = [n for n in graph.get('nodes', graph.get('business', [])) if n.get('kind') != 'text']
    graph['document_ast'] = build_document_ast(units, facts=facts)
    graph['source_form_units'] = _fallback_blocks(graph['document_ast'], graph['unresolved'], facts)
    group_items = [i for i, b in enumerate(graph['document_ast']['children'])
                   if b.get('collection_path') or b.get('printed_introduction', {}).get('statements')]
    graph['source_form_units'] = sorted(set(graph['source_form_units']).union(group_items))
    parallel = {**_parallel_field_owners(units, facts), **_explicit_field_owners(units, facts)}
    if parallel:
        graph['source_form_units'] = [i for i in graph['source_form_units'] if _list_row_location(units[i]['source']) not in parallel]
    labels = {(_location(row['source']), row['text']) for row in category_record_labels(facts)}
    if labels:
        graph['source_form_units'] = sorted(set(graph['source_form_units']).union(
            i for i, block in enumerate(graph['document_ast']['children'])
            if block['role'] == 'item' and (_location(block['source']), units[i]['text']) in labels))
    graph['source_form_requirements'], graph['source_form_order_anchors'] = _fixed_content_requirements(
        graph['document_ast'], graph['source_form_units'], facts, graph['unresolved'], units, graph.get('relations', ()))
    # Keep every semantic-analysis limitation. A preservation proof is not a
    # forged claim that the Chinese grammar reader understood those clauses.
    graph['content_comparison_ready'] = all(any(
        _same_record(graph['document_ast']['children'][index]['source'], issue.get('source', {}))
        for index in graph['source_form_units']) for issue in graph['unresolved'])



def _bound_list_owners(projected, banks, *, raw_fields=False):
    """Verify existing counted fields/captions against their own printed list stack."""
    from .measurement_evidence import read_scalar_field
    from .three_layer import _pair_sources

    syntax = projected.get('syntax', [])
    facts = {f['id']: f for f in projected['business']}
    edges = {e['id']: e for e in projected['relations']}
    bindings = {}
    for edge in edges.values():
        if edge['type'] == 'field_binding':
            bindings.setdefault(edge.get('fact_id'), []).append(edge)
    owners = {}
    field_spans = {}
    by_source = {}
    for fact in facts.values():
        if fact['id'] in banks['B']:
            by_source.setdefault(_location(fact['source']), []).append(fact)
    labelled_parents = {}
    typed_paths = {}
    heading_links = {}
    for edge in edges.values():
        if edge['type'] == 'prose_heading_membership' and edge['id'] in banks['L']:
            heading_links.setdefault(_location(edge['source']), []).append(edge)
    for i, item in enumerate(syntax):
        loc = _location(item['source'])
        if by_source.get(loc) and item.get('syntax_evidence', {}).get('kind') in {'item', 'list_item'}:
            pairs = _pair_sources(item['text'], item['source'])
            axes = list_record_axes(pairs)
            for label, _, _, value_source in pairs:
                for fact in by_source[loc]:
                    if fact['source'] != value_source:
                        continue
                    own = bindings.get(fact['id'], [])
                    if len(own) == 1 and own[0].get('rule_id') == 'explicit_field_binding':
                        if (fact.get('record_axis') != axes.get(label)
                                or own[0].get('binding_evidence', {}).get('record_axis') != axes.get(label)):
                            raise ValueError('Record axis differs from the independent label or category in its own item')
        if item['kind'] in {'parent_label', 'item'} and len(by_source.get(loc, [])) == 1:
            pairs = _pair_sources(item['text'], item['source'])
            if len(pairs) == 1:
                label, value, label_source, value_source = pairs[0]
                fact, = by_source[loc]
                own = bindings.get(fact['id'], [])
                field_source = fact.get('source', {})
                attr_origin = fact.get('attribute_source', field_source.get('attribute_source') if raw_fields else None)
                value_origin = fact.get('value_source', field_source if raw_fields else None)
                if (label and value and _resolve(projected, item['source']) == item['text']
                        and fact.get('attribute') == label and fact.get('value') == value
                        and attr_origin == label_source and value_origin == value_source
                        and len(own) == 1 and own[0]['source'] == value_source and own[0]['id'] in banks['L']):
                    labelled_parents[loc] = [fact['id'], own[0]['id']]
        if (item['kind'] == 'parent_label' and loc not in labelled_parents
                and _resolve(projected, item['source']) == item['text']):
            # A list label may already own a heading-membership vote. Its
            # child independently checks the complete printed label as its
            # parent; a second business fact for the same label is unnecessary.
            links = [edge['id'] for edge in heading_links.get(loc, [])
                     if edge['left'] == item.get('scope') and edge['right'].get('scope') == item.get('scope')
                     and ''.join(edge['right'].get('identity', {}).get('lexical_anchor', [])) == ''.join(item['text'].split())]
            if len(links) == 1:
                labelled_parents[loc] = links
        ids = item.get('list_field_ids', [])
        dated = item.get('dated_list_field_ids', [])
        caption = item.get('list_caption_relation')
        if not ids and not dated and not caption and not (item.get('parents') and labelled_parents):
            continue
        rows = printed_list_ancestors(syntax, i)
        if not ids and not dated and not caption:
            if rows:
                proven = {_location(r['source']): labelled_parents[_location(r['source'])] for r in rows
                          if _location(r['source']) in labelled_parents}
                if proven:
                    typed_paths[loc] = (tuple(_location(r['source']) for r in rows), proven)
            continue
        names = [r['text'] for r in rows]
        if not rows or any(_resolve(projected, row['source']) != row['text'] for row in rows):
            raise ValueError('List owner differs from its open source item')
        if dated:
            duties = []
            periods = set()
            for fid in dated:
                fact = facts.get(fid, {})
                own = bindings.get(fid, [])
                if (len(own) != 1 or fact.get('row_evidence') != rows
                        or fact.get('identity_facets', {}).get('list_parents') != names
                        or own[0].get('binding_evidence', {}).get('rows') != rows
                        or own[0]['right'].get('identity_facets', {}).get('list_parents') != names
                        or not _same_record(fact.get('value_source', {}), item['source'])
                        or _resolve(projected, fact['value_source']) != fact['value']):
                    raise ValueError('Dated list field differs from its own record and printed group')
                basis = fact.get('role_basis')
                selector = basis.get('period_selector') if isinstance(basis, dict) else None
                if selector and selector.get('source') == fact.get('qualifier_sources', {}).get('period'):
                    periods.add(selector['text'])
                if fid in banks['B'] and own[0]['id'] in banks['L']:
                    duties.extend((fid, own[0]['id']))
            if len(periods) < 2 or len(set(dated)) != len(dated):
                raise ValueError('Dated list record lacks distinct printed period columns')
            if len(duties) != 2 * len(dated):
                continue
        elif caption:
            edge = edges.get(caption, {})
            if (item['kind'] != 'image_caption' or edge.get('type') != 'list_membership'
                    or edge['source'] != item['source'] or edge['left'] != names[-1]
                    or edge['right'] != {'text': item['text'], 'parents': names}
                    or edge.get('binding_evidence', {}).get('rows') != rows):
                raise ValueError('Caption membership differs from its printed source and ancestry')
            duties = [caption] if caption in banks['L'] else []
        else:
            pairs = _pair_sources(item['text'], item['source'])
            if len(ids) != len(pairs) or len(set(ids)) != len(ids):
                raise ValueError('List item field ownership differs from its printed fields')
            duties = []
            local_spans = []
            for fid, (label, value, label_source, value_source) in zip(ids, pairs, strict=True):
                fact = facts.get(fid, {})
                own = bindings.get(fid, [])
                header, measurement = read_scalar_field(label, label_source, value, value_source,
                    shared_unit=fact.get('qualifiers', {}).get('unit'), terminal=fact.get('role') != 'identity',
                    record_field=fact.get('record_axis', {}).get('role') in {'category', 'identifier'})
                attr_origin, value_origin = fact.get('attribute_source'), fact.get('value_source')
                if raw_fields and attr_origin is None and fact.get('source', {}).get('attribute_source') == label_source:
                    attr_origin = header['sources']['label'] if header['matched'] else label_source
                if raw_fields and value_origin is None and not measurement['matched']:
                    value_origin = fact.get('source')
                if (len(own) != 1 or fact.get('source') != value_source or fact.get('row_evidence') != rows
                        or fact.get('attribute') != (header['label'] if header['matched'] else label)
                        or fact.get('value') != (measurement['value'] if measurement['matched'] else value)
                        or attr_origin != (header['sources']['label'] if header['matched'] else label_source)
                        or value_origin != (measurement['sources']['value'] if measurement['matched'] else value_source)
                        or own[0]['source'] != value_source or fact.get('identity_facets', {}).get('list_parents') != names
                        or own[0]['right'].get('identity_facets', {}).get('list_parents') != names):
                    raise ValueError('List field differs from its own printed value, label or parent source')
                if fid in banks['B'] and own[0]['id'] in banks['L']:
                    duties.extend((fid, own[0]['id']))
                    end = value_source['text_span'][1]
                    offset = item['source'].get('text_span', [0])[0]
                    delimiter = re.match(r'\s*[;；]\s*|\s*[。.]*\s*$', item['text'][end - offset:])
                    local_spans.append((label_source['text_span'][0], end + (delimiter.end() if delimiter else 0),
                                        [fid, own[0]['id']]))
            if len(duties) != 2 * len(ids):
                continue
            field_spans[_list_row_location(item['source'])] = local_spans
        if duties:
            for row in rows:
                owners[_location(item['source']), row['text'], _location(row['source'])] = duties
    return owners, typed_paths, field_spans


def _source_form_owners(blocks, anchors, ast):
    """Locate the counted content or field cuts covering an original source interval."""
    prose_cuts = [(b['source'], [b['requirement_id']]) for b in blocks]
    typed_cuts = [(b['source'], b['typed_requirement_ids']) for b in anchors]

    def owners(source):
        if source.get('joined_fragments'):
            parts = [owners(origin) for origin in _original_content_sources(source)]
            return sorted({ident for part in parts for ident in part}) if parts and all(parts) else []
        if source.get('text_span') is None:
            original = next((b['content']['source'] for b in ast['children']
                             if b.get('content') and _same_record(b['source'], source)), None)
            source = original or source
        return ([b['requirement_id'] for b in blocks if _contains(b['content']['source'], source)]
                or _tiled_owners(source, prose_cuts, typed_cuts))

    return owners


def comparison_requirement_coverage(graph):
    """A compiled responsibility map, explicitly separate from acceptance.

    Reuse the independent inventory and its semantic audit. A retained analysis
    limit needs exact source ownership and every linked obligation accounted
    for; its reason name alone never waives a source/structure/binding gap.
    """
    from .requirement_graph import evaluation_projection, is_deferred_input_scope

    blocks = graph['source_form_requirements']
    ast = graph['document_ast']
    projected = evaluation_projection(graph, document_contract=False)
    from .printed_text import physical_text_atoms

    printed = physical_text_atoms(projected['text'], graph['source_obligation_inventory']['sources'],
                                  projected.get('text_projection', {}))
    retained = _without_grammar_analysis(projected, blocks, ast)
    parallel = _parallel_field_owners(projected.get('syntax', []), retained['business'], retained['relations'])
    dated_fields = _explicit_field_owners(projected.get('syntax', []), retained['business'], retained['relations'])
    banks = {'T': graph['projections']['T'], 'L': [n['id'] for n in retained['relations']],
             'B': [n['id'] for n in retained['business']]}
    list_owners, typed_paths, list_fields = _bound_list_owners(projected, banks)
    ids = set().union(*map(set, banks.values()))
    inventory = graph['source_obligation_inventory']
    obligations = {n['id']: n for n in [*inventory['obligations'], *inventory['authorized_raw_inventory']['obligations']]}
    owners = _source_form_owners(blocks, graph['source_form_order_anchors'], ast)

    responsibility = []
    for row in graph['source_obligation_coverage']['dispositions']:
        obligation = obligations[row['obligation_id']]
        content = owners(obligation.get('source', {})) if 'T' not in row.get('layers', []) else []
        semantic = sorted({ref for proof in row.get('evidence', [])
                           for ref in [proof.get('requirement'), *proof.get('relations', [])] if ref in ids})
        if row['status'] == 'pending' and 'T' not in row['layers']:
            origin = obligation['source']
            if content and any(ident in banks['B'] for ident in content):
                responsibility.append({'obligation_id': obligation['id'], 'status': 'semantic_or_structure',
                    'requirement_ids': content, 'contract': 'typed_semantics_and_structure/1',
                    'source': copy.deepcopy(origin), 'analysis_disposition': row['status'],
                    'basis': 'complete_prose_and_independent_typed_clause_cover_the_printed_interval'})
                continue
            loc = _list_row_location(origin)
            row_slots = dated_fields.get(loc) or parallel.get(loc, ())
            a, b = origin.get('text_span', [0, row_slots[-1][1] if row_slots else 0])
            proof = None
            if row_slots and row_slots[0][0] <= a < b <= row_slots[-1][1]:
                semantic = sorted({key for start, stop, keys in row_slots if max(a, start) < min(b, stop) for key in keys})
                proof = 'printed_field_value_and_record_columns' if loc in dated_fields else 'printed_field_value_and_repeated_column_sources'
            elif a < b:
                local = [keys for start, stop, keys in list_fields.get(loc, ()) if start <= a < b <= stop]
                if len(local) == 1:
                    semantic, proof = local[0], 'printed_field_value_and_local_list_ancestry'
            if proof and semantic:
                responsibility.append({'obligation_id': obligation['id'], 'status': 'semantic_or_structure',
                    'requirement_ids': semantic, 'contract': 'typed_semantics_and_structure/1',
                    'source': copy.deepcopy(origin), 'analysis_disposition': row['status'], 'basis': proof})
                continue
        if row['status'] != 'pending':
            status = 'content' if content and not semantic else 'semantic_or_structure'
        elif content:
            status = 'content'
        elif any(is_deferred_input_scope(graph['sample_id'], issue)
                 and obligation['id'] in issue.get('source_obligation_ids', []) for issue in graph['unresolved']):
            status = 'deferred_input_scope'
        else:
            status = 'blocking'
        responsibility.append({'obligation_id': obligation['id'], 'status': status,
            'requirement_ids': content if status == 'content' else semantic,
            'contract': 'document_content_preservation/1' if status == 'content' else 'typed_semantics_and_structure/1',
            'source': copy.deepcopy(obligation.get('source', {})),
            'analysis_disposition': row['status']})
    by_obligation = {row['obligation_id']: row for row in responsibility}
    limitations = []
    for issue in graph['unresolved']:
        linked = issue.get('source_obligation_ids', [])
        content = owners(issue.get('source', {}))
        list_scope = _list_scope_proof(issue, ast)
        list_parents_owned = not list_scope or all(owners(parent) for parent in list_scope['parents'])
        path, fields = typed_paths.get(_location(issue.get('source', {})), ((), {}))
        if is_deferred_input_scope(graph['sample_id'], issue):
            status = 'deferred_input_scope'
        elif (issue.get('reason') == 'source_obligation_pending'
              and (owner := by_obligation.get(issue.get('obligation_id'), {})).get('basis') in {
                  'printed_field_value_and_record_columns', 'printed_field_value_and_repeated_column_sources', 'printed_field_value_and_local_list_ancestry'}
              and _contains(owner['source'], issue['source'])):
            limitations.append({'issue_id': issue['id'], 'status': 'semantic_or_structure', 'obligation_ids': [owner['obligation_id']],
                'requirement_ids': list(owner['requirement_ids']),
                'contract': 'typed_semantics_and_structure/1', 'source': copy.deepcopy(issue['source']),
                'basis': owner['basis']})
            continue
        elif (issue.get('reason') == 'list_group_scope_interpretation_unsupported'
              and (typed := list_owners.get((_location(issue['source']), issue.get('parent'),
                                             _location(issue.get('parent_source') or {}))))
              and all(by_obligation[n]['status'] != 'blocking' for n in linked)):
            limitations.append({'issue_id': issue['id'], 'status': 'semantic_or_structure',
                'obligation_ids': copy.deepcopy(linked), 'requirement_ids': list(typed),
                'contract': 'typed_semantics_and_structure/1', 'source': copy.deepcopy(issue['source']),
                'basis': 'existing_counted_field_or_caption_owns_the_printed_list_ancestry'})
            continue
        elif (list_scope and not list_parents_owned and content
              and path == tuple(_location(p) for p in list_scope['parents'])
              and all(owners(p) or _location(p) in fields for p in list_scope['parents'])
              and all(by_obligation[n]['status'] != 'blocking' for n in linked)):
            duties = {d for p in list_scope['parents'] for d in (owners(p) or fields[_location(p)])}
            limitations.append({'issue_id': issue['id'], 'status': 'semantic_or_structure',
                'obligation_ids': list(linked), 'requirement_ids': sorted(duties.union(content)),
                'contract': 'typed_semantics_and_structure/1', 'source': copy.deepcopy(issue['source']),
                'basis': 'complete_child_content_and_its_printed_parent_field', 'parent_sources': list_scope['parents']})
            continue
        elif (_grammar_limit(issue, ast) and content and list_parents_owned and 'T' not in issue.get('layers', [])
              and all(by_obligation[n]['status'] != 'blocking' for n in linked)):
            status = 'language_analysis_only'
        else:
            status = 'blocking'
        limitations.append({'issue_id': issue['id'], 'status': status, 'obligation_ids': copy.deepcopy(linked),
            'requirement_ids': content, 'contract': 'document_content_preservation/1' if content else None,
            'source': copy.deepcopy(issue.get('source', {})),
            'basis': 'complete_ordered_content_owns_this_exact_source_and_linked_obligations' if status == 'language_analysis_only' else status})
    return {'source_complete': inventory['source_complete'], 'structure_complete': True,
        'responsibility_complete': not any(r['status'] == 'blocking' for r in [*responsibility, *limitations]),
        'obligations': responsibility, 'analysis_limitations': limitations,
        'retained_semantic_requirements': banks,
        'printed_text_requirements': [atom['id'] for atom in printed],
        **({'field_qualifier_ownership': retained['field_qualifier_ownership']} if retained.get('field_qualifier_ownership') else {}),
        'content_relation_ownership': copy.deepcopy(retained['content_relation_ownership']),
        'content_requirement_ids': [b['requirement_id'] for b in blocks],
        'mixed_order_requirement_ids': [e['id'] for e in document_order_requirements(graph)
                                       if e['role'] == 'mixed_typed_content_order'],
        'navigation_order_requirement_ids': [e['id'] for e in navigation_order_requirements(graph, retained_fact_ids=banks['B'])],
        'list_scope_ownership': [{'issue_id': issue['id'], **proof,
            'requirement_ids': sorted({ident for source in [proof['child'], *proof['parents']] for ident in owners(source)})}
            for issue in graph['unresolved'] if (proof := _list_scope_proof(issue, ast))
            and any(row['issue_id'] == issue['id'] and row['status'] == 'language_analysis_only' for row in limitations)],
        'required_capabilities': sorted({'source_span_capacity', 'bidirectional_partition', 'bounded_many_to_many',
            'order_without_value_selection', 'four_state_boundary', 'mixed_typed_content_ownership',
            'protected_structure_barriers', *({'mixed_typed_content_order'} if graph['source_form_order_anchors'] else set()),
            *({'statement_parent_scope_single_vote'} if retained['content_relation_ownership'] else set()),
            *({'literal_navigation_role'} if any(f.get('semantic_type') == 'toc_page' for f in retained['business']) else set()),
            *({'nested_content_scope'} if any(_list_scope_proof(issue, ast) for issue in graph['unresolved']) else set()),
            *({'printed_list_field_scope'} if any(r['basis'] in {'complete_child_content_and_its_printed_parent_field',
                 'existing_counted_field_or_caption_owns_the_printed_list_ancestry'} for r in limitations) else set()),
            *({'sibling_record_axis'} if any(f.get('record_axis') for f in retained['business']) else set()),
            *retained.get('required_matcher_features', [])}),
        'independent_acceptance': 'not_established_by_compilation'}

def validate_document_requirements(graph):
    from .requirement_graph import _semantic_literal

    selection = graph['source_obligation_inventory']['selection']
    expected = {'unresolved': graph['unresolved'], 'nodes': graph['nodes'], 'relations': graph['relations']}
    attach_document_ast(expected, selection)
    for key in ('document_ast', 'source_form_units', 'source_form_requirements', 'source_form_order_anchors', 'content_comparison_ready'):
        if graph.get(key) != expected[key]:
            raise ValueError('document AST differs from its complete authorized selection: ' + key)
    for block in graph['document_ast']['children']:
        if block['content'] is not None:
            validate_content_ast(block['content'], lambda source: _semantic_literal(graph['sources'], source))
    for block in graph['source_form_requirements']:
        validate_content_ast(block['content'], lambda source: _semantic_literal(graph['sources'], source))
    for block in graph['source_form_order_anchors']:
        validate_content_ast(block['content'], lambda source: _semantic_literal(graph['sources'], source))
    if graph.get('comparison_coverage') != comparison_requirement_coverage(graph):
        raise ValueError('comparison responsibility coverage differs from its source obligations')


def _resolve(graph, source):
    candidates = graph.get('text_projection', {}).get('source_fragments', [])
    candidates = [*candidates, *graph.get('text_projection', {}).get('source_cells', [])]
    for item in candidates:
        origin = item.get('source', {})
        if not _same_record(origin, source):
            continue
        if any(origin.get(key) != source.get(key) for key in ('block',) if key in origin and key in source):
            continue
        text = item.get('text', '')
        bounds = origin.get('text_span', [0, len(text)])
        cut = source.get('text_span', bounds)
        if bounds[0] <= cut[0] <= cut[1] <= bounds[0] + len(text):
            return text[cut[0] - bounds[0]:cut[1] - bounds[0]]
    return None


def _without_grammar_analysis(graph, blocks, ast=None):
    result = copy.deepcopy(graph)
    sources = [block['content']['source'] if block.get('content', {}).get('kind') == 'content_sequence'
               else block['source'] for block in blocks]
    clause_parts = [(source, [fact['id']]) for fact in graph.get('business', [])
                    if (source := _isolated_change(fact, graph.get('blockers', [])))]
    prose_parts = [(source, ['content']) for source in sources]

    def covered(item):
        origin = item.get('source', {})
        def owned(origin):
            if origin.get('text_span') is None:
                literal = _resolve(graph, origin)
                if isinstance(literal, str):
                    origin = {**origin, 'text_span': [0, len(literal)]}
            return any(_contains(source, origin) for source in sources)
        parts = _original_content_sources(origin)
        return bool(parts) and all(owned(part) for part in parts)

    def replaceable(issue):
        document = ast or graph.get('document_ast')
        proof = _list_scope_proof(issue, document)
        return (_grammar_limit(issue, document)
                and (not proof or all(covered({'source': parent}) for parent in proof['parents'])))

    def resolved_limit(issue):
        if issue.get('category') == 'unadjudicated_extra_content' and issue.get('reason') == 'unbound_numeric_text':
            # A signed percentage can be the complete text below a metric heading.
            # The counted block checks that heading, the sign, the number and the unit.
            raw = _resolve(graph, issue.get('source', {}))
            return (isinstance(raw, str) and raw == issue.get('text') and covered(issue)
                    and re.fullmatch(r'[+＋−-]?\d+(?:[.．]\d+)?[%％]', raw.strip()) is not None)
        if not replaceable(issue):
            return False
        if covered(issue):
            return True
        origin = issue.get('source', {})
        if clause_parts and not origin.get('text_span') and isinstance(raw := _resolve(graph, origin), str):
            origin = {**origin, 'text_span': [0, len(raw)]}
        return bool(clause_parts and _tiled_owners(origin, prose_parts, clause_parts))

    removed_facts = {fact['id'] for fact in result['business'] if covered(fact)}
    result['business'] = [fact for fact in result['business'] if fact['id'] not in removed_facts]
    retained_fact_ids = {fact['id'] for fact in result['business']}

    def printed_label_scope(edge, block, scope):
        label = edge.get('field_label_evidence', {})
        return (block.get('content') and label.get('role') == 'printed_field_label' and isinstance(label.get('text'), str)
                and scope == block.get('scope', []) + [label['text']]
                and _resolve(graph, label.get('source', {})) == label['text']
                and all(_contains(block['content']['source'], source)
                        for source in _original_content_sources(label.get('source', {}))))

    def scope_owner(edge):
        # A content requirement owns its particular statement's parent scope.
        # The relation's type or a shared heading/line alone proves nothing:
        # both endpoints, the original cuts and independent scope provenance
        # must describe precisely that same already-owned duty.
        scope = edge.get('left')
        proof = edge.get('scope_evidence', {})
        if (edge.get('type') != 'prose_heading_membership'
                or not isinstance(scope, list) or edge.get('right', {}).get('scope') != scope
                or edge.get('fact_id') in retained_fact_ids
                or proof.get('kind') != 'unit_declared_scope' or proof.get('scope') != scope
                or not proof.get('sources')):
            return None
        owners = []
        for source in [edge.get('source', {}), *proof['sources']]:
            parts = _original_content_sources(source)
            if not parts:
                return None
            for origin in parts:
                if origin.get('text_span') is None:
                    literal = _resolve(graph, origin)
                    if not isinstance(literal, str):
                        return None
                    origin = {**origin, 'text_span': [0, len(literal)]}
                matches = [(index, block) for index, block in enumerate(blocks)
                    if (block.get('scope') == scope or printed_label_scope(edge, block, scope))
                    and (block.get('role') in {'text', 'item'} or block.get('role') == 'image_caption'
                         and edge['right'].get('identity') == {'role': 'image_caption', 'caption': _resolve(graph, origin)})
                    and block.get('requirement_id') and block.get('content')
                    and _contains(block['content']['source'], origin)]
                if len(matches) != 1:
                    return None
                index, block = matches[0]
                owners.append({'requirement_id': block['requirement_id'],
                    'counted_relation_id': f'L:content:{index}',
                    'source': copy.deepcopy(block['content']['source']),
                    'scope': copy.deepcopy(block['scope']), 'parents': copy.deepcopy(block['parents'])})
        unique = {owner['requirement_id']: owner for owner in owners}
        return {'analysis_relation_id': edge['id'], 'relation': 'statement_parent_scope',
            'source': copy.deepcopy(edge['source']), 'parent_scope': copy.deepcopy(scope),
            'owners': list(unique.values()),
            'basis': 'same_source_statement_and_declared_parent_scope_owned_before_candidate_reading'}

    scope_ownership = [proof for edge in result['relations'] if (proof := scope_owner(edge)) is not None]
    for edge in result['relations']:
        if edge.get('type') != 'heading_parent' or not edge.get('field_label_evidence'):
            continue
        origin = copy.deepcopy(edge['source'])
        if origin.get('text_span') is None:
            literal = _resolve(graph, origin)
            if not isinstance(literal, str):
                continue
            origin['text_span'] = [0, len(literal)]
        for index, block in enumerate(blocks):
            if (not block.get('content') or not block.get('scope')
                    or edge.get('left') != block['scope'][-1]
                    or edge.get('right') != edge['field_label_evidence'].get('text')
                    or not printed_label_scope(edge, block, edge.get('required_scope'))
                    or not all(_contains(block['content']['source'], source)
                               for source in _original_content_sources(origin))):
                continue
            scope_ownership.append({'analysis_relation_id': edge['id'], 'relation': 'printed_local_label_parent',
                'source': copy.deepcopy(edge['source']), 'label': copy.deepcopy(edge['field_label_evidence']),
                'owners': [{'requirement_id': block['requirement_id'], 'counted_relation_id': f'L:content:{index}',
                    'source': copy.deepcopy(block['content']['source']), 'scope': copy.deepcopy(block['scope']),
                    'parents': copy.deepcopy(block['parents'])}],
                'basis': 'same_complete_statement_owns_its_printed_label_body_and_outer_parent'})
            break
    # Only the newly proved nested-content contract owns this exact list
    # membership too. Other list relations stay independent, including a
    # same-line relation whose endpoints or parent provenance differ.
    for edge in result['relations']:
        if edge.get('type') != 'list_membership' or set(edge.get('right', {})) != {'text'}:
            continue
        document = ast or graph.get('document_ast')
        for issue in graph.get('blockers', []):
            proof = _list_scope_proof(issue, document)
            if not proof or not _same_record(edge['source'], proof['child']):
                continue
            child = next(b for b in document['children'] if _same_record(b['source'], proof['child']))
            if (edge['left'] != child['parents'][-1]
                    or ''.join(edge['right']['text'].split()) != ''.join(n['text'] for n in child['content']['children'])
                    or not covered(edge) or not all(covered({'source': p}) for p in proof['parents'])):
                continue
            owners = [(index, block) for index, block in enumerate(blocks)
                if block.get('content') and block.get('parents') == child['parents']
                and block.get('scope') == child['scope']
                and _contains(block['content']['source'], child['content']['source'])]
            if len(owners) != 1:
                continue
            index, block = owners[0]
            scope_ownership.append({'analysis_relation_id': edge['id'], 'relation': 'printed_list_parent_scope',
                'source': copy.deepcopy(edge['source']), 'parent_scope': copy.deepcopy(child['parents']),
                'parent_sources': copy.deepcopy(proof['parents']),
                'owners': [{'requirement_id': block['requirement_id'], 'counted_relation_id': f'L:content:{index}',
                    'source': copy.deepcopy(block['content']['source']), 'scope': copy.deepcopy(block['scope']),
                    'parents': copy.deepcopy(block['parents'])}],
                'basis': 'same_complete_printed_parent_chain_and_child_owned_before_candidate_reading'})
            break
    # A complete-content order path already owns the order of the same two
    # independently sourced prose endpoints. Keep only that counted owner;
    # an ambiguous endpoint or a partial/typed partition cannot transfer it.
    for edge in result['relations']:
        if edge.get('type') != 'prose_reading_order':
            continue
        owners, origins = [], []
        for side in ('left', 'right'):
            endpoint = edge.get(side, {})
            if not isinstance(endpoint, dict):
                break
            matches = [p for p in graph.get('prose_endpoints', [])
                       if p.get('identity') == endpoint.get('identity') and p.get('scope') == endpoint.get('scope')]
            if len(matches) != 1:
                break
            origin = matches[0]['source']
            if side == 'right' and not _same_record(origin, edge['source']):
                break
            literal = _resolve(graph, origin)
            if not isinstance(literal, str):
                break
            whole = {**origin, 'text_span': origin.get('text_span', [0, len(literal)])}
            own = [(i, b) for i, b in enumerate(blocks) if b.get('content')
                   and (b.get('scope') == endpoint.get('scope') or printed_label_scope(edge, b, endpoint.get('scope')))
                   and all(_contains(b['content']['source'], source) for source in _original_content_sources(whole))]
            if len(own) != 1:
                break
            owners.append(own[0])
            origins.append(whole)
        if len(owners) != 2 or owners[0][0] > owners[1][0]:
            continue
        a, b = owners[0][0], owners[1][0]
        if a == b:
            if origins[0]['text_span'][1] > origins[1]['text_span'][0]:
                continue
            block = owners[0][1]
            scope_ownership.append({'analysis_relation_id': edge['id'], 'relation': 'printed_intra_statement_order',
                'source': copy.deepcopy(edge['source']), 'operand_sources': copy.deepcopy(origins),
                'owners': [{'requirement_id': block['requirement_id'], 'counted_relation_id': f'L:content:{a}',
                    'source': copy.deepcopy(block['content']['source']), 'scope': copy.deepcopy(block['scope']),
                    'parents': copy.deepcopy(block['parents'])}],
                'basis': 'same_complete_ordered_statement_owns_both_nonoverlapping_clause_sources'})
            continue
        order_ids = [f'L:content-order:{i}' for i in range(a, b)]
        actual_orders = {e['id'] for e in document_order_requirements({
            'source_form_requirements': blocks, 'source_form_order_anchors': graph.get('source_form_order_anchors', [])})}
        if not set(order_ids) <= actual_orders:
            continue
        # The immutable content chain supplies every intervening order edge.
        scope_ownership.append({'analysis_relation_id': edge['id'], 'relation': 'printed_statement_order',
            'source': copy.deepcopy(edge['source']),
            'owners': [{'requirement_id': block['requirement_id'], 'source': copy.deepcopy(block['content']['source'])}
                       for _, block in owners],
            'counted_relation_ids': order_ids,
            'basis': 'same_unique_source_endpoints_and_complete_content_order_path'})
    transferred_scopes = {proof['analysis_relation_id'] for proof in scope_ownership}
    result['content_relation_ownership'] = scope_ownership
    fields = {f['id']: dims for f in result['business'] if (dims := field_caption_dimensions(f))}
    if fields:
        bindings = {}
        for edge in result['relations']:
            if edge['type'] == 'field_binding' and edge.get('fact_id') in fields:
                bindings.setdefault(edge['fact_id'], []).append(edge)
        ownership = []
        for edge in result['relations']:
            fid = edge.get('fact_id')
            if edge['type'] != 'qualifier_scope' or len(bindings.get(fid, [])) != 1:
                continue
            owner = bindings[fid][0]
            key, literal = edge['left']['type'], edge['left']['text']
            source = fields[fid].get(key)
            evidence = edge.get('binding_evidence', {})
            if (source and edge['right'] == owner['right'] and edge['source'] == source
                    and owner['right']['qualifiers'].get(key) == literal and _resolve(graph, source) == literal
                    and evidence.get('statement_source') == owner['source'] and evidence.get('qualifier_source') == source):
                ownership.append({'analysis_relation_id': edge['id'], 'counted_relation_id': owner['id'],
                                  'fact_id': fid, 'dimension': key, 'source': copy.deepcopy(source)})
        if ownership:
            result['field_qualifier_ownership'] = ownership
            transferred_scopes.update(proof['analysis_relation_id'] for proof in ownership)
    for name in ('logical_statements', 'semantic_operands', 'semantic_operand_relations', 'explicit_references',
                 'reference_roles', 'reference_dispositions'):
        result[name] = [item for item in result.get(name, []) if not covered(item)]
    if clause_parts:
        from .cjk_measurement_requirements import read_cjk_measurements

        by_id = {f['id']: f for f in result['business']}
        for index, tree in enumerate(result['logical_statements']):
            if (tree.get('kind') != 'cjk_measurement_sequence' or tree.get('period') or not tree.get('unresolved')
                    or len(tree.get('clauses', [])) != 1 or not _tiled_owners(tree['source'], prose_parts, clause_parts)):
                continue
            for clause, ids in clause_parts:
                fact = by_id.get(ids[0])
                if not fact or tree['clauses'] != [fact.get('logic')] or clause != fact['logic']['source']:
                    continue
                raw = _resolve(graph, clause)
                readback = read_cjk_measurements(raw, clause, scope=fact.get('scope', [])) if raw else {}
                if not readback.get('complete') or len(readback['facts']) != 1:
                    continue
                standalone = readback['facts'][0]['logic']
                if standalone == {**fact['logic'], 'sequence_source': clause}:
                    fact['logic'] = standalone
                    result['logical_statements'][index], = readback['logic']
                    break
    # The counted paragraph can already own a heading's text while a
    # surviving numeric row still needs that same source to verify its group.
    group_locations = {_list_row_location(row['source']) for fact in result['business']
                       for row in fact.get('row_evidence', []) if row.get('role') in {'row_group', 'list_parent'}}
    syntax = []
    for item in result.get('syntax', []):
        if item.get('kind') == 'parent_label' and _list_row_location(item['source']) in group_locations:
            syntax.append(item)
            continue
        if covered(item):
            continue
        text, origin = item.get('text', ''), item['source']
        start = origin.get('text_span', [0])[0]
        end = start + len(text)
        excluded = sorted((max(start, source['text_span'][0]), min(end, source['text_span'][1]))
                          for source in sources if _same_record(source, origin) and source.get('text_span')
                          and max(start, source['text_span'][0]) < min(end, source['text_span'][1]))
        if not excluded:
            syntax.append(item)
            continue
        cursor, remaining = start, []
        for a, b in excluded:
            if cursor < a:
                remaining.append((cursor, a))
            cursor = max(cursor, b)
        if cursor < end:
            remaining.append((cursor, end))
        for a, b in remaining:
            raw = text[a - start:b - start]
            if not raw.strip():
                continue
            own = {**copy.deepcopy(item), 'text': raw, 'source': {**origin, 'text_span': [a, b]}}
            evidence = own.get('syntax_evidence', {})
            if 'item_source' in evidence:
                evidence.update(item_source=copy.deepcopy(own['source']), item_text=raw)
            syntax.append(own)
    result['syntax'] = syntax
    layout_types = {'prose_heading_membership', 'prose_reading_order', 'heading_parent', 'heading_membership',
                    'heading_order', 'list_membership'}
    # A date printed in the prose can still qualify a separately counted measurement.
    dated_facts = {fact['id'] for fact in result['business'] if fact.get('rule_id') == 'printed_cjk_measurement_clause'}
    result['relations'] = [edge for edge in result['relations'] if edge.get('fact_id') not in removed_facts
                           and edge['id'] not in transferred_scopes
                           and (not covered(edge) or edge['type'] in layout_types
                                or edge['type'] == 'qualifier_scope' and edge['left'].get('type') == 'period'
                                and edge.get('fact_id') in dated_facts)]
    for name in ('blockers', 'pending_requirements'):
        result[name] = [issue for issue in result.get(name, []) if not resolved_limit(issue)]
    result['candidate_issues'] = [issue for issue in result.get('candidate_issues', [])
                                  if not resolved_limit(issue)]
    # Runtime feature discovery still verifies every retained typed tree.
    # Features belonging solely to replaced partial trees are not requirements
    # of a source-form proof. No source or target is removed from that proof.
    from .represented_feature_comparison import REPRESENTED_FEATURES, represented_feature_checks
    from .requirement_ast import AST_FEATURES, _feature_present

    probe = {**result, 'required_matcher_features': []}
    represented = set(represented_feature_checks(probe, lambda source: _resolve(result, source))['features'])
    result['required_matcher_features'] = [feature for feature in result.get('required_matcher_features', [])
        if (feature not in AST_FEATURES or _feature_present(feature, result.get('logical_statements', [])))
        and (feature not in REPRESENTED_FEATURES or feature in represented)]
    if 'requirement_ledger' in result:
        result['requirement_ledger'] = copy.deepcopy(result['business'])
    result.pop('comparison_contract', None)
    return result
