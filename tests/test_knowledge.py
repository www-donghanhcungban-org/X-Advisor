"""Approved product and FAQ knowledge with revisions, validity windows and tenant scope (ROADMAP P0 08)."""

import json
import unicodedata
import unittest
from dataclasses import replace

from x_advisor.knowledge import EntryKind, KnowledgeBase, KnowledgeEntry, KnowledgeError

DAY = 86_400_000


def entry(**overrides: object) -> KnowledgeEntry:
    values: dict[str, object] = {
        "tenant_id": "tenant-a",
        "entry_id": "sku-1",
        "kind": EntryKind.PRODUCT,
        "revision": 1,
        "title": "Áo thun cotton",
        "body": "Áo thun cotton 100%, giặt máy được.",
        "valid_from_ms": 0,
        "valid_until_ms": None,
        "approved_by": "owner-1",
        "price_minor": 199_000,
        "currency": "VND",
    }
    values.update(overrides)
    return KnowledgeEntry(**values)  # type: ignore[arg-type]


def faq(**overrides: object) -> KnowledgeEntry:
    values: dict[str, object] = {
        "entry_id": "hours",
        "kind": EntryKind.FAQ,
        "title": "Giờ mở cửa",
        "body": "Cửa hàng mở cửa 08:00–17:00 mỗi ngày.",
        "price_minor": None,
        "currency": None,
    }
    values.update(overrides)
    return entry(**values)


class EntryValidationTests(unittest.TestCase):
    def test_a_ref_names_kind_id_and_revision(self) -> None:
        self.assertEqual("product:sku-1@1", entry().ref)
        self.assertEqual("faq:hours@2", faq(revision=2).ref)

    def test_content_must_be_approved_and_clean(self) -> None:
        for field, bad in (("approved_by", ""), ("title", " "), ("body", "a\x00b"), ("entry_id", "")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                entry(**{field: bad})

    def test_a_price_is_a_whole_number_of_minor_units_and_zero_is_not_missing(self) -> None:
        self.assertEqual(0, entry(price_minor=0).price_minor)
        self.assertIsNone(faq().price_minor)
        for bad in (-1, 1.5, True, "199000"):
            with self.subTest(price=bad), self.assertRaises(ValueError):
                entry(price_minor=bad)

    def test_only_a_product_has_a_price_and_a_price_needs_a_currency(self) -> None:
        with self.assertRaises(ValueError):
            faq(price_minor=100, currency="VND")
        with self.assertRaises(ValueError):
            entry(currency=None)
        with self.assertRaises(ValueError):
            entry(price_minor=None, currency="VND")

    def test_the_validity_window_must_be_a_real_interval(self) -> None:
        with self.assertRaises(ValueError):
            entry(valid_from_ms=5, valid_until_ms=5)
        with self.assertRaises(ValueError):
            entry(valid_from_ms=-1)
        with self.assertRaises(ValueError):
            entry(revision=0)
        with self.assertRaises(ValueError):
            entry(revision=True)

    def test_text_is_normalized_to_nfc(self) -> None:
        decomposed = unicodedata.normalize("NFD", "Áo dài")
        self.assertNotEqual("Áo dài", decomposed)
        self.assertEqual("Áo dài", entry(title=decomposed).title)


class RetrievalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.kb = KnowledgeBase()
        self.kb.add(entry())
        self.kb.add(faq())

    def test_lookup_returns_valid_entries_of_the_tenant_in_a_stable_order(self) -> None:
        found = self.kb.lookup("tenant-a", now_ms=10)
        self.assertEqual(["faq:hours@1", "product:sku-1@1"], [item.ref for item in found])

    def test_the_validity_window_includes_its_start_and_excludes_its_end(self) -> None:
        kb = KnowledgeBase()
        kb.add(faq(valid_from_ms=DAY, valid_until_ms=2 * DAY))
        self.assertEqual((), kb.lookup("tenant-a", now_ms=DAY - 1))
        self.assertEqual(1, len(kb.lookup("tenant-a", now_ms=DAY)))
        self.assertEqual(1, len(kb.lookup("tenant-a", now_ms=2 * DAY - 1)))
        self.assertEqual((), kb.lookup("tenant-a", now_ms=2 * DAY))

    def test_another_tenants_knowledge_is_never_returned_or_resolved(self) -> None:
        self.kb.add(entry(tenant_id="tenant-b", entry_id="sku-9", title="Áo khoác", body="Áo khoác dày."))
        self.assertEqual(["faq:hours@1", "product:sku-1@1"], [i.ref for i in self.kb.lookup("tenant-a", 10)])
        self.assertEqual(["product:sku-9@1"], [i.ref for i in self.kb.lookup("tenant-b", 10)])
        self.assertIsNone(self.kb.resolve("tenant-a", "product:sku-9@1", now_ms=10))
        self.assertEqual((), self.kb.lookup("tenant-c", 10))

    def test_a_price_change_is_a_new_revision_and_the_old_one_stays_auditable(self) -> None:
        self.kb.add(entry(revision=2, price_minor=179_000, valid_from_ms=DAY))
        now = [item for item in self.kb.lookup("tenant-a", DAY) if item.entry_id == "sku-1"]
        self.assertEqual([(2, 179_000)], [(item.revision, item.price_minor) for item in now])
        before = [item for item in self.kb.lookup("tenant-a", DAY - 1) if item.entry_id == "sku-1"]
        self.assertEqual([(1, 199_000)], [(item.revision, item.price_minor) for item in before])
        old = self.kb.get_revision("tenant-a", "product:sku-1@1")
        self.assertIsNotNone(old)
        self.assertEqual(199_000, old.price_minor if old else None)

    def test_resolve_accepts_only_a_ref_that_is_valid_now(self) -> None:
        self.kb.add(entry(revision=2, price_minor=179_000, valid_from_ms=DAY))
        self.assertIsNotNone(self.kb.resolve("tenant-a", "product:sku-1@2", now_ms=DAY))
        self.assertIsNone(self.kb.resolve("tenant-a", "product:sku-1@2", now_ms=DAY - 1))
        self.assertIsNotNone(self.kb.resolve("tenant-a", "product:sku-1@1", now_ms=DAY - 1))
        # Once revision 2 applies, citing the superseded price is refused.
        self.assertIsNone(self.kb.resolve("tenant-a", "product:sku-1@1", now_ms=DAY))
        self.assertIsNone(self.kb.resolve("tenant-a", "product:nope@1", now_ms=10))
        self.assertIsNone(self.kb.resolve("tenant-a", "garbage", now_ms=10))

    def test_an_expired_revision_cannot_be_resolved_even_though_it_is_kept(self) -> None:
        kb = KnowledgeBase()
        kb.add(faq(valid_until_ms=DAY))
        self.assertIsNone(kb.resolve("tenant-a", "faq:hours@1", now_ms=DAY))
        self.assertIsNotNone(kb.get_revision("tenant-a", "faq:hours@1"))

    def test_query_tokens_must_all_appear_and_composition_does_not_matter(self) -> None:
        self.assertEqual(
            ["product:sku-1@1"], [i.ref for i in self.kb.lookup("tenant-a", 10, query="cotton giặt")]
        )
        for word in ("Áo thun", "giờ mở"):
            nfd = unicodedata.normalize("NFD", word)
            with self.subTest(query=word):
                self.assertEqual(
                    self.kb.lookup("tenant-a", 10, query=word),
                    self.kb.lookup("tenant-a", 10, query=nfd),
                )
                self.assertEqual(1, len(self.kb.lookup("tenant-a", 10, query=nfd)))
        self.assertEqual((), self.kb.lookup("tenant-a", 10, query="không có"))

    def test_kind_filter_and_limit(self) -> None:
        self.assertEqual(["faq:hours@1"], [i.ref for i in self.kb.lookup("tenant-a", 10, kind=EntryKind.FAQ)])
        self.assertEqual(1, len(self.kb.lookup("tenant-a", 10, limit=1)))
        with self.assertRaises(ValueError):
            self.kb.lookup("tenant-a", 10, limit=0)
        with self.assertRaises(ValueError):
            self.kb.lookup("tenant-a", -1)

    def test_the_snapshot_revision_tracks_exactly_what_applies_now(self) -> None:
        first = self.kb.snapshot_revision("tenant-a", 10)
        self.assertEqual(first, self.kb.snapshot_revision("tenant-a", 11))
        other = KnowledgeBase()
        other.add(faq())
        other.add(entry())  # added in the opposite order
        self.assertEqual(first, other.snapshot_revision("tenant-a", 10))
        self.kb.add(entry(revision=2, price_minor=179_000, valid_from_ms=DAY))
        self.assertEqual(first, self.kb.snapshot_revision("tenant-a", DAY - 1))
        self.assertNotEqual(first, self.kb.snapshot_revision("tenant-a", DAY))
        self.assertNotEqual(first, self.kb.snapshot_revision("tenant-b", 10))


class RevisionRuleTests(unittest.TestCase):
    def test_revisions_must_follow_one_by_one_and_never_be_replaced(self) -> None:
        kb = KnowledgeBase()
        with self.assertRaises(KnowledgeError):
            kb.add(entry(revision=2))
        kb.add(entry())
        with self.assertRaises(KnowledgeError):
            kb.add(entry(price_minor=1))  # same revision again would rewrite history
        with self.assertRaises(KnowledgeError):
            kb.add(entry(revision=3))
        kb.add(entry(revision=2))
        self.assertEqual(2, len(kb))

    def test_a_superseded_revision_does_not_come_back_when_the_newer_one_expires(self) -> None:
        kb = KnowledgeBase()
        kb.add(faq(body="Mở cửa 08:00."))
        kb.add(faq(revision=2, body="Mở cửa 09:00.", valid_from_ms=100, valid_until_ms=200))
        self.assertEqual(["faq:hours@1"], [e.ref for e in kb.lookup("tenant-a", 50)])
        self.assertEqual(["faq:hours@2"], [e.ref for e in kb.lookup("tenant-a", 150)])
        self.assertEqual(
            [], list(kb.lookup("tenant-a", 250)), "revision 2 replaced revision 1 and then ended"
        )
        self.assertIsNone(kb.resolve("tenant-a", "faq:hours@1", 250))
        self.assertIsNone(kb.resolve("tenant-a", "faq:hours@2", 250))

    def test_the_same_id_in_two_tenants_is_two_independent_histories(self) -> None:
        kb = KnowledgeBase()
        kb.add(entry())
        kb.add(entry(tenant_id="tenant-b"))
        kb.add(entry(tenant_id="tenant-b", revision=2))
        with self.assertRaises(KnowledgeError):
            kb.add(replace(entry(), revision=2, entry_id="sku-2"))

    def test_a_product_cannot_become_an_faq_under_the_same_id(self) -> None:
        kb = KnowledgeBase()
        kb.add(entry())
        with self.assertRaises(KnowledgeError):
            kb.add(faq(entry_id="sku-1", revision=2))


class JsonLoadingTests(unittest.TestCase):
    def sample(self) -> list[dict[str, object]]:
        return [
            {
                "tenant_id": "tenant-a",
                "entry_id": "sku-1",
                "kind": "product",
                "revision": 1,
                "title": "Áo thun",
                "body": "Áo thun cotton.",
                "valid_from_ms": 0,
                "valid_until_ms": None,
                "approved_by": "owner-1",
                "price_minor": 199000,
                "currency": "VND",
            },
            {
                "tenant_id": "tenant-a",
                "entry_id": "hours",
                "kind": "faq",
                "revision": 1,
                "title": "Giờ mở cửa",
                "body": "08:00–17:00.",
                "valid_from_ms": 0,
                "approved_by": "owner-1",
            },
        ]

    def test_a_json_list_loads_into_a_knowledge_base(self) -> None:
        kb = KnowledgeBase.from_json(json.dumps(self.sample(), ensure_ascii=False))
        self.assertEqual(2, len(kb))
        found = {item.ref: item for item in kb.lookup("tenant-a", 0)}
        self.assertEqual(199_000, found["product:sku-1@1"].price_minor)
        self.assertIsNone(found["faq:hours@1"].valid_until_ms)

    def test_bad_documents_are_rejected_not_repaired(self) -> None:
        good = self.sample()
        cases = {
            "not a list": json.dumps({"entries": good}),
            "invalid json": "[",
            "unknown field": json.dumps([{**good[0], "discount": 5}]),
            "missing field": json.dumps([{k: v for k, v in good[0].items() if k != "approved_by"}]),
            "bad kind": json.dumps([{**good[0], "kind": "coupon"}]),
            "string price": json.dumps([{**good[0], "price_minor": "199000"}]),
            "duplicate key": '[{"tenant_id": "a", "tenant_id": "b"}]',
            "gap in revisions": json.dumps([good[0], {**good[0], "revision": 3}]),
        }
        for name, text in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                KnowledgeBase.from_json(text)


if __name__ == "__main__":
    unittest.main()
