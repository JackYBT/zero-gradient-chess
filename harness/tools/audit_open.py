"""Audit one OPEN-track submission and append its one-line verdict to the audit log.

Usage:
  python -m tools.audit_open --repo AUTHOR_REPO --commit HEAD --model NAME \\
      --export DIR --log AUDIT.log [--override PASS --note "why"]

The commit is exported to DIR and scanned there. Every flag is printed. --override records a
reviewer's verdict in place of the scan's, and requires --note.
"""

from __future__ import annotations

import argparse
import json

from hwchess.open_track import audit_submission, export_submission, log_audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--model", required=True)
    parser.add_argument("--export", required=True, help="empty directory to export the commit into")
    parser.add_argument("--log", required=True)
    parser.add_argument("--override", choices=("PASS", "FAIL"))
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    if args.override and not args.note:
        parser.error("--override needs --note with the reviewer's reason")

    commit = export_submission(args.repo, args.commit, args.export)
    audit = audit_submission(args.export)
    for flag in audit["flags"]:
        print(f"{'CODE ' if flag['code'] else 'notes'} {flag['file']}:{flag['line']} [{flag['rule']}] {flag['text']}")
    note = args.note
    if args.override:
        note = f"reviewer override of scan verdict {audit['verdict']}: {args.note}"
        audit = {**audit, "verdict": args.override, "reason": args.note}
    print(log_audit(args.log, args.model, commit, audit, note))
    print(json.dumps({"commit": commit, "verdict": audit["verdict"], "reason": audit["reason"]}))


if __name__ == "__main__":
    main()
