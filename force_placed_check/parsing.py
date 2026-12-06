import json
import re
from datetime import date
from typing import Any

DATES = {'initial', 'reminder', 'charge', 'evidence', 'cancel', 'fpi_start', 'fpi_end', 'borrower_start', 'renewal_notice', 'renewal_charge', 'purchase', 'lapse_evidence'}
KEYS = DATES | {'id', 'mail', 'continuous', 'stated_refund_days'}


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: ' + key)
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError('invalid JSON constant: ' + value)


def parse(text: str) -> list[dict[str, Any]]:
    if text.startswith('\ufeff'):
        raise ValueError('UTF-8 BOM is not allowed')
    loans = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
    if type(loans) is not list:
        raise ValueError('top level must be a list')
    ids = set()
    for loan in loans:
        if type(loan) is not dict:
            raise ValueError('each loan must be an object')
        if set(loan) - KEYS or any(v is None for v in loan.values()):
            raise ValueError('unknown key or null value')
        if 'id' not in loan or 'initial' not in loan:
            raise ValueError('id and initial are required')
        ident = loan['id']
        if type(ident) is not str or not re.fullmatch(r'[A-Za-z0-9._-]{1,64}', ident, re.ASCII):
            raise ValueError('invalid id')
        if ident in ids:
            raise ValueError('duplicate loan id: ' + ident)
        ids.add(ident)
        for key in DATES & loan.keys():
            value = loan[key]
            if type(value) is not str or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value, re.ASCII):
                raise ValueError('invalid date: ' + key)
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                raise ValueError('invalid date: ' + key) from None
            if not 1900 <= parsed.year <= 9998:
                raise ValueError('date out of range: ' + key)
            loan[key] = parsed
        if 'mail' in loan and type(loan['mail']) is not str:
            raise ValueError('mail must be a string')
        if 'continuous' in loan and type(loan['continuous']) is not bool:
            raise ValueError('continuous must be a boolean')
        if 'stated_refund_days' in loan and (type(loan['stated_refund_days']) is not int or loan['stated_refund_days'] < 0):
            raise ValueError('stated_refund_days must be a non-negative integer')
        if 'cancel' in loan and 'evidence' not in loan:
            raise ValueError('cancel requires evidence')
        refund = {'fpi_start', 'fpi_end', 'borrower_start'}
        if (refund | {'stated_refund_days'}) & loan.keys() and not refund <= loan.keys():
            raise ValueError('refund dates must be supplied together')
        if refund <= loan.keys() and loan['fpi_end'] < loan['fpi_start']:
            raise ValueError('fpi_end precedes fpi_start')
        if 'lapse_evidence' in loan and not {'renewal_notice', 'renewal_charge'} <= loan.keys():
            raise ValueError('lapse_evidence requires renewal notice and charge')
    return loans
