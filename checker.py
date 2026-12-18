"""
Groundedness Checker - Verifies if AI answers are supported by a reference document.

Extracts claims from an answer and checks whether each claim is supported by the
reference text using deterministic checks (sentence matching, keyword/number overlap,
and negation polarity) with no paid APIs required.
"""

import re
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Set, Tuple


class Verdict(Enum):
    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"
    OFF_TOPIC = "off_topic"


@dataclass
class Claim:
    """A single claim extracted from the answer."""
    text: str
    start_idx: int
    end_idx: int


@dataclass
class CheckResult:
    """Result of checking a single claim against the reference."""
    claim: Claim
    verdict: Verdict
    evidence: Optional[str] = None
    notes: str = ""


@dataclass
class GroundednessReport:
    """Full report for an answer checked against a reference."""
    reference: str
    answer: str
    results: List[CheckResult]

    @property
    def summary(self) -> dict:
        counts = {v: 0 for v in Verdict}
        for r in self.results:
            counts[r.verdict] += 1
        return counts


STOP_WORDS = {
    'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with',
    'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 'have',
    'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should',
    'may', 'might', 'must', 'can', 'this', 'that', 'these', 'those',
    'it', 'its', 'from', 'by', 'as', 'if', 'then', 'than', 'so', 'not',
    'no', 'nor', 'over', 'under', 'above', 'below', 'between', 'among',
    'through', 'during', 'before', 'after', 'since', 'until', 'while',
    'when', 'where', 'you', 'your', 'our', 'we', 'they', 'their', 'also',
    'any', 'all', 'get', 'come', 'comes', 'take', 'takes', 'offer',
}

NEGATION_PATTERNS = [
    r"\bnot\b",
    r"\bno\b",
    r"\bnever\b",
    r"\bcannot\b",
    r"\bcan't\b",
    r"\bwon't\b",
    r"\bdon't\b",
    r"\bdoesn't\b",
    r"\bdidn't\b",
    r"\bisn't\b",
    r"\baren't\b",
    r"\bwasn't\b",
    r"\bweren't\b",
    r"\bwithout\b",
    r"\bnon-\w+",
    r"\bnonrefundable\b",
    r"\bunavailable\b",
    r"\bineligible\b",
]

# Modifiers that carry mutually exclusive policy tiers or timeframes.
CONFLICTING_MODIFIER_PAIRS = [
    ("lifetime", {"year", "years", "limited"}),
    ("overnight", {"standard", "3-5", "1-2"}),
    ("express", {"standard", "free"}),
    ("24/7", {"9am", "business", "monday-friday"}),
]


def split_into_sentences(text: str) -> List[str]:
    """Split text into individual sentences or bullet lines."""
    statements: List[str] = []
    for raw_line in text.strip().splitlines():
        line = re.sub(r'^\s*[-*•]\s+', '', raw_line).strip()
        if not line:
            continue
        parts = re.split(r'(?<=[.!?])\s+', line)
        for part in parts:
            cleaned = part.strip()
            if cleaned:
                statements.append(cleaned)
    return statements


def extract_claims(answer: str) -> List[Claim]:
    """Extract claims from an answer, treating each sentence/bullet as a claim."""
    claims: List[Claim] = []
    sentences = split_into_sentences(answer)
    current_pos = 0

    for sentence in sentences:
        idx = answer.find(sentence, current_pos)
        if idx >= 0:
            claims.append(Claim(
                text=sentence,
                start_idx=idx,
                end_idx=idx + len(sentence),
            ))
            current_pos = idx + len(sentence)
        else:
            claims.append(Claim(text=sentence, start_idx=0, end_idx=len(sentence)))

    return claims


def normalize_text(text: str) -> str:
    """Normalize text: lowercase, replace punctuation with spaces, collapse whitespace."""
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def get_keywords(text: str, min_length: int = 3) -> Set[str]:
    """Extract meaningful lowercase content keywords from text."""
    words = normalize_text(text).split()
    return {w for w in words if len(w) >= min_length and w not in STOP_WORDS}


def _stem_word(word: str) -> str:
    """Lightweight suffix stripping so plurals and past participles match reliably."""
    if len(word) > 4 and word.endswith('ed'):
        if word.endswith('ied'):
            return word[:-3] + 'y'
        # Avoid stripping 'ed' from words like 'limited' -> 'limit', 'returned' -> 'return'
        return word[:-2]
    if len(word) > 3 and word.endswith('s') and not word.endswith('ss'):
        return word[:-1]
    return word


def _match_tokens(text: str) -> Set[str]:
    """
    Extract stemmed content tokens AND numeric tokens (e.g. '30', '14', '50')
    used for groundedness comparison.
    """
    raw_words = normalize_text(text).split()
    tokens: Set[str] = set()
    for word in raw_words:
        if word.isdigit():
            tokens.add(word)
        elif len(word) >= 3 and word not in STOP_WORDS:
            tokens.add(_stem_word(word))
    return tokens


def _extract_numbers(text: str) -> Set[str]:
    """Extract numeric literals (durations, dollar amounts, counts) from text."""
    return set(re.findall(r'\b\d+(?:\.\d+)?\b', text))


def _has_negation(text: str) -> bool:
    """Return True if text contains explicit negation markers."""
    lower = text.lower()
    return any(re.search(pattern, lower) for pattern in NEGATION_PATTERNS)


def _find_best_reference_sentence(
    claim_tokens: Set[str],
    ref_sentences: List[str],
) -> Tuple[str, Set[str], float]:
    """
    Find the reference sentence with the highest token overlap with claim_tokens.
    Returns (sentence, shared_tokens, overlap_ratio_against_claim).
    """
    best_sent = ""
    best_shared: Set[str] = set()
    best_ratio = 0.0

    for sent in ref_sentences:
        # Skip bare section headings like "Refund Policy:" when real clauses exist
        if sent.endswith(':') and len(sent.split()) <= 4:
            continue
        sent_tokens = _match_tokens(sent)
        shared = claim_tokens & sent_tokens
        ratio = len(shared) / len(claim_tokens) if claim_tokens else 0.0
        if (len(shared), ratio, sent.endswith(('.', '!', '?'))) > (
            len(best_shared),
            best_ratio,
            best_sent.endswith(('.', '!', '?')),
        ):
            best_sent = sent
            best_shared = shared
            best_ratio = ratio

    return best_sent, best_shared, best_ratio


def _has_conflicting_modifiers(claim_text: str, ref_sentence: str) -> Optional[str]:
    """Detect conflicting numbers or policy-tier modifiers between claim and reference sentence."""
    claim_nums = _extract_numbers(claim_text)
    ref_nums = _extract_numbers(ref_sentence)
    if claim_nums and ref_nums and not claim_nums.issubset(ref_nums):
        ungrounded = sorted(claim_nums - ref_nums)
        expected = sorted(ref_nums)
        return f"Numeric mismatch: claim states {', '.join(ungrounded)} vs reference {', '.join(expected)}"

    claim_lower = claim_text.lower()
    ref_lower = ref_sentence.lower()
    for claim_term, conflicting_ref_terms in CONFLICTING_MODIFIER_PAIRS:
        if claim_term in claim_lower and any(term in ref_lower for term in conflicting_ref_terms):
            return f"Modifier mismatch: '{claim_term}' conflicts with reference wording"

    return None


def check_claim_support(claim: Claim, reference: str) -> CheckResult:
    """
    Check if a single claim is supported by the reference document.
    Matches against the best-aligning reference clause and checks polarity and numbers.
    """
    claim_text = claim.text
    claim_tokens = _match_tokens(claim_text)

    if not claim_tokens:
        return CheckResult(
            claim=claim,
            verdict=Verdict.UNSUPPORTED,
            notes="No meaningful keywords to check",
        )

    if claim_text.lower() in reference.lower():
        return CheckResult(
            claim=claim,
            verdict=Verdict.SUPPORTED,
            evidence=claim_text,
            notes="Direct substring match found in reference",
        )

    ref_sentences = split_into_sentences(reference)
    best_sent, best_shared, best_ratio = _find_best_reference_sentence(claim_tokens, ref_sentences)

    doc_tokens = _match_tokens(reference)
    doc_shared = claim_tokens & doc_tokens
    doc_ratio = len(doc_shared) / len(claim_tokens)

    if not doc_shared:
        return CheckResult(
            claim=claim,
            verdict=Verdict.OFF_TOPIC,
            notes="No keyword overlap with reference",
        )

    # Check contradiction: strong topic overlap with opposite negation polarity
    if best_sent and best_ratio >= 0.50 and len(best_shared) >= 2:
        claim_neg = _has_negation(claim_text)
        ref_neg = _has_negation(best_sent)
        if claim_neg != ref_neg:
            return CheckResult(
                claim=claim,
                verdict=Verdict.CONTRADICTED,
                evidence=best_sent,
                notes="High concept overlap with opposite negation polarity",
            )

    # Check numeric or modifier conflicts against the closest policy clause
    if best_sent:
        conflict = _has_conflicting_modifiers(claim_text, best_sent)
        if conflict:
            # If the claim also mentions an ungrounded number when overlap is moderate,
            # flag as unsupported (or partial if most of the clause is otherwise right? No: wrong numbers = unsupported claim).
            return CheckResult(
                claim=claim,
                verdict=Verdict.UNSUPPORTED,
                evidence=best_sent,
                notes=conflict,
            )

    # Use best single-sentence overlap (primary) and document overlap (secondary)
    effective_ratio = best_ratio
    evidence = best_sent or find_best_evidence(claim_text, reference)

    if effective_ratio >= 0.65:
        return CheckResult(
            claim=claim,
            verdict=Verdict.SUPPORTED,
            evidence=evidence,
            notes=f"Token overlap with reference clause: {effective_ratio:.0%} ({len(best_shared)}/{len(claim_tokens)})",
        )
    if effective_ratio >= 0.30 or doc_ratio >= 0.50:
        return CheckResult(
            claim=claim,
            verdict=Verdict.PARTIAL,
            evidence=evidence,
            notes=f"Partial overlap with reference clause: {effective_ratio:.0%} ({len(best_shared)}/{len(claim_tokens)})",
        )
    return CheckResult(
        claim=claim,
        verdict=Verdict.UNSUPPORTED,
        evidence=evidence,
        notes=f"Low overlap with reference clause: {effective_ratio:.0%} ({len(best_shared)}/{len(claim_tokens)})",
    )


def find_best_evidence(claim_text: str, reference: str, window: int = 120) -> str:
    """Find the most relevant sentence from reference for a claim."""
    claim_tokens = _match_tokens(claim_text)
    ref_sentences = split_into_sentences(reference)
    best_sent, _, _ = _find_best_reference_sentence(claim_tokens, ref_sentences)
    if best_sent:
        return best_sent[:window] + ("..." if len(best_sent) > window else "")
    return ""


def check_groundedness(reference: str, answer: str) -> GroundednessReport:
    """
    Check if an answer is grounded in a reference document.

    Args:
        reference: The reference/policy document text.
        answer: The AI assistant's answer to verify.

    Returns:
        GroundednessReport with a verdict for each extracted claim.
    """
    claims = extract_claims(answer)
    results = [check_claim_support(claim, reference) for claim in claims]
    return GroundednessReport(reference=reference, answer=answer, results=results)


def find_missing_facts(reference: str, answer: str, max_facts: int = 5) -> List[str]:
    """
    Identify policy statements from the reference that are left out of the answer.
    Returns reference clauses whose key tokens have little or no overlap with the answer.
    """
    ans_tokens = _match_tokens(answer)
    missing_clauses: List[str] = []

    for sent in split_into_sentences(reference):
        if sent.endswith(':') or not sent.endswith(('.', '!', '?')) or len(sent.split()) < 4:
            continue
        sent_tokens = _match_tokens(sent)
        if not sent_tokens:
            continue
        overlap_ratio = len(sent_tokens & ans_tokens) / len(sent_tokens)
        if overlap_ratio < 0.25:
            missing_clauses.append(sent)

    return missing_clauses[:max_facts]


def format_report(report: GroundednessReport) -> str:
    """Format a groundedness report for human-readable output."""
    lines = [
        "=" * 60,
        "GROUNDEDNESS CHECK REPORT",
        "=" * 60,
        f"\nReference ({len(report.reference)} chars):",
        report.reference.strip()[:200] + ("..." if len(report.reference.strip()) > 200 else ""),
        f"\nAnswer ({len(report.answer)} chars):",
        report.answer.strip(),
        "\n" + "-" * 60,
        "CLAIM-BY-CLAIM VERDICTS:",
        "-" * 60,
    ]

    icons = {
        Verdict.SUPPORTED: "OK",
        Verdict.PARTIAL: "~",
        Verdict.UNSUPPORTED: "X",
        Verdict.CONTRADICTED: "XX",
        Verdict.OFF_TOPIC: "?",
    }

    for i, result in enumerate(report.results, 1):
        icon = icons.get(result.verdict, "?")
        lines.append(f"\n{i}. [{icon}] {result.verdict.value.upper()}")
        lines.append(f"   Claim: {result.claim.text}")
        if result.evidence:
            lines.append(f"   Evidence: {result.evidence}")
        if result.notes:
            lines.append(f"   Notes: {result.notes}")

    lines.append("\n" + "=" * 60)
    lines.append("SUMMARY:")
    for verdict, count in report.summary.items():
        if count > 0:
            lines.append(f"  {verdict.value}: {count}")
    lines.append("=" * 60)

    return "\n".join(lines)
