import io
import json
import subprocess
import sys
import unittest

from force_placed_check.cli import main


class ForcePlacedTests(unittest.TestCase):
    def run_cli(self, args, text=''):
        out, err = io.StringIO(), io.StringIO()
        code = main(args, stdin=io.BytesIO(text) if isinstance(text, bytes) else io.StringIO(text), stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def loan(self, **fields):
        obj = {'id': 'X', 'initial': '2026-06-01'}
        obj.update(fields)
        code, out, err = self.run_cli(['--json', '-'], json.dumps([obj]))
        self.assertNotEqual(code, 2, err)
        return code, json.loads(out)['findings']

    def ids(self, **fields):
        return [f['check_id'] for f in self.loan(**fields)[1]]

    def test_initial_and_reminder_pass_and_boundaries(self):
        base = {'reminder': '2026-07-01', 'charge': '2026-07-16'}
        for mail in ('first-class', 'delivered'):
            self.assertEqual(self.ids(**base, mail=mail), [])
        findings = self.loan(reminder='2026-07-01', charge='2026-07-15')[1]
        self.assertEqual([(f['check_id'], f['computed'], f['earliest_allowed']) for f in findings], [('initial-lead', 44, '2026-07-16'), ('reminder-lead', 14, '2026-07-16')])
        self.assertEqual(self.ids(reminder='2026-07-02', charge='2026-07-16'), ['reminder-lead'])
        f = self.loan(reminder='2026-06-30')[1][0]
        self.assertEqual((f['check_id'], f['computed'], f['earliest_allowed']), ('reminder-embargo', 29, '2026-07-01'))
        self.assertEqual(self.ids(charge='2026-07-16'), ['reminder-missing'])
        self.assertEqual(self.ids(reminder='2026-05-30', charge='2026-05-29'), ['initial-lead', 'reminder-embargo', 'reminder-lead'])

    def test_mail_class_allowlist_and_escaping(self):
        for mail in ('first-class', 'delivered'):
            self.assertEqual(self.ids(mail=mail), [])
        for mail in ('standard', 'First-Class', '', 'bad\nline'):
            code, out, _ = self.run_cli(['-'], json.dumps([{'id': 'X', 'initial': '2026-06-01', 'mail': mail}]))
            self.assertEqual(code, 1)
            self.assertEqual(len(out.splitlines()), 2)
            self.assertIn(json.dumps(mail), out)

    def test_evidence_window_continuous_and_non_continuous(self):
        base = {'reminder': '2026-07-01', 'charge': '2026-07-16'}
        for evidence in ('2026-07-15', '2026-06-20'):
            self.assertEqual(self.ids(**base, evidence=evidence, continuous=True), ['evidence-window'])
        self.assertEqual(self.ids(**base, evidence='2026-07-16'), [])
        self.assertEqual(self.ids(reminder='2026-07-01', evidence='2026-07-15'), [])
        self.assertEqual(self.ids(charge='2026-07-16', evidence='2026-07-15'), ['reminder-missing'])
        code, findings = self.loan(evidence='2026-07-15', continuous=False)
        self.assertEqual(code, 0)
        self.assertIn('lacking evidence of continuous coverage', findings[0]['message'])

    def test_cancel_late_and_refund_days(self):
        for cancel in ('2026-07-31', '2026-07-01'):
            self.assertEqual(self.ids(evidence='2026-07-16', cancel=cancel), [])
        f = self.loan(evidence='2026-07-16', cancel='2026-08-01')[1][0]
        self.assertEqual((f['check_id'], f['earliest_allowed']), ('cancel-late', '2026-07-31'))
        self.assertIn('cancel-late', self.ids(evidence='2026-07-16', cancel='2026-08-01', continuous=False))
        for end, start, days in [('2026-07-05', '2026-06-10', 25), ('2027-03-01', '2026-06-10', 264), ('2026-07-05', '2026-07-05', 0), ('2026-07-05', '2026-01-01', 126)]:
            fields = dict(fpi_start='2026-03-01', fpi_end=end, borrower_start=start)
            self.assertEqual(self.ids(**fields, stated_refund_days=days), [])
            self.assertEqual(self.ids(**fields, stated_refund_days=days + 1), ['refund-days'])
            self.assertEqual(self.ids(**fields), [])

    def test_renewal_lead_missing_and_lapse_exception(self):
        self.assertEqual(self.ids(renewal_notice='2026-12-20', renewal_charge='2027-02-03'), [])
        for charge in ('2027-02-02', '2026-12-19'):
            self.assertEqual(self.ids(renewal_notice='2026-12-20', renewal_charge=charge), ['renewal-lead'])
        self.assertEqual(self.ids(renewal_charge='2027-02-03'), ['renewal-notice-missing'])
        for charge, lapse in [('2027-02-05', '2027-02-05'), ('2027-03-01', '2027-02-05')]:
            code, f = self.loan(renewal_notice='2027-01-02', renewal_charge=charge, lapse_evidence=lapse)
            self.assertEqual((code, f[0]['check_id']), (0, 'renewal-lapse'))
        for lapse in ('2027-02-06', '2027-01-01'):
            self.assertEqual(self.ids(renewal_notice='2027-01-02', renewal_charge='2027-02-05', lapse_evidence=lapse), ['renewal-lead'])
        for evidence in ('2027-01-02', '2027-01-20', '2027-02-15'):
            self.assertEqual(self.ids(renewal_notice='2027-01-02', renewal_charge='2027-02-16', evidence=evidence), ['evidence-window'])
        self.assertEqual(self.ids(renewal_notice='2027-01-02', renewal_charge='2027-02-16', evidence='2027-02-16'), [])
        self.assertEqual(self.ids(renewal_notice='2027-01-02', renewal_charge='2027-02-16', evidence='2026-07-16'), [])

    def test_renewal_evidence_blocks_charge_even_when_not_continuous(self):
        # 12 CFR 1024.37(e)(1)(ii) asks only whether the borrower showed coverage
        # within the 45-day period; continuity does not exempt the charge.
        code, f = self.loan(renewal_notice='2027-01-02', renewal_charge='2027-02-16', evidence='2027-01-20', continuous=False)
        self.assertEqual(code, 1)
        self.assertEqual([(x['check_id'], x['severity'], x['citation']) for x in f], [
            ('evidence-window', 'info', '12 CFR 1024.37(c)(1)(iii) / 12 CFR 1024.37(d)(2)(ii)'),
            ('evidence-window', 'error', '12 CFR 1024.37(e)(1)(ii)'),
        ])
        self.assertIn('proof of borrower coverage', f[1]['message'])
        # Evidence after the 45-day period still does not block, continuous or not.
        self.assertEqual(self.ids(renewal_notice='2027-01-02', renewal_charge='2027-02-16', evidence='2027-02-16', continuous=False), ['evidence-window'])
        self.assertEqual([x['severity'] for x in self.loan(renewal_notice='2027-01-02', renewal_charge='2027-02-16', evidence='2027-02-16', continuous=False)[1]], ['info'])

    def test_renewal_lapse_exception_exempts_evidence_window(self):
        # 12 CFR 1024.37(e)(1)(iii) allows a lapse-period charge even when
        # borrower coverage evidence also arrived inside the 45-day period.
        code, f = self.loan(
            renewal_notice='2027-01-02',
            renewal_charge='2027-02-05',
            lapse_evidence='2027-02-05',
            evidence='2027-02-05',
            continuous=False,
        )
        self.assertEqual(code, 0)
        self.assertEqual([(x['check_id'], x['severity']) for x in f], [
            ('evidence-window', 'info'),
            ('renewal-lapse', 'info'),
        ])
        # Same when continuous is omitted (default True).
        code, f = self.loan(
            renewal_notice='2027-01-02',
            renewal_charge='2027-02-05',
            lapse_evidence='2027-02-05',
            evidence='2027-02-05',
        )
        self.assertEqual(code, 0)
        self.assertEqual([(x['check_id'], x['severity']) for x in f], [
            ('renewal-lapse', 'info'),
        ])
        # Non-qualifying lapse_evidence (outside [notice, renewal]) does not exempt.
        for lapse in ('2027-02-06', '2027-01-01'):
            code, f = self.loan(
                renewal_notice='2027-01-02',
                renewal_charge='2027-02-05',
                lapse_evidence=lapse,
                evidence='2027-02-05',
            )
            self.assertEqual(code, 1)
            self.assertEqual([x['check_id'] for x in f], ['renewal-lead', 'evidence-window'])

    def test_renewal_anniversary_and_leap_day(self):
        for notice, expected in [('2027-02-28', []), ('2027-03-01', ['renewal-anniversary']), ('2026-02-28', ['renewal-anniversary'])]:
            self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice=notice), expected)
        for notice, severities in [('2025-02-27', ['info']), ('2025-02-28', ['info', 'error'])]:
            code, f = self.loan(purchase='2024-02-29', renewal_notice=notice)
            self.assertEqual([x['severity'] for x in f], severities)
            self.assertEqual(code, int('error' in severities))
        self.assertEqual(self.ids(purchase='2024-02-29'), [])

    def test_renewal_anniversary_uses_current_cycle(self):
        # Second and later renewals are measured against their own anniversary.
        for notice, expected in [('2028-02-01', []), ('2028-02-29', []), ('2028-03-01', ['renewal-anniversary']), ('2027-03-02', []), ('2031-02-28', [])]:
            self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice=notice), expected, notice)
        f = self.loan(purchase='2026-03-01', renewal_notice='2028-03-01')[1][0]
        self.assertEqual((f['computed'], f['earliest_allowed']), ('2028-03-01', '2028-02-29'))
        self.assertIn('anniversary 2 2028-03-01', f['message'])
        # With a renewal charge, the cycle is the renewal being charged.
        self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice='2028-01-10', renewal_charge='2028-03-05'), [])
        f = self.loan(purchase='2026-03-01', renewal_notice='2027-03-02', renewal_charge='2027-04-20')[1]
        self.assertEqual([x['check_id'] for x in f], ['renewal-anniversary'])
        self.assertIn('first anniversary 2027-03-01', f[0]['message'])
        self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice='2029-01-10', renewal_charge='2029-03-01'), [])
        self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice='2029-03-01', renewal_charge='2029-04-20'), ['renewal-anniversary'])

    def test_pre_anniversary_renewal_charge_keeps_upcoming_anniversary(self):
        # A charge before the upcoming anniversary renews that anniversary.
        code, f = self.loan(purchase='2026-03-01', renewal_notice='2028-01-01', renewal_charge='2028-02-20')
        self.assertEqual((code, f), (0, []))
        self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice='2028-01-01', renewal_charge='2028-02-29'), [])
        # A notice on the upcoming anniversary is still late for it.
        f = self.loan(purchase='2026-03-01', renewal_notice='2028-03-01', renewal_charge='2028-02-29')[1]
        self.assertEqual([x['check_id'] for x in f], ['renewal-lead', 'renewal-anniversary'])
        self.assertIn('anniversary 2 2028-03-01', f[1]['message'])
        # Anniversaries 2027-03-01 and 2028-03-01 are 366 days apart. A charge
        # 183 days after the first is a tie and stays with the first; one day
        # later it is nearer the second.
        f = self.loan(purchase='2026-03-01', renewal_notice='2027-03-02', renewal_charge='2027-08-31')[1]
        self.assertEqual([x['check_id'] for x in f], ['renewal-anniversary'])
        self.assertIn('first anniversary 2027-03-01', f[0]['message'])
        self.assertEqual(self.ids(purchase='2026-03-01', renewal_notice='2027-03-02', renewal_charge='2027-09-01'), [])
        # February 29 purchase: the 2028 anniversary is 2028-02-29.
        self.assertEqual(self.ids(purchase='2024-02-29', renewal_notice='2028-01-01', renewal_charge='2028-02-20'), [])

    def test_renewal_anniversary_leap_day_in_later_cycles(self):
        # 2028 is a leap year, so the fourth anniversary of 2024-02-29 is 2028-02-29.
        code, f = self.loan(purchase='2024-02-29', renewal_notice='2028-02-28')
        self.assertEqual((code, f), (0, []))
        code, f = self.loan(purchase='2024-02-29', renewal_notice='2028-02-29')
        self.assertEqual([(x['severity'], x['computed']) for x in f], [('error', '2028-02-29')])
        # 2027 is not a leap year: the third anniversary is 2027-02-28.
        code, f = self.loan(purchase='2024-02-29', renewal_notice='2027-02-27')
        self.assertEqual([(x['severity'], x['computed']) for x in f], [('info', '2027-02-28')])
        self.assertIn('anniversary 3 (2027-02-28)', f[0]['message'])
        code, f = self.loan(purchase='2024-02-29', renewal_notice='2027-02-28')
        self.assertEqual([x['severity'] for x in f], ['info', 'error'])
        # Latest supported dates do not overflow the calendar.
        self.assertEqual(self.ids(purchase='9998-03-01', renewal_notice='9998-12-31'), [])
        for charge in ('9998-12-31', '9998-07-16'):
            code, f = self.loan(purchase='9998-03-01', renewal_notice='9998-06-01', renewal_charge=charge)
            self.assertEqual((code, f), (0, []))
        code, f = self.loan(purchase='9998-03-01', renewal_notice='9998-12-01', renewal_charge='9998-12-31')
        self.assertEqual([x['check_id'] for x in f], ['renewal-lead'])
        self.assertEqual(self.ids(purchase='9997-03-01', renewal_notice='9998-01-15', renewal_charge='9998-03-01'), [])

    def test_cli_samples_text_json_multi_file_and_stdin(self):
        code, out, _ = self.run_cli(['samples/valid.json'])
        self.assertEqual(code, 0)
        self.assertEqual(out, 'samples/valid.json:SYN-002 renewal-lapse info: charge for the lapse period allowed on receipt of the evidence (2027-02-05); renewal charge 2027-02-05 is 34 days after renewal notice 2027-01-02 (45-day date would be 2027-02-16)\nsummary: files=1 loans=2 errors=0 info=1\n')
        code, out, _ = self.run_cli(['--json', 'samples/valid.json'])
        data = json.loads(out)
        self.assertEqual(data['summary'], {'files': 1, 'loans': 2, 'errors': 0, 'info': 1})
        self.assertEqual(set(data['findings'][0]), {'file', 'loan_id', 'check_id', 'severity', 'citation', 'message', 'computed', 'stated', 'earliest_allowed'})
        code, out, _ = self.run_cli(['--json', 'samples/fail.json'])
        self.assertEqual(code, 1)
        self.assertEqual([f['check_id'] for f in json.loads(out)['findings']], [
            'initial-lead', 'reminder-lead', 'reminder-missing',
            'reminder-embargo', 'mail-class', 'evidence-window', 'cancel-late',
            'refund-days', 'renewal-notice-missing', 'renewal-lead',
            'renewal-anniversary',
        ])
        self.assertEqual(self.run_cli(['-'], '[]')[0], 0)
        stdin_loan = json.dumps([{'id': 'SYN-002', 'initial': '2026-06-01', 'mail': 'bad'}])
        code, out, _ = self.run_cli(['--json', 'samples/valid.json', '-', 'samples/fail.json'], stdin_loan)
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(data['files'], ['samples/valid.json', '-', 'samples/fail.json'])
        self.assertEqual(data['summary']['loans'], 13)
        self.assertEqual([(f['file'], f['loan_id'], f['check_id']) for f in data['findings']], [
            ('samples/valid.json', 'SYN-002', 'renewal-lapse'),
            ('-', 'SYN-002', 'mail-class'),
            *[(f['file'], f['loan_id'], f['check_id']) for f in json.loads(
                self.run_cli(['--json', 'samples/fail.json'])[1])['findings']],
        ])
        code, out, err = self.run_cli(['samples/valid.json', '-'], '{')
        self.assertEqual((code, out), (2, ''))
        self.assertTrue(err)

    def test_cli_missing_options_and_fail_closed_exit_2(self):
        for args in ([], ['--bad'], ['--j', 'samples/valid.json'], ['-', '-'], ['missing-file'], ['.']):
            code, out, err = self.run_cli(args)
            self.assertEqual((code, out), (2, ''))
            self.assertTrue(err)
        invalid = ['{', '\ufeff[]', '[{"id":"X","id":"Y","initial":"2026-06-01"}]', '[NaN]', '[Infinity]', '[-Infinity]', '{}', '[1]']
        base = {'id': 'X', 'initial': '2026-06-01'}
        objects = [{'id': 'X'}, {'initial': '2026-06-01'}, dict(base, unknown=1), dict(base, mail=None)]
        for key, values in {'id': ['', 'A:1', ' '], 'initial': ['20260601', '2026-06-01\n', '2026-02-29', '٢٠٢٦-٠٦-٠١', '1899-12-31', '9999-12-31'], 'mail': [1], 'continuous': [1, 'true'], 'stated_refund_days': [True, -1, 1.5]}.items():
            objects.extend(dict(base, **{key: v}) for v in values)
        objects.extend([dict(base, cancel='2026-07-01'), dict(base, fpi_start='2026-01-01'), dict(base, fpi_start='2026-02-01', fpi_end='2026-01-01', borrower_start='2026-01-01'), dict(base, lapse_evidence='2026-01-01')])
        invalid.extend(json.dumps([obj]) for obj in objects)
        invalid.append(json.dumps([base, base]))
        for text in invalid:
            with self.subTest(text=text):
                code, out, err = self.run_cli(['-'], text)
                self.assertEqual((code, out), (2, ''))
                self.assertTrue(err)
        result = subprocess.run(
            [sys.executable, '-B', '-m', 'force_placed_check', '-'],
            input=b'[{"id":"X","initial":"2026-06-01","mail":"\xff"}]',
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (2, b''))
        self.assertTrue(result.stderr)
        code, out, err = self.run_cli(['-'], b'\xff')
        self.assertEqual((code, out), (2, ''))
        self.assertTrue(err)
