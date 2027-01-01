import unittest

from backend.agent.verification import numeric_claims_supported, sanitize_answer


class NumericClaimVerificationTests(unittest.TestCase):
    def test_numeric_claim_without_evidence_is_unsupported(self):
        self.assertFalse(numeric_claims_supported("Le total est 42.", []))

    def test_non_numeric_answer_needs_no_numeric_evidence(self):
        self.assertTrue(numeric_claims_supported("Les ventes augmentent dans le temps.", []))

    def test_numeric_claim_must_match_evidence(self):
        evidence = [{"status": "succeeded", "results": {"total": 42}}]
        self.assertTrue(numeric_claims_supported("Le total est 42.", evidence))
        self.assertFalse(numeric_claims_supported("Le total est 43.", evidence))

    def test_matching_number_for_a_different_measure_is_not_enough(self):
        evidence = [{"status": "succeeded", "results": {"count": 43}}]
        self.assertFalse(numeric_claims_supported("Le revenu total est de 43 euros.", evidence))

    def test_measure_labels_can_match_across_french_and_english(self):
        evidence = [{"status": "succeeded", "results": {"average_amount": 43}}]
        self.assertTrue(numeric_claims_supported("Le montant moyen est de 43 euros.", evidence))

    def test_code_and_runtime_metadata_are_not_evidence(self):
        evidence = [{"status": "succeeded", "code": "result = 43", "duration_ms": 43,
                     "results": {"total": 42}}]
        self.assertFalse(numeric_claims_supported("Le total est 43.", evidence))

    def test_inspection_samples_are_not_execution_proofs(self):
        evidence = [{"inspection": {"samples": [{"total": 43}]}}]
        self.assertFalse(numeric_claims_supported("Le total est 43.", evidence))

    def test_unstamped_results_are_not_execution_proofs(self):
        evidence = [{"results": {"total": 43}}]
        self.assertFalse(numeric_claims_supported("Le total est 43.", evidence))

    def test_percentage_claim_matches_ratio_evidence(self):
        evidence = [{"status": "succeeded", "results": {"share": 0.25}}]
        self.assertTrue(numeric_claims_supported("La part est de 25 %.", evidence))

    def test_percentage_claim_still_requires_matching_evidence(self):
        evidence = [{"status": "succeeded", "results": {"share": 0.24}}]
        self.assertFalse(numeric_claims_supported("La part est de 25 %.", evidence))

    def test_sanitizer_removes_unsupported_number_but_keeps_supported_sentence(self):
        evidence = [{"status": "succeeded", "results": {"total": 42}}]
        answer, reasons = sanitize_answer("Le total est de 42. Le revenu est de 43 euros.", evidence)
        self.assertEqual(answer, "Le total est de 42.")
        self.assertEqual(reasons, ["numeric"])

    def test_sanitizer_removes_numeric_claim_when_there_is_no_execution_evidence(self):
        answer, reasons = sanitize_answer("Le total est de 42.", [])
        self.assertNotIn("42", answer)
        self.assertEqual(reasons, ["numeric"])

    def test_sanitizer_removes_causal_claim_but_keeps_causality_caveat(self):
        answer, reasons = sanitize_answer(
            "La hausse des prix provoque une baisse des achats. Ces données ne permettent pas de conclure à la cause.",
            [],
        )
        self.assertEqual(answer, "Ces données ne permettent pas de conclure à la cause.")
        self.assertEqual(reasons, ["causal"])


if __name__ == "__main__":
    unittest.main()
