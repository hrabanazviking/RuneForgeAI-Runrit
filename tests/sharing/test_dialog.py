import sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runrit.sharing import copy
from runrit.sharing.contracts import Account, AccountKind, HolderView, LinkLanding, LinkShare, LinkState, Role
from runrit.sharing.dialog import expired_landing_words, holders_rows, link_rows, role_menu
NOW = datetime(2026, 12, 18, 12, 0, 0)

def test_role_menu_order_and_glosses():
    menu = role_menu()
    assert [m['role'] for m in menu] == [Role.READER, Role.RUNE_KEEPER, Role.STEWARD]
    assert [m['label'] for m in menu] == ['Reader', 'Rune-keeper', 'Steward']
    for entry in menu:
        assert entry['gloss'] == copy.ROLE_GLOSSES[entry['role']]

def test_holders_rows_owner_first_and_agent():
    owner = HolderView(account=Account(account_id='a1', hall_name='Asta', kind=AccountKind.HUMAN), role=None, is_owner=True, granted_by_id=None)
    agent = HolderView(account=Account(account_id='a2', hall_name='Bryn', kind=AccountKind.AGENT), role=Role.RUNE_KEEPER, is_owner=False, granted_by_id='a1')
    person = HolderView(account=Account(account_id='a3', hall_name='Celia', kind=AccountKind.HUMAN), role=Role.READER, is_owner=False, granted_by_id='a1')
    rows = holders_rows([owner, agent, person])
    assert rows[0]['name'] == 'Asta'
    assert rows[0]['kind'] == 'person'
    assert rows[0]['is_owner'] is True
    assert rows[0]['role_label'] == 'Owner'
    assert rows[0]['gloss'] is None
    assert rows[0]['can_revoke'] is False
    assert rows[1]['name'] == 'Bryn'
    assert rows[1]['kind'] == 'agent'
    assert rows[1]['role_label'] == 'Rune-keeper'
    assert rows[1]['gloss'] == copy.ROLE_GLOSSES[Role.RUNE_KEEPER]
    assert rows[1]['can_revoke'] is True
    assert rows[2]['kind'] == 'person'
    assert rows[2]['role_label'] == 'Reader'
    assert rows[2]['can_revoke'] is True

def _link(link_id, role, expires_at, revoked_at=None):
    return LinkShare(link_id=link_id, file_id='f1', role=role, token_hash='deadbeef', created_by_id='a1', created_at=NOW - timedelta(days=1), expires_at=expires_at, revoked_at=revoked_at)

def test_link_rows_never_seven_day_revoked():
    never = _link('l1', Role.READER, None)
    seven = _link('l2', Role.RUNE_KEEPER, NOW + timedelta(days=7))
    revoked = _link('l3', Role.READER, NOW + timedelta(days=30), revoked_at=NOW)
    expired = _link('l4', Role.READER, NOW - timedelta(days=1))
    rows = link_rows([never, seven, revoked, expired], NOW)
    assert rows[0]['role_label'] == 'Reader'
    assert rows[0]['warning'] == copy.link_warning(Role.READER)
    assert rows[0]['expires_words'] == 'never dies'
    assert rows[0]['state'] == 'live'
    assert rows[1]['expires_words'] == f"dies {NOW + timedelta(days=7):%Y-%m-%d}"
    assert rows[1]['state'] == 'live'
    assert rows[1]['warning'] == copy.link_warning(Role.RUNE_KEEPER)
    assert rows[2]['state'] == 'revoked'
    assert rows[3]['state'] == 'expired'

def test_expired_landing_words_names_owner_and_date():
    owner = Account(account_id='a1', hall_name='Asta', kind=AccountKind.HUMAN)
    died = datetime(2026, 12, 10, 9, 30, 0)
    landing = LinkLanding(state=LinkState.EXPIRED, owner=owner, died_at=died)
    words = expired_landing_words(landing)
    assert words == copy.expired_link_words(died, 'Asta')
    assert 'Asta' in words
    assert '2026-12-10' in words

def test_non_expired_landing_gives_none():
    owner = Account(account_id='a1', hall_name='Asta', kind=AccountKind.HUMAN)
    for state in (LinkState.LIVE, LinkState.REVOKED, LinkState.NOT_FOUND):
        landing = LinkLanding(state=state, owner=owner, died_at=None)
        assert expired_landing_words(landing) is None
