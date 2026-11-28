"""Source-aware recursive comparison of bounded semantic requirement trees.

This module does not parse answers or read files. A caller supplies interpreted
trees and, optionally, an independent source resolver. Provenance is checked on
each side rather than compared between different documents. Every semantic key
is retained, including attachment, scope, direction and operator placement.
"""

from __future__ import annotations

import copy
import re


_PROVENANCE = {"id", "rule_id", "record_id", "source", "source_id", "sources", "span", "text_span", "cell_text_span", "joined_span",
               "status", "complete", "unresolved", "pending", "record_evidence", "field_label_evidence", "subject_binding_evidence"}
_CONTENT_OPERATORS = ('不得', '不能', '沒有', '没有', '不超過', '不超过', '至少', '最少', '以上', '以下',
                      '過半數', '过半数', '主要', '僅', '仅', '全部', '所有', '均', '必須', '必须', '應當', '应当')
_CONTENT_UNITS = ('人民幣', '人民币', '億元', '亿元', '百萬元', '百万元', '萬元', '万元', '小時', '小时',
                  '季度', '年度', '年', '月', '日', '天', '名', '位', '人', '次', '元', '%')
_CONTENT_NUMBER = re.compile(r'\d+(?:,\d{3})*(?:\.\d+)?')
_CONTENT_TOKEN = re.compile('|'.join(map(re.escape, sorted(
    {*_CONTENT_OPERATORS, *_CONTENT_UNITS}, key=lambda value: (-len(value), value))))
    + r'|\d+(?:,\d{3})*(?:\.\d+)?|[A-Za-z]+|[^\s]')

# A lexical digit sequence alone proves no amount, duration, date or identifier
# role. Only these already supported printed measurement units supply a local
# quantity basis; calendar suffixes deliberately do not do so.
_CONTENT_MEASURE_UNITS = tuple(sorted(set(_CONTENT_UNITS) - {'年', '月', '日', '年度', '季度'}, key=len, reverse=True))
_CONTENT_CURRENCIES = ('人民幣', '人民币', '$', '¥', '￥', '€', '£')


def _content_numeric_context(original, start, end, source):
    right, left = original[end:], original[:start]
    unit = next((text for text in _CONTENT_MEASURE_UNITS if right.lstrip().startswith(text)), None)
    if unit is not None:
        unit_start = end + len(right) - len(right.lstrip())
    else:
        unit = next((text for text in _CONTENT_CURRENCIES if left.rstrip().endswith(text)), None)
        unit_start = len(left.rstrip()) - len(unit) if unit is not None else None
    # An adjoining Latin name or code does not become a quantity merely because
    # its last letter also resembles a unit or currency spelling.
    if unit is None or (start and re.match(r'[A-Za-z_]', original[start - 1])):
        return {'dimension': 'literal', 'unit': None}
    offset = source.get('text_span', [0])[0]
    return {'dimension': 'number', 'unit': {'text': unit, 'source': {
        **copy.deepcopy(source), 'text_span': [offset + unit_start, offset + unit_start + len(unit)]}}}


def _content_role(text, original='', start=0, end=0):
    numeric_unit = text in _CONTENT_UNITS and (bool(re.compile(r'\d\s*$').search(original, 0, start))
        or text in {'人民幣', '人民币'} and bool(re.compile(r'\s*\d').match(original, end)))
    return ('number' if _CONTENT_NUMBER.fullmatch(text) else 'operator' if text in _CONTENT_OPERATORS
            else 'unit' if numeric_unit else 'literal')


def read_content_ast(text, source):
    """Expose an ordered, lossless content AST; infer no Chinese sentence roles.

    Spaces between tokens are presentation; word boundaries, punctuation,
    numbers, printed operators and units remain individual source-bound leaves.
    The contract is preservation, not a claim to understand an unseen grammar.
    """
    offset = source.get('text_span', [0])[0]
    origin = {**copy.deepcopy(source), 'text_span': [offset, offset + len(text)]}
    result = {'kind': 'content_sequence', 'source': origin, 'children': [
        {'kind': 'content_token', 'role': _content_role(match[0], text, match.start(), match.end()), 'text': match[0],
         'source': {**copy.deepcopy(source), 'text_span': [offset + match.start(), offset + match.end()]}}
        for match in _CONTENT_TOKEN.finditer(text)]}
    for child in result['children']:
        if child['role'] == 'number':
            start, end = child['source']['text_span']
            child['numeric_context'] = _content_numeric_context(text, start - offset, end - offset, source)
    return result


def validate_content_ast(node, resolve):
    """Independently check leaf coverage, order, roles and original source cuts."""
    if node.get('kind') == 'content_join':
        if len(node.get('children', [])) < 2 or any(child.get('kind') != 'content_sequence' for child in node['children']):
            raise ValueError('content join needs complete original adjacent fragments')
        for child in node['children']:
            validate_content_ast(child, resolve)
        return
    source = node.get('source', {})
    literal = resolve(source)
    bounds = source.get('text_span')
    if (isinstance(literal, str) and not literal.strip() and source.get('cell') and isinstance(bounds, (list, tuple)) and len(bounds) == 2
            and bounds[1] - bounds[0] == len(literal) and node.get('kind') == 'content_sequence' and node.get('children') == []):
        return  # An actual empty cell is retained, never converted into zero.
    if (node.get('kind') != 'content_sequence' or not isinstance(literal, str) or not literal.strip()
            or not isinstance(bounds, (list, tuple)) or len(bounds) != 2 or bounds[1] - bounds[0] != len(literal)):
        raise ValueError('content AST lacks its complete original source')
    cursor = bounds[0]
    for child in node.get('children', []):
        origin = child.get('source', {})
        cut = origin.get('text_span')
        if (child.get('kind') != 'content_token' or not isinstance(cut, (list, tuple)) or len(cut) != 2
                or not cursor <= cut[0] < cut[1] <= bounds[1]
                or any(origin.get(key) != source.get(key) for key in ('path', 'lines', 'cell', 'block', 'native_path'))
                or literal[cursor - bounds[0]:cut[0] - bounds[0]].strip()
                or literal[cut[0] - bounds[0]:cut[1] - bounds[0]] != child.get('text')
                or child.get('role') != _content_role(child.get('text', ''), literal,
                    cut[0] - bounds[0], cut[1] - bounds[0])
                or (child.get('role') == 'number' and child.get('numeric_context') != _content_numeric_context(
                    literal, cut[0] - bounds[0], cut[1] - bounds[0], source))):
            raise ValueError('content AST leaf was omitted, reordered, forged or borrowed')
        cursor = cut[1]
    if literal[cursor - bounds[0]:].strip() or not node.get('children'):
        raise ValueError('content AST silently omits source content')
    # Prevent merging two words/leaves into a new opaque leaf while retaining
    # the complete literal. This checks lexical representation, not semantics.
    if [child['text'] for child in node['children']] != [m[0] for m in _CONTENT_TOKEN.finditer(literal)]:
        raise ValueError('content AST changed its lexical boundaries')


def build_document_ast(units, *, facts=()):
    """Keep producer document structure and content; never access expected."""
    from .enumeration_context import attach_printed_introductions
    from .record_ast import attach_records
    from .text_projection import table_cell_structure

    blocks, kept_units = [], []
    for unit in units:
        text, source = unit.get('text'), unit.get('source', unit.get('reference'))
        if isinstance(source, dict) and not (isinstance(text, str) and text.strip()) and unit.get('kind') not in {'text', 'item', 'table_cell'}:
            blocks.append({'kind': 'document_block', 'role': unit.get('kind', 'unknown'),
                           'scope': copy.deepcopy(unit.get('scope', [])),
                           'parents': copy.deepcopy(unit.get('parents', [])),
                           'source': copy.deepcopy(source), 'content': None, 'structural_barrier': True})
            kept_units.append(unit)
            continue
        if not isinstance(text, str) or not isinstance(source, dict) or not text.strip() and unit.get('kind') != 'table_cell':
            continue
        scope = copy.deepcopy(unit.get('scope', unit.get('context', [])))
        if unit.get('kind') == 'heading' and scope[-1:] == [text]:
            scope = scope[:-1]
        blocks.append({'kind': 'document_block', 'role': unit.get('kind', 'text'),
                       'scope': scope,
                       'parents': copy.deepcopy(unit.get('parents', [])),
                       'source': copy.deepcopy(source), 'content': read_content_ast(text, source)})
        if unit.get('kind') == 'table_cell':
            blocks[-1]['cell_structure'] = table_cell_structure(unit)
        if unit.get('native_list_source'):
            blocks[-1]['native_list_source'] = copy.deepcopy(unit['native_list_source'])
        kept_units.append(unit)
    attach_records(blocks, kept_units, facts)
    attach_printed_introductions(blocks, kept_units)
    return {'kind': 'document', 'children': blocks}


DOCUMENT_ALIGNMENT_LIMIT = 8
def _day_month(leaves):
    from .period_evidence import _MONTH

    if len(leaves) < 2 or not re.fullmatch(r'[0-9]{1,2}', leaves[0]['text']):
        return None
    day, month = int(leaves[0]['text']), _MONTH.get(leaves[1]['text'].casefold())
    if month and 1 <= day <= (29 if month == 2 else 30 if month in {4, 6, 9, 11} else 31):
        return day, month
    return None


def _calendar_entry(content):
    """Read a day-month slot and the text that follows it in an event."""
    joined = content.get('kind') == 'content_join'
    if joined and not 2 <= len(content.get('children', ())) <= DOCUMENT_ALIGNMENT_LIMIT:
        return None
    if not joined and content.get('kind') != 'content_sequence':
        return None
    marker = content['children'][0]['children'] if joined else content['children']
    if not (date := _day_month(marker)):
        return None
    colon = len(marker) >= 3 and marker[2]['text'] in {':', '：'}
    start = 3 if colon else 2
    if joined:
        if len(marker) != start:
            return None
        body = [leaf for part in content['children'][1:] for leaf in part['children']]
    else:
        if len(marker) < 4:
            return None
        # Unpunctuated dates in one block require an actual display separator.
        if not colon and marker[1]['source']['text_span'][1] >= marker[start]['source']['text_span'][0]:
            return None
        body = marker[start:]
    if not body or body[0]['text'] in {'-', '–', '/', ',', ';', '.'}:
        return None
    return {'day_month': date, 'date_sources': [leaf['source'] for leaf in marker[:2]],
            'separator_source': marker[2]['source'] if colon else None, 'body': body}


def _provenance_key(key):
    return key in _PROVENANCE or key.endswith(("_span", "_spans", "_source", "_sources"))


def _walk(value):
    if isinstance(value, dict):
        yield value
        for key, item in value.items():
            if not _provenance_key(key):
                yield from _walk(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk(item)


def _feature_present(feature, statements):
    nodes = list(_walk(statements))
    kinds = {node.get("kind") for node in nodes}
    if feature == 'active_aspect_scope' and any(node.get('kind') == 'proposition'
            and node.get('lexical_qualifiers', {}).get('aspect') in {'perfect', 'progressive'} for node in nodes):
        return True
    expected = {
        "coordination_scope": "coordination", "alternative_membership": "coordination",
        "contrast_scope": "coordination", "modal_operator": "modality", "ability_operator": "modality",
        "negation_scope": "negation", "condition_operands": "conditions", "restrictive_relative": "relative",
        "scoped_reporting": "reporting", "temporal_prose_scope": "temporal_scope",
        "active_aspect_scope": "active_aspect", "fronted_nominal_context": "fronted_context",
        "noun_phrase_composition": "noun_phrase", "prepositional_attachment": "prepositional_complement",
        "quantity_comparison": "quantity_comparison",
        "circumstance_scope": "circumstance_scope",
        "purpose_scope": "purpose_scope", "controlled_infinitive_scope": "controlled_infinitive_scope", "discourse_scope": "discourse_scope",
    }
    if feature == "finite_tense":
        return any(isinstance(node.get("tense"), str) and node["tense"] for node in nodes)
    if feature == 'noun_phrase_composition' and 'cjk_nominal' in kinds:
        return True
    if feature == "nested_operator_scopes":
        wrappers = {"negation", "modality", "conditions", "relative", "reporting", "temporal_scope", "active_aspect", "fronted_context", "circumstance_scope"}
        return any(node.get("kind") in wrappers and any(child.get("kind") in wrappers for child in
            _walk([node.get('child'), node.get('operand')])) for node in nodes)
    if feature == "negation_scope" and any(node.get("kind") == "modality" and node.get("polarity") == "negative" for node in nodes):
        return True
    operators = {"coordination_scope": "and", "alternative_membership": "or", "contrast_scope": "but"}
    if feature in operators:
        return any(node.get("kind") == "coordination" and node.get("operator") == operators[feature] for node in nodes)
    if feature in {"modal_operator", "ability_operator"}:
        return any(node.get("kind") == "modality" and (node.get("operator") == "ability") == (feature == "ability_operator") for node in nodes)
    return expected.get(feature) in kinds if feature in expected else False


# Each entry invokes the complete recursive comparator, rather than certifying
# a feature from its name or a flat relation/field count.
AST_FEATURES = frozenset((
    "finite_tense", "coordination_scope", "alternative_membership", "contrast_scope", "modal_operator", "ability_operator",
    "negation_scope", "condition_operands", "restrictive_relative", "scoped_reporting", "temporal_prose_scope",
    "active_aspect_scope", "fronted_nominal_context", "nested_operator_scopes", "noun_phrase_composition",
    "prepositional_attachment", "quantity_comparison",
    "purpose_scope", "controlled_infinitive_scope", "discourse_scope",
    "circumstance_scope",
))
