"""Offline synthetic SQLite tests for read-only OpenCode usage observer."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from opencode_local_usage_audit import audit, safe_model, auth_presence


def fake_db(path: Path):
    db=sqlite3.connect(str(path))
    db.executescript("""
    CREATE TABLE session(model TEXT, cost REAL, tokens_input INTEGER,
                         tokens_output INTEGER, directory TEXT, title TEXT, agent TEXT);
    """)
    rows=[
        ({"id":"thinkingmachines/inkling:free","providerID":"openrouter"},0.0,100,22,"/work/other","Task","build"),
        ({"id":"thinkingmachines/inkling:free","providerID":"openrouter"},0.0,50,11,"/work/other","Task","build"),
        ({"id":"space-bunny-free","providerID":"opencode"},0.0,200,12,"/work/other","Task","build"),
        ({"id":"openrouter/free","providerID":"openrouter"},0.0,30,3,"/work/other","Task","build"),
        ({"id":"paid-model","providerID":"openrouter"},3.0,35,3,"/work/other","Task","build"),
        ({"id":"space-bunny-free","providerID":"opencode"},0.0,50,5,"/scratch/herdr-pilot","Test","build"),
        ({"id":"big-pickle","providerID":"opencode"},0.0,50,4,"/scratch/other","Omnigent experiment","build"),
    ]
    db.executemany("INSERT INTO session VALUES(?,?,?,?,?,?,?)",
                   [(json.dumps(x),*y) for x,*y in rows])
    db.commit();db.close()


class TestUsageObserver(unittest.TestCase):
    def test_identity_filter(self):
        self.assertEqual(safe_model(json.dumps({"id":"foo:free","providerID":"openrouter"})),("openrouter","foo:free"))
        for obj in (
            {"id":"openrouter/free","providerID":"openrouter"},
            {"id":"paid","providerID":"openrouter"},
            {"id":"secret","providerID":"opencode"},
            {"id":"x","providerID":"unknown"},
            {"id":{"x":3},"providerID":"openrouter"},
        ):
            with self.subTest(obj=obj):
                self.assertIsNone(safe_model(json.dumps(obj)))

    def test_sanitized_aggregate_not_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"opencode.db";fake_db(f);out=audit(f)
        self.assertEqual(out["legacy_session_count"],7)
        self.assertEqual(out["herdr_marker_session_count"],1)
        self.assertEqual(out["omnigent_marker_session_count"],1)
        self.assertEqual(out["free_label_groups"],3)
        self.assertFalse(out["independently_verified_herdr_usage"])
        self.assertFalse(out["independently_verified_provider_billing"])
        self.assertEqual(out["model_requests_sent"],0)
        router=next(x for x in out["model_groups"] if x["provider_id"]=="openrouter")
        self.assertEqual(router["session_count"],2)
        self.assertEqual(router["client_reported_output_tokens"],33)
        self.assertFalse(router["provider_zero_charge_verified"])
        self.assertFalse(any(x["model_id"]=="openrouter/free" for x in out["model_groups"]))

    def test_auth_presence_never_leaks_secrets(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"auth.json"
            p.write_text(json.dumps({
                "openrouter": {"key": "SECRET_DONT_PRINT"},
                "google": {"key": "OTHER_SECRET"},
                "some_private_provider": {"secret": "HIDE_ME"},
            }), encoding="utf-8")
            result=auth_presence(p)
        as_text=json.dumps(result)
        self.assertTrue(result["credential_entry_present"]["openrouter"])
        self.assertTrue(result["credential_entry_present"]["google"])
        self.assertFalse(result["credential_entry_present"]["groq"])
        self.assertFalse(result["account_entitlement_verified"])
        self.assertNotIn("SECRET", as_text)
        self.assertNotIn("private_provider", as_text)

    def test_auth_file_symlink_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"auth.json";p.write_text('{"openrouter":{"key":"private"}}')
            symlink=Path(root)/"link.json";symlink.symlink_to(p)
            result=auth_presence(symlink)
            self.assertFalse(result["auth_source_inspected"])
            self.assertFalse(any(result["credential_entry_present"].values()))

    def test_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            real=Path(tmp)/"db";fake_db(real);link=Path(tmp)/"link";link.symlink_to(real)
            with self.assertRaises(ValueError):
                audit(link)

    def test_missing_legacy_schema_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"db";c=sqlite3.connect(str(f));c.execute("CREATE TABLE nope(a)");c.close()
            with self.assertRaises(ValueError):
                audit(f)


if __name__ == "__main__":
    unittest.main()
