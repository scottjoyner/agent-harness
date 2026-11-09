"""Offline acceptance for fixed HERDR -> Deathstar localhost Ollama broker."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import herdr_deathstar_local_canary as route


def successful():
    return {
        "status": "RESPONSE", "http_status": 200,
        "local_model": "deathstar_ollama",
        "provider_api_credential_used": False,
        "external_cloud_api_requests": 0,
        "local_generation_requests": 1,
        "model_returned_exact": True,
        "text_present": True,
        "exact_answer_passed": True,
        "source_config_changed": False,
        "model_load_persisted": False,
        "model_done_normally": True,
        "response_sha256": "f" * 64,
    }


class LocalModelTests(unittest.TestCase):
    def test_exact_local_route_and_preflight(self):
        self.assertEqual(route.MODEL, "qwen3-0.6b:latest")
        self.assertEqual(route.URL, "ssh://deathstar/127.0.0.1:11434/api/generate")
        code = route.REMOTE_OLLAMA_ONE
        compile(code, "<test-remote-script>", "exec")
        for value in (
            '"raw":True', '"think":False', '"keep_alive":0',
            '"num_predict":32', '"num_ctx":1024',
            '"/api/tags"', '"/api/ps"', 'MemAvailable:',
            'source_config_changed', 'model_load_persisted',
            'urllib.request.ProxyHandler({})', '"model_returned_exact"',
            '"/api/generate"', 'response.strip().strip(".!")=="ORBIT"',
        ):
            self.assertIn(value, code)
        self.assertNotIn("https://", code)
        self.assertNotIn("api_key", code)

    def test_host_broker_ssh_is_fixed_and_not_forwarding_agent(self):
        calls=[]
        def fake_runner(cmd,**kw):
            calls.append((cmd,kw))
            return SimpleNamespace(returncode=0,
                                   stdout=json.dumps(successful()),stderr="")
        result=route.do_post(runner=fake_runner)
        self.assertEqual(result,successful())
        self.assertEqual(len(calls),1)
        argv,options=calls[0]
        self.assertEqual(argv[-2:],["deathstar","python3 -B -"])
        self.assertIn("ForwardAgent=no",argv)
        self.assertIn("ClearAllForwardings=yes",argv)
        self.assertIn("StrictHostKeyChecking=yes",argv)
        self.assertTrue(options["capture_output"])
        self.assertEqual(options["timeout"],21)
        self.assertNotIn("OPENAI_API_KEY",options["env"])
        self.assertEqual(options["input"],route.REMOTE_OLLAMA_ONE)

    def test_remote_failures_fail_closed(self):
        for bad in (
            SimpleNamespace(returncode=255,stdout="",stderr=""),
            SimpleNamespace(returncode=0,stdout="NOT_JSON",stderr=""),
            SimpleNamespace(returncode=0,stdout="x"*8193,stderr=""),
        ):
            def fake_runner(*args,**kwargs):return bad
            out=route.do_post(runner=fake_runner)
            self.assertEqual(out["status"],"FAIL")

    def test_private_raw_fields_are_never_forwarded_to_guest(self):
        def fake_runner(*args,**kwargs):
            result=successful()
            result["remote_private_output"]="PRIVATE"
            result["key"]="SECRET"
            return SimpleNamespace(returncode=0,stdout=json.dumps(result),stderr="")
        got=route.do_post(runner=fake_runner)
        self.assertNotIn("key",got)
        self.assertNotIn("remote_private_output",got)
        self.assertNotIn("SECRET",json.dumps(got))

    def test_wrong_host_fails_before_execution(self):
        with patch.object(route.socket,"gethostname",return_value="xwing"):
            out=route.run("/nonexistent",offline=True)
        self.assertEqual(out["error"],"PREFLIGHT_DENIED")
        self.assertFalse(out["herdr_attributed"])
        self.assertEqual(out["provider_requests_sent"],0)


if __name__ == "__main__":
    unittest.main()
