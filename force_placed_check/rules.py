import calendar
import json
from datetime import date
from typing import Any
from .models import Finding


def add_days(day: date, count: int) -> date:
    return date.fromordinal(day.toordinal() + count)


def anniversary(purchase: date, cycle: int) -> date:
    """Return anniversary number `cycle` (1 = first) of a force-placed purchase.

    A February 29 purchase uses February 28 in years that are not leap years.
    """
    year = purchase.year + cycle
    if purchase.month == 2 and purchase.day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, purchase.month, purchase.day)


def renewal_cycle(purchase: date, notice: date, renewal: date | None) -> int:
    """Pick the renewal cycle (anniversary number) that a renewal notice serves.

    With a renewal charge, the cycle is the anniversary nearest to the charge,
    because that is the renewal being charged. A charge may come before its
    anniversary (a pre-anniversary charge stays with the upcoming anniversary)
    or after it (a late notice stays with the anniversary just passed). A tie
    goes to the earlier anniversary. Without a charge, the cycle is the first
    anniversary on or after the notice. Either way it is at least 1.
    """
    if renewal is not None:
        cycle = max(1, renewal.year - purchase.year - 1)
        # An anniversary in a later year than the charge cannot be on or before
        # it, so never build it (this also keeps years within date's range).
        while purchase.year + cycle + 1 <= renewal.year and anniversary(purchase, cycle + 1) <= renewal:
            cycle += 1
        passed = anniversary(purchase, cycle)
        # The upcoming anniversary is in a later year than `passed`; skip it
        # past date's range (the parser caps input years at 9998).
        if passed <= renewal and passed.year < 9999:
            upcoming = anniversary(purchase, cycle + 1)
            if (upcoming - renewal).days < (renewal - passed).days:
                cycle += 1
        return cycle
    cycle = max(1, notice.year - purchase.year - 1)
    while anniversary(purchase, cycle) < notice:
        cycle += 1
    return cycle


def evaluate(file: str, loan: dict[str, Any]) -> list[Finding]:
    findings = []
    def emit(check: str, severity: str, citation: str, message: str,
             computed: Any = None, stated: Any = None, earliest: Any = None) -> None:
        findings.append(Finding(file, loan['id'], check, severity, '12 CFR 1024.37' + citation, message, computed, stated, str(earliest) if earliest is not None else None))
    initial = loan['initial']
    reminder = loan.get('reminder')
    charge = loan.get('charge')
    evidence = loan.get('evidence')
    cancel = loan.get('cancel')
    if charge is not None and (charge - initial).days < 45:
        gap = (charge - initial).days
        earliest = add_days(initial, 45)
        emit('initial-lead', 'error', '(c)(1)(i)', f'charge {charge} is {gap} days after initial notice {initial} (requires >= 45; earliest charge {earliest})', gap, 45, earliest)
    if charge is not None and reminder is None:
        earliest = add_days(initial, 30)
        emit('reminder-missing', 'error', '(c)(1)(ii)', f'charge {charge} assessed without a reminder notice (earliest reminder {earliest})', earliest=earliest)
    if reminder is not None and (reminder - initial).days < 30:
        gap = (reminder - initial).days
        earliest = add_days(initial, 30)
        emit('reminder-embargo', 'error', '(d)(1)', f'reminder {reminder} is {gap} days after initial notice {initial} (requires >= 30; earliest reminder {earliest})', gap, 30, earliest)
    if reminder is not None and charge is not None and (charge - reminder).days < 15:
        gap = (charge - reminder).days
        earliest = add_days(reminder, 15)
        emit('reminder-lead', 'error', '(d)(1)', f'charge {charge} is {gap} days after reminder {reminder} (requires >= 15; earliest charge {earliest})', gap, 15, earliest)
    if 'mail' in loan and loan['mail'] not in ('first-class', 'delivered'):
        mail = loan['mail']
        emit('mail-class', 'error', '(f)', f"mail class {json.dumps(mail)} is not 'first-class' or 'delivered'", stated=mail)
    if evidence is not None and not loan.get('continuous', True):
        emit('evidence-window', 'info', '(c)(1)(iii) / 12 CFR 1024.37(d)(2)(ii)', 'non-continuous coverage does not block a charge; the reminder form must be the "lacking evidence of continuous coverage" version')
    elif evidence is not None and charge is not None and reminder is not None and evidence <= add_days(reminder, 14):
        end = add_days(reminder, 14)
        earliest = add_days(reminder, 15)
        emit('evidence-window', 'error', '(c)(1)(iii) / 12 CFR 1024.37(d)(2)(ii)', f'proof of continuous coverage arrived inside the 15-day period beginning on the reminder date ({evidence} <= {end}); no charge allowed (first allowed charge date without continuous coverage: {earliest})', str(end), str(evidence), earliest)
    if evidence is not None and cancel is not None and cancel > add_days(evidence, 15):
        gap = (cancel - evidence).days
        deadline = add_days(evidence, 15)
        emit('cancel-late', 'error', '(g)(1)', f'cancel {cancel} is {gap} days after evidence {evidence} (requires <= 15; cancel deadline {deadline})', gap, 15, deadline)
    if 'stated_refund_days' in loan:
        start = max(loan['fpi_start'], loan['borrower_start'])
        end = loan['fpi_end']
        overlap = max(0, (end - start).days)
        stated = loan['stated_refund_days']
        if stated != overlap:
            emit('refund-days', 'error', '(g)(2)', f'stated_refund_days {stated} differs from computed overlap {overlap} days ({start} to {end})', overlap, stated)
    notice = loan.get('renewal_notice')
    renewal = loan.get('renewal_charge')
    lapse = loan.get('lapse_evidence')
    if renewal is not None and notice is None:
        emit('renewal-notice-missing', 'error', '(e)(1)(i)', f'renewal charge {renewal} assessed without a renewal notice')
    if renewal is not None and notice is not None:
        gap = (renewal - notice).days
        earliest = add_days(notice, 45)
        lapse_allowed = lapse is not None and notice <= lapse <= renewal
        if lapse_allowed:
            emit('renewal-lapse', 'info', '(e)(1)(iii)', f'charge for the lapse period allowed on receipt of the evidence ({lapse}); renewal charge {renewal} is {gap} days after renewal notice {notice} (45-day date would be {earliest})', gap, None, earliest)
        elif gap < 45:
            emit('renewal-lead', 'error', '(e)(1)(i)', f'renewal charge {renewal} is {gap} days after renewal notice {notice} (requires >= 45; earliest charge {earliest})', gap, 45, earliest)
        # (e)(1)(ii) asks only whether the borrower showed coverage in the
        # 45-day period. Continuity does not matter here, except that a
        # qualifying lapse-period charge under (e)(1)(iii) is allowed
        # notwithstanding (e)(1)(i) and (e)(1)(ii).
        if not lapse_allowed and evidence is not None and notice <= evidence <= add_days(notice, 44):
            end = add_days(notice, 44)
            emit('evidence-window', 'error', '(e)(1)(ii)', f'proof of borrower coverage arrived inside the 45-day period beginning on the renewal notice date ({evidence} <= {end}); no renewal charge allowed (first allowed renewal charge date without borrower coverage evidence: {earliest})', str(end), str(evidence), earliest)
    purchase = loan.get('purchase')
    if purchase is not None and notice is not None:
        cycle = renewal_cycle(purchase, notice, renewal)
        due = anniversary(purchase, cycle)
        label = 'first anniversary' if cycle == 1 else f'anniversary {cycle}'
        if purchase.month == 2 and purchase.day == 29 and due.day == 28:
            emit('renewal-anniversary', 'info', '(e)(5)', f'February 29 purchase uses February 28 as the {label} ({due})', str(due))
        if notice < purchase or notice >= due:
            latest = add_days(due, -1)
            emit('renewal-anniversary', 'error', '(e)(5)', f'renewal notice {notice} is not strictly before {label} {due} of purchase {purchase} (latest allowed notice {latest})', str(due), str(notice), str(latest))
    return findings
