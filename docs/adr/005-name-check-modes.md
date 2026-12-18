# Separate content scans from public-name screening

The original checker applied candidate resemblance rules to every word window in source files. That caused false positives in ordinary text and blocked unrelated commits. A test-only reproduction demonstrates the difference: a near spelling is acceptable in content but needs review when it is itself the proposed public name.

Policy field.name-policy.v2 separates the uses. Content mode normalizes NFKC/case, accents, punctuation, whitespace and legal suffixes, then matches complete tokens or complete adjacent phrases. Joining only whole tokens catches inserted separators without matching inside ordinary words. It uses neither edit distance nor phonetic comparison. Missing, unreadable or empty lists fail closed.

Candidate mode applies exact, token and meaningful substring matching to the proposed name, then edit-distance and phonetic resemblance to that candidate as a whole. Exact matches return fail. Fuzzy-only resemblance returns review, which exits nonzero and cannot issue clearance until a private human decision is represented by a reviewed policy update. The checker never automatically clears an ambiguous name. The new policy version invalidates receipts issued under the old matcher.

Hooks, commit-history scans and artifact scans use content mode. Receipt issuance screens the proposed candidate in candidate mode and scans its files in content mode. Both Python and TypeScript expose the distinction. CLI output is only PASS, FAIL or REVIEW; diagnostics never reveal private entries, substrings, rationale or hashes. Whole-repository checks against the real list report aggregate file counts only.

Policy v3 also normalizes attached legal suffixes with a five-character minimum
stem, strips all Unicode mark categories consistently in both languages, and
reviews fuzzy resemblance to distinctive tokens within multi-word candidate names.
Content still uses only complete token boundaries, without fuzzy comparison.
