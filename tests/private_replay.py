"""Read explicitly named owner-local regression fixtures, never distribute them."""
import json
from pathlib import Path

import pytest

_EVIDENCE = Path(__file__).resolve().parents[2] / 'evidence'
_DRAFTS = {'owner-saved-draft-readonly.json', 'owner-latest-saved-draft.json'}


def read_owner_draft(name):
    if name not in _DRAFTS:
        raise ValueError('Unregistered private regression fixture')
    path = _EVIDENCE / name
    # Only absence is optional. Present but invalid evidence must fail replay.
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        pytest.skip(f'Owner-local regression fixture not distributed: {name}')
