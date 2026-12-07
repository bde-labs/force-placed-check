# force-placed-check

Offline date-rule checker for synthetic force-placed hazard insurance notices, renewals, cancellations, and refunds under 12 CFR 1024.37.

[![Checks](https://github.com/bde-labs/force-placed-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/force-placed-check/actions/workflows/checks.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx`, install with `pipx`, or run the module from a clone (Python 3.10+, standard library only):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/force-placed-check force-placed-check path/to/loans.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/force-placed-check
force-placed-check [--json] FILE...

# Or clone and run on bundled synthetic samples (use `-` for standard input)
git clone https://github.com/bde-labs/force-placed-check.git && cd force-placed-check
python3 -B -m force_placed_check samples/valid.json
bash check
```

Example output on `samples/valid.json`:

```text
samples/valid.json:SYN-002 renewal-lapse info: charge for the lapse period allowed on receipt of the evidence (2027-02-05); renewal charge 2027-02-05 is 34 days after renewal notice 2027-01-02 (45-day date would be 2027-02-16)
summary: files=1 loans=2 errors=0 info=1
```

## Rules checked

The checker uses plain calendar days. The 15-day period beginning on the reminder date ends on reminder + 14 days. Cancellation is timely through evidence + 15 days inclusive. There is no further day-count rule in 12 CFR 1024.37 or CFPB commentary. Refund overlap is calculated as the difference between the end date and the later of the two start dates.

Renewal notices are checked against the anniversary of their own renewal cycle under 12 CFR 1024.37(e)(5), not only the first anniversary. With a `renewal_charge`, the cycle is the anniversary nearest to that charge. A charge before the upcoming anniversary stays with that anniversary, and a charge soon after an anniversary stays with the anniversary just passed. An exact tie goes to the earlier anniversary. Without a `renewal_charge`, it is the first anniversary on or after the notice. A February 29 `purchase` uses February 28 in years that are not leap years, and February 29 in leap years.

For renewals, `evidence` inside the 45-day period beginning on the renewal notice date blocks the renewal charge under 12 CFR 1024.37(e)(1)(ii), whether or not `continuous` is false, except when a qualifying `lapse_evidence` allows a lapse-period charge under 12 CFR 1024.37(e)(1)(iii).

## Exit codes

- `0`: no errors (informational findings do not cause exit 1)
- `1`: findings include errors
- `2`: invalid input or command line

## Limits and non-goals

This is an offline engineering demo using made-up dates. It is not legal advice or a replacement for a compliance review. It checks dates only, not notice content or format or model forms MS-3A through MS-3D. State insurance law and investor rules may be stricter. Flood insurance is excluded under 12 CFR 1024.37(a)(2)(i).

## Contributing

Bug reports, fixtures, and questions are welcome via [GitHub Issues](https://github.com/bde-labs/force-placed-check/issues) and [GitHub Discussions](https://github.com/bde-labs/force-placed-check/discussions).
