"""Physical source locations and presentation identity."""

import json
import re


def _identity(source):
    return json.dumps({k: source[k] for k in
        ("path", "page", "lines", "block", "block_lines", "cell", "row", "col", "native_path")
        if k in source}, sort_keys=True, ensure_ascii=False)

def _parts(atom):
    sources = atom.get("source_fragments")
    if sources:
        texts = atom.get("source_fragment_texts")
        if texts is None:
            texts = atom.get("strict_text", "").split("\n")
        if len(sources) == len(texts):
            return list(zip(sources, texts, strict=True))
    return [(atom["source"], atom.get("strict_text", atom["text"]))]


def identity_text(text):
    """Finite display equivalence for identities only, never T or numbers."""
    from .three_layer import canonical

    text = canonical(text).translate(str.maketrans({'“': '"', '”': '"', '‘': "'", '’': "'"}))
    text = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff\d])|(?<=\d)\s+(?=[\u3400-\u9fff])', '', text)
    return re.sub(r'"\s*([^"\n]*?)\s*"', lambda m: '"' + m[1] + '"', text)
