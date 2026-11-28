import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from cloud_benchmark import CASES, PAISE_LIMIT, PRIMARY, RATES, SMOKE, execute, ledger, proposal, write_once
from dincharya.intent_cloud import ENDPOINTS, CloudFailure, Completion
from dincharya.intent_model import (FIELDS, Profile, Provider, TokenRates, Uninterpretable, configured,
                                   model_input, provider_client)


def intent(**fields):
    return json.dumps(dict.fromkeys(FIELDS,"")|fields)


def profile(provider):
    model=RATES[provider].model if provider in RATES else "gemini-3.1-flash-lite"
    return Profile(provider,model,"",ENDPOINTS.get(provider,"https://llm.example.org"),5,20,900_000,45_000)


class MockContracts(TestCase):
    def test_stateless_provider_wire_formats(self):
        text=intent(kind="panchang",day="today")
        for name,path,auth in (
            ("sarvam","/v2/chat/completions","api-subscription-key"),
            ("openai","/v1/responses","authorization"),
            ("anthropic","/v1/messages","x-api-key"),
            ("gemini","/v1beta/models/gemini-3.1-flash-lite:generateContent","x-goog-api-key"),
            ("compatible","/v1/chat/completions","authorization"),
        ):
            with self.subTest(provider=name):
                p=profile(name)
                calls=[]
                def wire(req):
                    calls.append(req.url.path)
                    self.assertEqual(req.url.path,path)
                    self.assertEqual(req.url.host,p.endpoint.split("//")[1])
                    self.assertIsNotNone(req.headers.get(auth))
                    self.assertFalse(req.url.query)
                    body=json.loads(req.content)
                    self.assertNotIn("tools",body)
                    self.assertNotIn("telegram_id",req.content.decode())
                    if name=="openai":
                        self.assertIs(body["store"],False)
                        self.assertIs(body["text"]["format"]["strict"],True)
                        self.assertEqual(body["reasoning"]["effort"],"none")
                        reply=dict(model=p.model,status="completed",usage={"input_tokens":100,"output_tokens":80},
                                   output=[dict(type="message",content=[dict(type="output_text",text=text)])])
                    elif name=="anthropic":
                        self.assertEqual(body["output_config"]["format"]["type"],"json_schema")
                        reply=dict(model=p.model,stop_reason="end_turn",usage={"input_tokens":95,
                            "cache_read_input_tokens":5,"output_tokens":80},content=[dict(type="text",text=text)])
                    elif name=="gemini":
                        self.assertEqual(body["generationConfig"]["responseMimeType"],"application/json")
                        reply=dict(modelVersion=p.model,usageMetadata={"promptTokenCount":100,"candidatesTokenCount":80},
                                   candidates=[dict(finishReason="STOP",content={"parts":[dict(text=text)]})])
                    else:
                        self.assertIs(body["response_format"]["json_schema"]["strict"],True)
                        self.assertIs(body["stream"],False)
                        if name=="sarvam":
                            self.assertIsNone(body["reasoning_effort"])
                        reply=dict(model=p.model,usage={"prompt_tokens":100,"completion_tokens":80},
                                   choices=[dict(finish_reason="stop",message={"content":text})])
                    return httpx.Response(200,json=reply)
                with httpx.MockTransport(wire) as client:
                    got=Provider(client,p,"fixture-only").infer("Today's tithi?",{"telegram_id":876})
                self.assertEqual(got.kind,"panchang")
                self.assertEqual(calls,[path])

    def test_minimal_context_and_explicit_origin(self):
        self.assertEqual(json.loads(model_input("Date?",{"basis":{"purnimanta":{"paksha":"shukla","tithi":12,
            "month":"chaitra","intercalation":"ordinary","owner":44}},"clock":"12:34"})),{
            "request":"Date?","calendar":{"basis":{"purnimanta":{
                "paksha":"shukla","tithi":12,"month":"chaitra","intercalation":"ordinary"}}}})
        custom=vars(profile("compatible"))
        with self.assertRaises(Uninterpretable):
            Profile.read(json.dumps(custom))
        self.assertEqual(Profile.read(json.dumps(custom),compatible_origins=("https://llm.example.org",)).provider,"compatible")
        for origin in ("http://llm.example.org","https://127.0.0.1","https://llm.example.org/v1",
                       "https://user@llm.example.org","https://api.openai.com"):
            with self.assertRaises(Uninterpretable):
                Profile.read(json.dumps(custom|{"endpoint":origin}),compatible_origins=(origin,))
        with self.assertRaises(Uninterpretable):
            Profile.read(json.dumps(vars(profile("sarvam"))|{"endpoint":"https://api.sarvam.ai.example.org"}))

    def test_cloud_live_requires_release_and_profile_bound_consent(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ,{"DINCHARYA_MODEL_MODE":"live","CI":""}):
            root=Path(tmp)
            raw=json.dumps(vars(profile("sarvam"))).encode()
            write_once(root/"llm.json",raw)
            write_once(root/"sarvam.key",b"fixture-key-content-000000")
            with self.assertRaises(OSError):
                configured(root,True,"a"*64)
            write_once(root/"cloud-live.json",json.dumps(dict(release_sha256="a"*64,
                profile_sha256=hashlib.sha256(raw).hexdigest(),personal_processing=True,
                rates_micro_usd_per_million=dict(regular=100_000,cached=10_000,written=125_000,output=500_000))).encode())
            with self.assertRaises(Uninterpretable):
                configured(root,True,"b"*64)
            with patch("dincharya.intent_model.provider_client"):
                self.assertEqual(configured(root,True,"a"*64).profile.provider,"sarvam")

    def test_mock_default_and_ci_block_network_before_reading_files(self):
        for environ in ({}, {"CI":"1","DINCHARYA_MODEL_MODE":"live"}, {"DINCHARYA_MODEL_MODE":"mock"}):
            with self.subTest(environ=environ), patch.dict(os.environ,environ,clear=True):
                with patch("dincharya.intent_model.protected") as secret, patch("httpx.HTTPTransport") as dial:
                    self.assertIsNone(configured(Path("/private-fixture"),True,"a"*64))
                    with self.assertRaises(ValueError):
                        provider_client(profile("openai"),True)
                    with self.assertRaises(ValueError):
                        Provider(object(),profile("openai"),"fixture")
                    secret.assert_not_called()
                    dial.assert_not_called()

    def test_priced_envelope_rejects_underfunded_per_request_budget(self):
        quote=dict(regular=100_000,cached=10_000,written=125_000,output=500_000)
        with self.assertRaises(Uninterpretable):
            TokenRates.read(quote,1100)
        rates=TokenRates.read(quote,1152)
        usage=Completion(None,100,50,10,"fixture","refused")
        self.assertEqual(rates.measured(usage),35)

    def test_sarvam_status_identity_usage_and_tool_outputs_fail_closed(self):
        p=profile("sarvam")
        base=dict(model=p.model,usage={"prompt_tokens":100,"completion_tokens":80},
                  choices=[dict(finish_reason="stop",message={"content":intent(kind="help")})])
        for name,reply in (
            ("http_status",httpx.Response(429,text="should not appear")),
            ("model_identity",httpx.Response(200,json=base|{"model":"unexpected"})),
            ("usage_envelope",httpx.Response(200,json=base|{"usage":{"prompt_tokens":9001,"completion_tokens":80}})),
            ("response_size",httpx.Response(200,content=b"x"*66_000)),
        ):
            requests=[]
            with httpx.MockTransport(lambda req:requests.append(req) or reply) as client:
                with self.assertRaises(CloudFailure) as err:
                    Provider(client,p,"fixture-only").infer("Sample",None)
            self.assertEqual(err.exception.category,name)
            self.assertEqual(len(requests),1)
        base["choices"][0]["message"]["tool_calls"]=[{"name":"approve"}]
        with httpx.MockTransport(lambda _:httpx.Response(200,json=base)) as client:
            with self.assertRaises(Uninterpretable):
                Provider(client,p,"fixture-only").infer("Sample",None)


class BenchmarkTest(TestCase):
    def test_scope_cost_and_distinct_multilingual_cases(self):
        self.assertEqual(len(CASES),129)
        self.assertEqual(len({case.id for case in CASES}),129)
        self.assertEqual(len({case.language for case in CASES}),3)
        self.assertLess(proposal((*PRIMARY,"anthropic"),"fixture")["reservation_paise"],PAISE_LIMIT)

    def test_blocked_full_smoke_gate_replay_and_durable_cost(self):
        plan=proposal(PRIMARY,"fixture")
        expected={case.text:case.expected for case in CASES}
        calls=[]
        class Synthetic:
            def complete_cloud(self,text,context):
                calls.append(text)
                return Completion(intent(**expected[text]),200,80,0,"fixture","completed")
        ports={name:Synthetic() for name in PRIMARY}
        with TemporaryDirectory() as tmp:
            fixture=Path(tmp)/"usage.sqlite3"
            with ledger(fixture,plan) as conn:
                with self.assertRaisesRegex(ValueError,"smoke_evidence_incomplete"):
                    execute(conn,plan,"full",ports)
                self.assertEqual(calls,[])
                self.assertEqual(execute(conn,plan,"smoke",ports),0)
                with self.assertRaisesRegex(ValueError,"benchmark_stage_already_started"):
                    execute(conn,plan,"smoke",ports)
                self.assertEqual(len(calls),len(SMOKE)*2)
            conn.close()
            with ledger(fixture,plan) as conn:
                self.assertEqual(execute(conn,plan,"full",ports),0)
                self.assertEqual(len(calls),(len(SMOKE)+len(CASES))*2)
                self.assertEqual(conn.execute("SELECT sum(reserve) FROM call").fetchone()[0],plan["reservation_paise"])
            conn.close()
