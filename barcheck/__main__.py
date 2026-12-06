import argparse
import json
import sys

from .core import check_csv, check_stream


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check a daily OHLCV CSV before using it.")
    parser.add_argument("file", help="CSV file to check, or - for standard input")
    parser.add_argument("--json", action="store_true", help="Print a structured report")
    parser.add_argument("--max-issues", type=positive_int,
                        help="Keep at most this many issue details while still counting all issues")
    args = parser.parse_args(argv)
    try:
        report = (check_stream(sys.stdin, max_issues=args.max_issues)
                  if args.file == "-"
                  else check_csv(args.file, max_issues=args.max_issues))
    except (OSError, UnicodeError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print(f"Could not read {args.file}: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"Checked {report.rows} bars; found {report.issue_count} issues.")
        for issue in report.issues:
            print(f"Row {issue.row} [{issue.code}]: {issue.message}")
        if report.issues_truncated:
            omitted = report.issue_count - len(report.issues)
            print(f"Omitted {omitted} issue details due to --max-issues.")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
