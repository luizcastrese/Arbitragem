"""O piloto não admite arbitragem. Acatar uma versão não acata a seguinte."""
import unittest

from app.domain.acceptance import acceptance_status
from app.domain.frameworks import (
    RENTAL_EXIT, framework_from_lock, get_framework, resolve_case_framework,
)
from app.domain.pathway import (
    ARBITRATION, NON_BINDING, PathwayError, build_pathway, legal_effect,
    record_election, resolution_track,
)
from app.domain.rental import rental_queries


class RentalExitTests(unittest.TestCase):
    def setUp(self):
        self.path = build_pathway(
            entry_point="pre_litigation", matter_framework_id=RENTAL_EXIT,
            consumer_relation=False,
        )

    def test_lock_includes_rules(self):
        framework = resolve_case_framework(RENTAL_EXIT)
        locked = framework.lock_summary()
        self.assertEqual(framework_from_lock(locked).hash(), locked["hash"])
        self.assertEqual([r["id"] for r in locked["rules"]], locked["rule_ids"])
        self.assertEqual(get_framework(RENTAL_EXIT).hash(),
                         "cff3bb25a9e65d37ea253c4480d024b3be45dc9f910129a380e1a1af6d691eb7")

    def test_retrieval_is_scoped(self):
        queries = rental_queries({"framework": get_framework(RENTAL_EXIT).lock_summary()})
        self.assertEqual(set(queries), {"charges", "deposit", "condition", "repairs", "penalty"})
        self.assertFalse(rental_queries(None))
        self.assertFalse(rental_queries({"framework": {"id": "consumer_banking_v1"}}))

    def test_no_arbitration_even_with_inconsistent_elections(self):
        for party in ("claimant", "respondent"):
            with self.assertRaises(PathwayError):
                record_election(self.path, party=party, elected=True,
                                terms_version="2026-10-31", terms_sha256="a" * 64)
            self.path["arbitration_elections"][party] = {"elected": True}
        self.assertEqual(resolution_track(self.path), NON_BINDING)
        self.assertFalse(legal_effect(self.path, "decision", award={"adopted": True})["binding"])

    def test_same_version_required_for_agreement(self):
        records = []
        case = {"attestation": {"attestation_hash": "a"}, "decision_acceptances": records}

        def effect():
            return legal_effect(self.path, "decision", acceptance=acceptance_status(case))

        self.assertFalse(effect()["binding"])
        records.append({"party": "claimant", "attestation_hash": "a"})
        self.assertFalse(effect()["binding"])
        records.append({"party": "respondent", "attestation_hash": "a"})
        self.assertTrue(effect()["binding"])
        self.assertEqual(effect()["instrument"], "termo_de_acordo_extrajudicial")
        case["attestation"]["attestation_hash"] = "b"
        self.assertFalse(effect()["binding"])

    def test_other_matters_keep_hashes_and_elections(self):
        hashes = {
            "consumer_banking_v1": "b6d70d2985d0eb788874dc4040406c529e7c0cfbd7dd9d9f71c199fc7f9e370d",
            "digital_services_b2b_v1": "c656f69b917495eda40ad5ab168502ebc3f309c5c3ddaa59c5b509d3fb2cdd05",
            "commercial_balanced_v1": "df7804282506bb7e74a333cb6ecd89a976b4b5f49434b80f6fd57e7dd8a04adf",
        }
        for key, expected in hashes.items():
            self.assertEqual(get_framework(key).hash(), expected)
            self.assertNotIn("rules", get_framework(key).lock_summary())
        for key in ("consumer_banking_v1", "digital_services_b2b_v1"):
            path = build_pathway(entry_point="pre_litigation", matter_framework_id=key,
                                 consumer_relation=get_framework(key).consumer_relation)
            for party in ("claimant", "respondent"):
                path = record_election(path, party=party, elected=True,
                                       terms_version="2026-10-31", terms_sha256="a" * 64)
            self.assertEqual(resolution_track(path), ARBITRATION)
