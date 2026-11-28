"""Printed dated enumeration roles and bounded source-list membership.

This module reads only the supplied text and actual syntax stream. It does
not parse member business claims, rewrite their actors, add a declaration
business vote, infer a company from a pronoun, or continue a later peer list.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

_YEAR = r"(?:19|20)\d{2}年"
_CUE = re.compile(r"(?:包括|包含|如下|includes?)\s*[:：]\s*$", re.I)
_DOMAIN = re.compile(rf"\s*(?P<period>{_YEAR})\s*[，,]\s*(?P<subject>[^，,:：;；]+?)在"
                     r"(?P<domain>[^，,:：;；]+?)方面(?:所取得的|取得的|的)(?P<collection>[^，,:：;；]+?)"
                     r"(?P<operator>包括|包含|如下)\s*[:：]\s*$")
_POSSESSIVE = re.compile(rf"\s*(?P<period>{_YEAR})\s*[，,]\s*(?P<subject>[^，,:：;；]+?)的"
                         r"(?P<collection>[^，,:：;；]+?)(?P<operator>包括|包含|如下)\s*[:：]\s*$")
_ENGLISH = re.compile(r"\s*(?:In\s+)?(?P<period>(?:19|20)\d{2})\s*,\s*"
                      r"(?P<subject>[A-Za-z][A-Za-z0-9 ._-]*?)(?:'s|’s)\s+"
                      r"(?P<collection>[^:;!?]+?)\s+(?P<operator>includes?)\s*:\s*$", re.I)
_PERSON_COLLECTION = re.compile(r'\s*(?P<subject>[^，,:：;；。]+?)(?P<collection>[參参][與与]培[訓训]的(?:情況|情况))'
                                r'(?P<operator>如下)\s*[:：]\s*$')
_UNCERTAIN = re.compile(r"如果|除非|虽然|雖然|尽管|儘管|可能|必须|必須|不得|不能|不应|不應|"
                        r"所取得|\b(?:if|unless|although|might|may|must|not|cannot)\b|[。！？!?\n]", re.I)


def _source(source, a, b):
    result = copy.deepcopy(source)
    offset = source.get("text_span", [0, 0])[0]
    result["text_span"] = [offset + a, offset + b]
    if "cell_text_span" in source:
        cell_offset = source["cell_text_span"][0]
        result["cell_text_span"] = [cell_offset + a, cell_offset + b]
    return result


def _result():
    return {"matched": False, "lexical_complete": False, "facts": [], "roles": {}, "qualifiers": {},
            "qualifier_sources": {}, "blockers": [], "pending_requirements": [], "text_atoms": [],
            "controls": [], "required_matcher_features": []}


def _pending(result, reason, text, source, **evidence):
    item = {"kind": "enumeration_context", "reason": reason, "text": text, "source": copy.deepcopy(source),
            "layers": ["B", "L"], **copy.deepcopy(evidence)}
    result["pending_requirements"].append(item)
    result["blockers"].append(copy.deepcopy(item))


def read_enumeration_intro(text: str, source: dict[str, Any], *, scope=()) -> dict[str, Any]:
    """Expose explicit actor, year, category and inclusion roles, never a B vote."""
    result = _result()
    if not _CUE.search(text):
        return result
    if not isinstance(source, dict) or not source.get("path"):
        raise ValueError("enumeration introduction requires its actual source")
    whole = _source(source, 0, len(text))
    result.update(matched=True, source=whole, introduction={"text": text, "source": whole}, scope=list(scope))
    # Every printed word stays a literal. Source role views do not delete its
    # wording or manufacture text copies for as-yet-uninterpreted members.
    result["text_atoms"] = [{"text": text, "role": "literal", "span": [0, len(text)], "source": copy.deepcopy(whole)}]
    untimed = _PERSON_COLLECTION.fullmatch(text)
    match = _DOMAIN.fullmatch(text) or _POSSESSIVE.fullmatch(text) or _ENGLISH.fullmatch(text) or untimed
    if match is None:
        _pending(result, "enumeration_introduction_roles_unresolved", text, whole)
        return result
    for name in ("period", "subject", "domain", "collection", "operator"):
        if name not in match.groupdict() or match[name] is None:
            continue
        a, b = match.span(name)
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        result["roles"][name] = {"text": text[a:b], "source": _source(source, a, b)}
    nominal = [result["roles"][name]["text"] for name in ("subject", "collection", "domain") if name in result["roles"]]
    if (any(not value or _UNCERTAIN.search(value) for value in nominal)
            or not re.search(r"[A-Za-z\u3400-\u9fff]", result["roles"]["subject"]["text"])):
        _pending(result, "enumeration_introduction_roles_unresolved", text, whole, roles=result["roles"])
        return result
    result["lexical_complete"] = True
    if untimed:
        result['role_contract'] = 'printed_untimed_person_collection'
    else:
        result["qualifiers"] = {"period": result["roles"]["period"]["text"]}
        result["qualifier_sources"] = {"period": copy.deepcopy(result["roles"]["period"]["source"])}
    result["required_matcher_features"] = ["enumeration_context_scope"]
    return result


def _block_source(block):
    return block.get("source", block.get("reference", {}))


def shared_record_note(units, index):
    """A statement explicitly shared by the named records in the next printed list."""
    from .three_layer import _pair_sources

    unit = units[index]
    source, text = unit['source'], unit['text']
    match = re.fullmatch(r'(?:下列|以下)各(?P<row>[^，。；;：:]{1,20}?)(?:[記记][錄录])?的'
                         r'(?P<fields>[^，。；;]+?)(?:[两兩]列)?均[為为](?P<value>[^，。；;]+)'
                         r'(?:，(?P<extra>[^，。；;]+?)均[為为](?P<other>[^，。；;]+))?[。.]?', text)
    if not match or unit.get('parents') or unit.get('kind') != 'text':
        return None
    rows, band, axis = [], None, None
    for sibling in units[index + 1:]:
        layout = sibling.get('syntax_evidence') or sibling
        if layout.get('kind') not in {'item', 'list_item', 'parent_label'} or not _same_stream(unit, sibling):
            break
        group = _list_span(layout)
        if not group or band and group != band:
            break
        if sibling.get('parents'):
            continue
        if re.match(r'\s*(?:合[计計]|[总總][计計]|小[计計]|(?:sub)?total)\s*[;；:：]', sibling['text'], re.I):
            break
        pairs = _pair_sources(sibling['text'], sibling['source'])
        if len(pairs) < 2:
            return None
        label, name, label_source, name_source = pairs[0]
        owner = match['row']
        if label != (axis or label) or not (owner in label or label in owner
                or owner in {'人员', '人員', '股东', '股東'} and label in {'姓名', '股东名称', '股東名稱'}):
            return None
        if not name or not re.search(r'[A-Za-z\u3400-\u9fff]', name):
            return None
        axis = label
        rows.append({'anchor': [label, name], 'source': name_source, 'label_source': label_source, 'row_source': sibling['source']})
        band = group
    if len(rows) < 2:
        return None
    return {'source': _source(source, 0, len(text)), 'members': rows, 'statements': {
        k: {'text': match[k], 'source': _source(source, *match.span(k))} for k in match.groupdict() if match[k]}}


def _paragraph_groups(units, index):
    """Read one contiguous list of named groups and their indented paragraphs."""
    declaration = units[index]
    following = units[index + 1:]
    if not following:
        return []
    band = _list_span(following[0].get('syntax_evidence') or following[0])
    if not band:
        return []
    groups = []
    for position, unit in enumerate(following, index + 1):
        syntax = unit.get('syntax_evidence') or unit
        if (not _same_stream(declaration, unit) or _list_span(syntax) != band or unit.get('scope', []) != declaration.get('scope', [])
                or syntax.get('kind') not in {'item', 'list_item', 'parent_label'}):
            break
        raw = unit.get('text', '')
        if not unit.get('parents'):
            if (not raw.rstrip().endswith((':', '：')) or any(g['label'] == raw for g in groups)
                    or groups and not groups[-1]['paragraphs']):
                return []
            groups.append({'index': position, 'label': raw, 'source': _source(unit['source'], 0, len(raw)), 'paragraphs': []})
        elif (groups and unit['parents'] == [groups[-1]['label']]
              and re.search(r'[。！？!?]|\.(?:\s|$)', raw) and not re.match(r'^[^。.!?;；:：]{1,55}[:：]', raw)):
            groups[-1]['paragraphs'].append(position)
        else:
            return []
    return groups if len(groups) >= 2 and groups[-1]['paragraphs'] else []


def attach_printed_introductions(blocks, units):
    """Attach a plain lead-in and the members printed in its next list.

    This reading carries no person or period from the introductory paragraph.
    The typed enumeration grammar continues to own declarations of those roles.
    """
    from .prose_requirements import _skeleton

    for index, (block, unit) in enumerate(zip(blocks, units, strict=True)):
        text = unit.get('text', '')
        if block['role'] == 'text' and re.match(r'(?:下列|以下)各', text) and (note := shared_record_note(units, index)):
            block['printed_introduction'] = note
            continue
        if block['role'] not in {'text', 'item'} or block.get('parents') or not _CUE.search(text):
            continue
        declaration = read_enumeration_intro(text, block['source'])
        if declaration['lexical_complete'] and (groups := _paragraph_groups(units, index)):
            members = [{'anchor': _skeleton(g['label']), 'source': g['source']} for g in groups]
            block['printed_introduction'] = {'source': declaration['source'], 'members': members}
            for group in groups:
                for pos in [group['index'], *group['paragraphs']]:
                    blocks[pos]['collection_path'] = {'roles': declaration['roles'], 'group': {
                        'text': group['label'], 'source': group['source']}, 'introduction': declaration['source']}
            continue
        if declaration['lexical_complete'] or declaration['roles']:
            continue
        # A dated or hypothetical declaration with a missing actor still
        # needs the existing role-binding decision. Longer ordinary prose can
        # carry the same date elsewhere without declaring a list actor.
        if re.match(r'\s*(?:如果|除非|if\b|unless\b|(?:In\s+)?(?:19|20)\d{2}年?\s*[,，])', text, re.I) and not re.search(r'[。！？]|[.!?]\s', text):
            continue
        following = units[index + 1:index + 2]
        if not following:
            continue
        first = following[0]
        if block['role'] == 'item' and (first.get('kind') not in {'item', 'parent_label', 'list_item'}
                or _list_span(first.get('syntax_evidence') or first) == _list_span(unit.get('syntax_evidence') or unit)):
            continue
        members = []
        if first.get('kind') in ('item', 'parent_label', 'list_item'):
            first_band = _list_span(first.get('syntax_evidence') or first)
            if not first_band or first.get('parents'):
                continue
            for sibling_index, sibling in enumerate(units[index + 1:], index + 1):
                if (sibling.get('kind') not in ('item', 'parent_label', 'list_item')
                        or sibling.get('scope', []) != unit.get('scope', [])
                        or sibling['source'].get('path') != block['source'].get('path')
                        or _list_span(sibling.get('syntax_evidence') or sibling) != first_band):
                    break
                if sibling.get('parents'):
                    continue
                raw = sibling['text']
                field = re.match(r'([^:：;；\n]+?)\s*[:：]', raw)
                label = field[1] if field else raw
                anchor_source = None
                if field and re.search(r'[;；]', raw):
                    from .three_layer import _pair_sources

                    names = [(value, origin) for key, value, _, origin in _pair_sources(raw, sibling['source'])
                             if re.fullmatch(r'(?:[\w ]*名[称稱]|姓名|[認认][購购]方|(?:project|company|entity) name|title)', key, re.I)
                             and re.search(r'[A-Za-z\u3400-\u9fff]', value)]
                    if len(names) == 1:
                        label, anchor_source = names[0]
                children = units[sibling_index + 1:sibling_index + 2]
                if field and anchor_source is None and children and children[0].get('parents', [])[-1:] == [raw]:
                    # A numbered record may repeat the same key for every
                    # parent. Its printed name identifies the row; the
                    # children's quantities must never select that identity.
                    name = raw[field.end():].strip()
                    if name and re.search(r'[A-Za-z\u3400-\u9fff]', name) and not re.search(r'[;；]', name):
                        label = raw
                anchor = _skeleton(label)
                if not anchor:
                    members.clear()
                    break
                members.append({'anchor': anchor, 'source': anchor_source or _source(sibling['source'], 0, len(label))})
            if not members or len({tuple(m['anchor']) for m in members}) != len(members):
                continue
        block['printed_introduction'] = {'source': declaration['source'], 'members': members}


def same_introduced_list(expected, actual):
    if not same_paragraph_group(expected, actual):
        return False
    declaration = expected.get('printed_introduction')
    if not declaration or not declaration['members']:
        return True
    other = actual.get('printed_introduction', {})
    return sorted(tuple(m['anchor']) for m in declaration['members']) == sorted(
        tuple(m['anchor']) for m in other.get('members', []))


def same_paragraph_group(expected, actual):
    left = expected.get('collection_path')
    if not left:
        return True
    right = actual.get('collection_path')
    return bool(right and left['group']['text'] == right['group']['text'] and
                {k: v['text'] for k, v in left['roles'].items()} == {k: v['text'] for k, v in right['roles'].items()})


_PARAGRAPH_LEAD = re.compile(r'[^。！？!?;；:：\n]{1,160}[:：]')
_REPORTING_TOPIC = re.compile(
    r'(?:^|[，,]\s*)(?:我们|我們|本公司|本集团|本集團)\s*(?:持续|持續|不断|不斷|继续|繼續|通过|通過|重点|重點|致力于|致力於)'
    r'|(?:^|,\s*)we\s+(?:continue|focus|work|aim|strive)\b', re.I)
_SCOPE_LIMIT = re.compile(
    r'\d|百分之|年度|年末|截至|仅|僅|只|若|如果|除非|否则|否則|不得|不能|不应|不應|不包括|不包含'
    r'|(?:适用|適用)于|(?:范围|範圍)内|以.+为限|以.+為限|以.+为前提|以.+為前提'
    r'|\b(?:if|unless|except|within|only|subject to|for the|must|shall|may|not|no|before|after)\b', re.I)
_CONTEXT_DEPENDENT = re.compile(
    r'(?:^|[。！？!?;；]\s*)(?:其中|其[他它]|其(?=[\u3400-\u9fff])|这些|這些|该|該|上述|前述|以下'
    r'|\b(?:they|their|it|its|this|these|that|those|such|the former|the latter)\b)', re.I)
_DOCUMENT_ACTOR = re.compile(r'我们|我們|本公司|本集团|本集團|\b(?:we|our)\b', re.I)


def attach_flat_paragraph_leads(blocks, resolve):
    """Record the printed lead that opens a run of native plain paragraphs."""
    active, scope = None, None
    for block in blocks:
        if block['role'] in {'page_header', 'page_footer', 'page_number'}:
            continue
        if (block['role'] != 'text' or not block.get('content') or block.get('parents')
                or block.get('native_list_source') or block.get('source_order_known') is False):
            active, scope = None, None
            continue
        source = block['content']['source']
        if active:
            first, page = active['source'].get('page'), source.get('page')
            if block['scope'] != scope or first is not None and page is not None and not 0 <= page - first <= 1:
                active = None
        start, end = source['text_span']
        text = (resolve(source) or '').strip() if end - start <= 161 else ''
        if _PARAGRAPH_LEAD.fullmatch(text) and any(c.isalpha() for c in text):
            active, scope = {'text': text, 'source': source}, block['scope']
        elif active:
            block['flat_paragraph_lead'] = active


def paragraph_parent_evidence(required, actual, fragments):
    """Match a single explicit list parent to the candidate's visible lead."""
    from .source_spans import identity_text

    if len(required.get('parents', ())) != 1 or actual.get('parents') or required.get('collection_path'):
        return None
    lead = actual.get('flat_paragraph_lead')
    if (lead and all(part.get('flat_paragraph_lead') == lead for part in fragments)
            and identity_text(required['parents'][0]) == identity_text(lead['text'])):
        return lead
    return None


def independent_paragraph_evidence(required, actual, fragments, text):
    """A reporting topic can change placement without changing the paragraph's facts."""
    if not text or not required.get('scope') or not _DOCUMENT_ACTOR.search(text) or _CONTEXT_DEPENDENT.search(text):
        return None
    if (len(required.get('parents', ())) != 1 or not fragments
            or any(block.get('collection_path') or block.get('record') or block.get('printed_introduction')
                   for block in (required, actual, *fragments))):
        return None
    parents = actual.get('parents', [])
    leads = [part.get('flat_paragraph_lead') for part in fragments]
    if len(parents) > 1 or any(lead != leads[0] for lead in leads):
        return None
    active = parents or ([leads[0]['text']] if leads[0] else [])
    for label in [*required['parents'], *active]:
        if not (_PARAGRAPH_LEAD.fullmatch(label) and _REPORTING_TOPIC.search(label)) or _SCOPE_LIMIT.search(label):
            return None
    return {'method': 'self_contained_prose_under_reporting_topic',
            'required_parent': required['parents'][0], 'actual_parents': parents, 'actual_lead': leads[0]}


_CATEGORY_LABEL = re.compile(r'(?:business )?(?:segment|division|category)|goal|目[標标]|分部|[业業][務务]分部|板[塊块]|'
                             r'(?:[\u3400-\u9fff]{1,16})?(?:[類类][別别]|[類类]型)', re.I)
_ROW_IDENTIFIER = re.compile(r'年份|序[号號]|行[号號]|row (?:id|number)|item (?:id|number)|No[.]?', re.I)

_CHANGE_LABEL = re.compile(r'(?:year[ -]on[ -]year|YoY|同比|环比|環比)(?:增长率|增長率|增长|增長|变动|變動)?', re.I)


def record_key_label(text):
    return bool(_CATEGORY_LABEL.fullmatch(text) or _ROW_IDENTIFIER.fullmatch(text))


def _printed_record_axis(label, text, label_source, source):
    from .measurement_evidence import read_measurement_literal

    if label == '年份' and not re.fullmatch(r'[0-9]{4}年?', text):
        return None
    identifier = bool(_ROW_IDENTIFIER.fullmatch(label))
    named = any(c.isalpha() for c in text) and not read_measurement_literal(text)['matched']
    if not (named or identifier and re.fullmatch(r'[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*', text)):
        return None
    return {'role': 'identifier' if identifier else 'category', 'label': label, 'text': text,
            'label_source': label_source, 'source': source}


def list_record_axes(pairs):
    """Read an explicit sibling category, or the metric named beside its relative change."""
    from .three_layer import IDENTITY, QUALIFIER

    if len(pairs) < 2 or len({key for key, *_ in pairs}) != len(pairs):
        return {}
    categories = [p for p in pairs if record_key_label(p[0])]
    if len(categories) == 1:
        label, text, label_source, source = categories[0]
        if axis := _printed_record_axis(label, text, label_source, source):
            return {key: axis for key, *_ in pairs if key != label}
    if len(pairs) == 2 and not categories:
        for index, (label, *_) in enumerate(pairs):
            metric, _, source, _ = pairs[1 - index]
            if _CHANGE_LABEL.fullmatch(label) and not any(p.fullmatch(metric) for p in (_CHANGE_LABEL, IDENTITY, QUALIFIER)):
                return {label: {'role': 'measure', 'text': metric, 'source': source}}
    return {}


def grid_record_axis(header, row, field_label):
    from .measurement_evidence import read_measurement_literal

    if not header:
        return None
    label = header['text'].strip()
    if record_key_label(label):
        return _printed_record_axis(label, row['text'].strip(), header['source'], row['source'])
    if not any(c.isalpha() for c in row['text']) or read_measurement_literal(row['text'])['matched']:
        return None
    if re.fullmatch(r'metric|measure|指标|指標|项目|項目', label, re.I) and _CHANGE_LABEL.fullmatch(field_label):
        return {'role': 'measure', 'text': row['text'].strip(), 'source': row['source']}
    return None


def category_record_labels(facts):
    """Locate printed category/name labels that directly own several distinct fields."""
    fields, origins = {}, {}
    for fact in facts:
        rows = fact.get('row_evidence', [])
        if not rows or rows[-1].get('role') != 'list_parent':
            continue
        row = rows[-1]
        if not re.fullmatch(r'[\w-]+(?: [\w-]+)* / [\w/-]+(?: [\w/-]+)*', row['text']):
            continue
        source = row['source']
        key = (row['text'], json.dumps(source, sort_keys=True))
        fields.setdefault(key, set()).add(fact['attribute'])
        origins[key] = row
    return [origins[key] for key, attributes in fields.items() if len(attributes) >= 2]


def printed_list_ancestors(syntax, position):
    """Recover the open list stack from this stream's own items and list interval."""
    child = syntax[position]
    names = child.get('parents', [])
    layout = child.get('syntax_evidence', {})
    stream, band = layout.get('list_stream'), layout.get('list_span')
    item_kinds = {'item', 'list_item', 'image_caption'}
    if not names or not stream or layout.get('kind') not in item_kinds:
        return []
    chain = []
    for i in range(position - 1, -1, -1):
        prior = syntax[i]
        own = prior.get('syntax_evidence', {})
        if (prior.get('scope') != child.get('scope') or own.get('kind') not in item_kinds
                or own.get('list_stream') != stream or own.get('list_span') != band):
            break
        depth = len(names) - len(chain) - 1
        parents = prior.get('parents', [])
        if len(parents) > depth:
            continue
        source_item = prior['kind'] == 'item' and _list_span(layout) is not None
        if (not (prior['kind'] == 'parent_label' or source_item) or parents != names[:depth] or prior['text'] != names[depth]
                or not prior.get('source', {}).get('path')):
            break
        chain.append({'role': 'list_parent', 'text': prior['text'], 'source': copy.deepcopy(prior['source'])})
        if depth == 0:
            return list(reversed(chain))
    return []


def _list_span(block):
    value = block.get("list_span")
    return tuple(value) if (isinstance(value, (list, tuple)) and len(value) == 2
                            and all(type(v) is int for v in value) and 0 <= value[0] <= value[1]) else None


def _same_stream(first, second):
    a, b = first.get("list_stream"), second.get("list_stream")
    if a is not None or b is not None:
        return bool(a) and a == b
    return same_printed_stream(_block_source(first), _block_source(second))


def same_printed_stream(first, second):
    """Public Markdown locators identify individual blocks within one physical input page."""
    p, q = first.get('path'), second.get('path')
    return bool(p and q and first.get('page') == second.get('page') and (
        p == q or all(re.fullmatch(r'markdown:L\d+:\d+', name) for name in (p, q))))


def _syntax_lines(block):
    value = block.get("public_lines", block.get("list_lines"))
    if value is None and block.get("list_stream") is None:
        value = _block_source(block).get("lines")
    return value if (isinstance(value, (list, tuple)) and len(value) == 2
                     and all(type(v) is int for v in value)) else None


def _own_parent(block, intro):
    if not _same_stream(block, intro):
        return False
    if block.get("parent_id") == intro["id"]:
        return True
    for proof in block.get("parent_evidence", []):
        if proof.get("text") == intro["text"] and _block_source(proof) == _block_source(intro):
            return True
    # A real printed parent plus the same native list interval establishes a
    # syntax ancestor. A parent string alone, without that source, never does.
    return (intro.get("has_children") is True and intro["text"] in block.get("parents", [])
            and _list_span(intro) is not None and _list_span(intro) == _list_span(block))


def _boundary(kind, block=None, *, natural=True, **evidence):
    result = {"kind": kind, "natural_end_proved": natural, **copy.deepcopy(evidence)}
    if block:
        result["source"] = _source(_block_source(block), 0, len(block["text"]))
    return result


def plan_enumeration_scopes(blocks: list[dict[str, Any]], *, selection_end=None) -> dict[str, Any]:
    """Bind actual children or one immediately following declared list stream.

    Boundaries use original syntax, not actor changes, value agreement, or a
    later same-looking paragraph. A selected-input end may bound a prefix of
    a real list without claiming that unseen members or the natural end were
    interpreted.
    """
    result = {"matched": False, "contexts": [], "by_member": {}, "blockers": [], "pending_requirements": []}
    identifiers = [block.get("id") for block in blocks]
    if any(not ident for ident in identifiers) or len(identifiers) != len(set(identifiers)):
        raise ValueError("enumeration syntax blocks require distinct actual identities")
    declarations = {}
    for index, block in enumerate(blocks):
        declaration = read_enumeration_intro(block["text"], _block_source(block), scope=block.get("scope", []))
        if declaration["matched"]:
            result["matched"] = True
            declarations[index] = declaration
            result["blockers"].extend(copy.deepcopy(declaration["blockers"]))
            result["pending_requirements"].extend(copy.deepcopy(declaration["pending_requirements"]))
    for index, declaration in declarations.items():
        if not declaration["lexical_complete"]:
            continue
        intro = blocks[index]
        following = blocks[index + 1:]
        if not following:
            _pending(result, "enumeration_members_unavailable", intro["text"], declaration["source"])
            continue
        first = following[0]
        span = _list_span(first)
        explicit = _own_parent(first, intro)
        if (not _block_source(first).get("path") or not _same_stream(intro, first)
                or not explicit and (first.get("kind") != "item" or span is None)):
            _pending(result, "enumeration_list_structure_unavailable", intro["text"], declaration["source"])
            continue
        context = {"id": "enumeration:" + intro["id"], "declaration": copy.deepcopy(declaration), "members": [],
                   "source": copy.deepcopy(declaration["source"]), "scope": copy.deepcopy(declaration["scope"]),
                   "list_stream": copy.deepcopy(first.get("list_stream")),
                   "list_span": list(span) if span else None, "binding_rule": "actual_parent_path" if explicit else "actual_contiguous_list_span"}
        groups = _paragraph_groups(blocks, index)
        if groups:
            # The collection introduces the groups. Each paragraph supplies
            # its own actors and dates within that explicitly named group.
            context['paragraph_groups'] = [g['source'] for g in groups]
        stop = None
        for position, member in enumerate(following, index + 1):
            own = _block_source(member)
            if member.get("kind") == "heading":
                stop = _boundary("heading_boundary", member)
                break
            if position in declarations:
                stop = _boundary("next_enumeration_introduction", member)
                break
            linked = _own_parent(member, intro)
            same_list = (span is not None and _list_span(member) == span and member.get("kind") == "item"
                         and _same_stream(member, first))
            if not linked and not same_list:
                stop = _boundary("different_list_boundary" if member.get("kind") == "item" else "non_list_boundary", member)
                break
            syntax_lines = _syntax_lines(member)
            if span and syntax_lines and not (span[0] <= syntax_lines[0] <= syntax_lines[1] <= span[1]):
                _pending(result, "enumeration_list_source_conflict", member["text"], own, list_span=list(span))
                stop = _boundary("unproved_end", member, natural=False)
                break
            member_source = _source(own, 0, len(member["text"]))
            if groups and member_source not in context['paragraph_groups']:
                continue
            if (declaration.get('role_contract') == 'printed_untimed_person_collection'
                    and re.match(r'[^;；:：]+[;；](?:職位|职位|職務|职务)[:：]', member['text']) is None):
                _pending(result, 'enumeration_person_member_identity_unresolved', member['text'], member_source)
            inherited = {"subject": declaration["roles"]["subject"]["text"],
                "subject_source": copy.deepcopy(declaration["roles"]["subject"]["source"]),
                "qualifiers": copy.deepcopy(declaration["qualifiers"]),
                "qualifier_sources": copy.deepcopy(declaration["qualifier_sources"]),
                "enumeration_owner": copy.deepcopy(declaration["roles"]["subject"]),
                "collection": copy.deepcopy(declaration["roles"]["collection"]),
                "scope": copy.deepcopy(declaration["scope"]),
                "required_matcher_features": ["enumeration_context_scope"]}
            if "domain" in declaration["roles"]:
                inherited["domain"] = copy.deepcopy(declaration["roles"]["domain"])
            context["members"].append({"id": member["id"], "text": member["text"], "source": member_source,
                                       "syntax_lines": copy.deepcopy(syntax_lines),
                                       "member_context": inherited})
        if not context["members"]:
            _pending(result, "enumeration_members_unavailable", intro["text"], declaration["source"])
            continue
        if stop is None:
            last = context["members"][-1]
            if selection_end:
                stop = _boundary("selected_input_end", natural=False, evidence=selection_end)
            elif span and last.get("syntax_lines") and last["syntax_lines"][1] >= span[1] - 1:
                stop = _boundary("declared_list_span_end", list_span=list(span), evidence_source=_block_source(first))
            else:
                stop = _boundary("unproved_end", natural=False)
                _pending(result, "enumeration_end_boundary_unavailable", intro["text"], declaration["source"])
        context["boundary"] = stop
        result["contexts"].append(context)
        for member in context["members"]:
            if member["id"] in result["by_member"]:
                _pending(result, "enumeration_overlapping_contexts_unresolved", member["text"], member["source"])
            else:
                result["by_member"][member["id"]] = {"context_id": context["id"], **copy.deepcopy(member)}
    for block in blocks:
        unresolved_parents = [label for label in block.get("parents", []) if isinstance(label, str)
                              and _CUE.search(label) and block["id"] not in result["by_member"]]
        if unresolved_parents:
            _pending(result, "enumeration_parent_context_unavailable", block["text"], _block_source(block),
                     declared_parent_labels=unresolved_parents)
    return result


def enumeration_declaration(context):
    """Represent printed collection roles without claiming child meanings.

    The relation owns the declared syntax interval and every raw member source.
    Separate membership edges still require interpreted facts; an unknown child
    cannot become accepted through this declaration.
    """
    declaration = context["declaration"]
    roles = declaration["roles"]
    needed = ('subject', 'collection', 'operator') if declaration.get('role_contract') == 'printed_untimed_person_collection' else ('subject', 'period', 'collection', 'operator')
    if not declaration.get("lexical_complete") or not all(key in roles for key in needed):
        raise ValueError("collection declaration lacks source-bound roles")
    left = {"subject": roles["subject"]["text"], "attribute": roles["collection"]["text"],
            "scope": copy.deepcopy(context.get("scope", [])), "qualifiers": copy.deepcopy(declaration["qualifiers"])}
    if "domain" in roles:
        left["domain"] = roles["domain"]["text"]
    members = [{"ordinal": index, "source": copy.deepcopy(member["source"]), "text": member["text"]}
               for index, member in enumerate(context["members"])]
    endpoints = [{'ordinal': member['ordinal'], 'text': member['text']} for member in members]
    if declaration.get('role_contract') == 'printed_untimed_person_collection':
        endpoints = []
        for member in members:
            label = re.match(r'(?P<name>[^;；:：]+)[;；](?:職位|职位|職務|职务)[:：]', member['text'])
            endpoints.append({'ordinal': member['ordinal'], 'identity': {'record_subject': label['name']} if label else {'unresolved_person_role': True}})
    return {"type": "enumeration_declaration", "left": left,
        "right": {"role": "declared_collection_scope", "operator": roles["operator"]["text"],
                  "members": endpoints},
        "source": copy.deepcopy(declaration["source"]),
        "binding_evidence": {"introduction_source": copy.deepcopy(declaration["source"]),
            "roles": copy.deepcopy(roles), "member_sources": members, "end_boundary": copy.deepcopy(context["boundary"])},
        "rule_id": "printed_collection_declaration_with_separate_member_semantics"}


def enumeration_membership(context, member, fact):
    """Attach one already interpreted claim to its own proven list member."""
    if not any(item["id"] == member["id"] and item["source"] == member["source"] for item in context["members"]):
        raise ValueError("enumeration membership is outside the actual context")
    own, source = fact.get("source", {}), member["source"]
    if (own.get("path") != source.get("path") or own.get("lines") != source.get("lines")
            or own.get("cell") != source.get("cell")):
        raise ValueError("enumeration fact is outside its actual member source")
    a, b = own.get("text_span", source["text_span"])
    if not source["text_span"][0] <= a <= b <= source["text_span"][1]:
        raise ValueError("enumeration fact is outside its member span")
    declaration = context["declaration"]
    roles = declaration["roles"]
    edge = {"type": "enumeration_membership", "left": {"subject": roles["subject"]["text"],
        "attribute": roles["collection"]["text"], "qualifiers": copy.deepcopy(declaration["qualifiers"])},
        "right": {key: copy.deepcopy(fact[key]) for key in ("subject", "attribute", "scope", "identity_facets") if key in fact},
        "source": copy.deepcopy(source), "rule_id": "printed_introduction_and_bounded_list_member",
        "binding_evidence": {"introduction_source": copy.deepcopy(declaration["source"]),
            "member_source": copy.deepcopy(source), "subject_source": copy.deepcopy(roles["subject"]["source"]),
            **({'period_source': copy.deepcopy(roles['period']['source'])} if 'period' in roles else {}),
            "collection_source": copy.deepcopy(roles["collection"]["source"]),
            "operator_source": copy.deepcopy(roles["operator"]["source"]),
            "end_boundary": copy.deepcopy(context["boundary"])}}
    if "domain" in roles:
        edge["left"]["domain"] = roles["domain"]["text"]
        edge["binding_evidence"]["domain_source"] = copy.deepcopy(roles["domain"]["source"])
    return edge
