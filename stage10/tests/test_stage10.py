"""No-network regression tests for Stage 10. Runs without Docker, Ollama or torch."""
import json
from contextlib import closing
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stage10 import agent_audit, agent_smoke, compare, docker_runner, evaluate, healthcheck, report
from scripts.cleanup_stage10_training import inspect, OLD_FILES


class Benchmarks(unittest.TestCase):
    def test_tasks(self):
        cases=evaluate.load_cases(evaluate.DEFAULT_CASES)
        self.assertGreaterEqual(len(cases),5)
        self.assertEqual(len({x['id'] for x in cases}),len(cases))

    def test_code_fences(self):
        self.assertEqual(evaluate.extract_code('```python\ndef f():\n  return 3\n```'),'def f():\n  return 3\n')

    def test_mock_generation(self):
        task={'id':'add','prompt':'add','tests':'assert True'}
        result=evaluate.evaluate_case(task,model='test',
            inference=lambda *_:{'content':'def add(a,b): return a+b','eval_count':20,'eval_duration_ns':500_000_000,'elapsed_seconds':1},
            runner=lambda *_:{'status':'passed','passed':True,'output':'1 passed'})
        self.assertTrue(result['passed'])
        self.assertEqual(result['tokens_per_second'],40)

    def test_syntax_only_is_not_success(self):
        task={'id':'a','prompt':'a','tests':'assert True'}
        result=evaluate.evaluate_case(task,model='test',syntax_only=True,
                                     inference=lambda *_:{'content':'x=1','elapsed_seconds':1})
        self.assertFalse(evaluate.summarize([result],True)['complete'])

    def test_infrastructure_incomplete(self):
        self.assertIsNone(evaluate.summarize([{'status':'infrastructure_error','passed':False}],False)['pass_rate'])

    def test_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'a.jsonl'; row={'id':'x','prompt':'foo','tests':'assert True'}
            path.write_text(json.dumps(row)+'\n'+json.dumps(row),encoding='utf-8')
            with self.assertRaises(ValueError):evaluate.load_cases(path)

    def test_html_escaping(self):
        body=report.build_html({'model':'<script>x</script>','summary':{},'results':[{'id':'x','details':'<img src=x>'}]})
        self.assertNotIn('<script>x</script>',body)
        self.assertIn('&lt;img',body)

    def test_compare_complete_matched(self):
        a={'model':'a','summary':{'complete':True,'infrastructure_errors':0,'passed':1,'pass_rate':1},'results':[{'id':'x','status':'passed'}]}
        b={'model':'b','summary':{'complete':True,'infrastructure_errors':0,'passed':0,'pass_rate':0},'results':[{'id':'x','status':'failed'}]}
        self.assertEqual(compare.compare(a,b)['pass_rate_change'],-1)
        b['summary']['complete']=False
        with self.assertRaises(ValueError):compare.compare(a,b)

    def test_docker_protections(self):
        class Result:
            returncode=0;stdout='passed';stderr=''
        with patch('stage10.docker_runner.subprocess.run',return_value=Result()) as mock:
            self.assertTrue(docker_runner.run_tests('x=1','def test_ok(): assert True')['passed'])
        args=mock.call_args.args[0]
        self.assertEqual(args[args.index('--network')+1],'none')
        self.assertIn('--read-only',args)
        self.assertIn('--cap-drop',args)

    def test_docker_timeout_cleanup(self):
        with patch('stage10.docker_runner.subprocess.run') as mock:
            mock.side_effect=[subprocess.TimeoutExpired('docker',10),object()]
            result=docker_runner.run_tests('x=1','def test_ok(): assert True')
        self.assertEqual(result['status'],'timeout')
        self.assertEqual(mock.call_args_list[1].args[0][:3],['docker','rm','-f'])


class IntegrationChecks(unittest.TestCase):
    def test_all_services_ready(self):
        def fetch(path):
            if path=='/health':return {'ollama':'connected','model_installed':True}
            if path=='/sandbox/health':return {'docker_ready':True}
            return {'projects':[]}
        result=healthcheck.check_all(fetch)
        self.assertTrue(result['ready'])
        self.assertEqual(len(result['checks']),8)

    def test_model_offline(self):
        result=healthcheck.check_all(lambda path: {'ollama':'disconnected','model_installed':False} if path=='/health' else {'docker_ready':True})
        self.assertFalse(result['checks']['chat_backend']['ok'])

    def test_docker_offline(self):
        result=healthcheck.check_all(lambda path: {'ollama':'connected','model_installed':True} if path=='/health' else {'docker_ready':False,'reason':'Docker offline'} if path=='/sandbox/health' else {})
        self.assertFalse(result['ready'])
        self.assertIn('Docker offline',result['checks']['docker_sandbox']['message'])

    def test_audit_counts(self):
        result=agent_audit.summarize_runs([{'status':'verified','applied_bytes':12}, {'status':'needs_review','applied_bytes':4},{'status':'awaiting_scope_approval'}])
        self.assertEqual(result['observed_verification_rate'],0.5)
        self.assertEqual(result['total_applied_bytes'],16)

    def test_empty_runs(self):
        self.assertIsNone(agent_audit.summarize_runs([])['observed_verification_rate'])

    def test_read_only_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'autopilot.db'
            with closing(sqlite3.connect(db)) as conn:
                conn.execute('CREATE TABLE autopilot_runs (payload TEXT, updated_at TEXT)')
                conn.execute('INSERT INTO autopilot_runs VALUES (?,?)',(json.dumps({'status':'verified'}),'2026-12-08'))
                conn.commit()
            self.assertEqual(agent_audit.load_runs(db)[0]['status'],'verified')

    def test_safe_plan_request(self):
        x=agent_smoke.prepare_payload('Stage10Demo','Create hello.py to print 2 + 3.','hello.py')
        self.assertEqual(x['test_preset'],'python_syntax')
        self.assertEqual(len(x),4)

    def test_unsafe_plan_rejected(self):
        with self.assertRaises(ValueError):agent_smoke.prepare_payload('../private','Create a program','hello.py')
        with self.assertRaises(ValueError):agent_smoke.prepare_payload('Stage10Demo','Create a program','../private.py')

    def test_cleanup_modified_file_is_kept(self):
        relative=next(iter(OLD_FILES))
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/relative;file.parent.mkdir(parents=True);file.write_text('edited')
            self.assertIn('SKIPPED',dict(inspect(Path(tmp),apply=True))[relative])
            self.assertTrue(file.exists())


if __name__=='__main__':unittest.main()
