#!/usr/bin/env python3
"""
CLI for the Groundedness Checker.
Run with: python -m grounded_checker.cli [options]
"""

import argparse
import sys
import json
from pathlib import Path

from .checker import check_groundedness, format_report, find_missing_facts
from .test_cases import REFERENCE_DOC, SUPPORTED_ANSWER, UNSUPPORTED_ANSWER, PARTIAL_ANSWER


def run_example_cases():
    """Run the three built-in example cases."""
    print("=" * 60)
    print("RUNNING BUILT-IN EXAMPLE CASES")
    print("=" * 60)
    
    cases = [
        ("SUPPORTED", SUPPORTED_ANSWER),
        ("UNSUPPORTED", UNSUPPORTED_ANSWER),
        ("PARTIAL", PARTIAL_ANSWER),
    ]
    
    for name, answer in cases:
        print(f"\n{'='*60}")
        print(f"TEST CASE: {name}")
        print(f"{'='*60}")
        report = check_groundedness(REFERENCE_DOC, answer)
        print(format_report(report))
        
        # Also show missing facts (stretch goal)
        missing = find_missing_facts(REFERENCE_DOC, answer)
        if missing:
            print("\nOmitted reference facts (not covered in answer):")
            for fact in missing:
                print(f"  - {fact}")


def run_custom(reference_path: str, answer_path: str, output_json: bool = False):
    """Run checker on custom files."""
    ref_text = Path(reference_path).read_text(encoding='utf-8')
    ans_text = Path(answer_path).read_text(encoding='utf-8')
    
    report = check_groundedness(ref_text, ans_text)
    
    if output_json:
        # Convert to JSON-serializable format
        result = {
            "summary": {v.value: c for v, c in report.summary.items()},
            "claims": [
                {
                    "claim": r.claim.text,
                    "verdict": r.verdict.value,
                    "evidence": r.evidence,
                    "notes": r.notes
                }
                for r in report.results
            ],
            "missing_facts": find_missing_facts(ref_text, ans_text)
        }
        print(json.dumps(result, indent=2))
    else:
        print(format_report(report))
        missing = find_missing_facts(ref_text, ans_text)
        if missing:
            print("\nOmitted reference facts (not covered in answer):")
            for fact in missing:
                print(f"  - {fact}")


def main():
    parser = argparse.ArgumentParser(
        description="Groundedness Checker - Verify if AI answers are supported by a reference document",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run built-in example cases
  python -m grounded_checker.cli --examples
  
  # Check custom files
  python -m grounded_checker.cli --reference policy.txt --answer response.txt
  
  # Output as JSON
  python -m grounded_checker.cli --reference policy.txt --answer response.txt --json
        """
    )
    
    parser.add_argument(
        '--examples', '-e',
        action='store_true',
        help='Run the three built-in example cases'
    )
    parser.add_argument(
        '--reference', '-r',
        type=str,
        help='Path to reference document file'
    )
    parser.add_argument(
        '--answer', '-a',
        type=str,
        help='Path to AI answer file'
    )
    parser.add_argument(
        '--json', '-j',
        action='store_true',
        help='Output results as JSON'
    )
    
    args = parser.parse_args()
    
    if args.examples:
        run_example_cases()
    elif args.reference and args.answer:
        run_custom(args.reference, args.answer, args.json)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == '__main__':
    main()