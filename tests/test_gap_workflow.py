import copy
import json
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from local.common import LANGS
from local.tools import gap_workflow as w


class WorkflowTests(unittest.TestCase):
    def test_wa_pipeline_never_publishes_on_reference_failure_or_regression(self):
        # Exercise generation -> shrink -> independent oracle -> admission ->
        # publisher boundary, without modifying the real corpus or running Docker.
        for failure in ('reference', 'regression', 'external_runtime', None):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);corpus=root/'corpus';(corpus/'2576').mkdir(parents=True)
                baseline=[{'args':{'nums':[2,2]},'expected':0}]
                raw=json.dumps(baseline).encode();(corpus/'2576/cases.json').write_bytes(raw)
                slot={'qid':2576,'model':'m','lang':'python3','cand':1,'task':'gen','leetcode':'Wrong Answer'}
                task={'id':'target','slot':slot,'status':'running'}
                job={'tasks':[task],'covered_slots':[slot],'skipped_slots':[]}
                args=SimpleNamespace(job=root/'job',seed=1,samples=1,publish=True)
                directory=args.job/'target';directory.mkdir(parents=True)
                found={'args':{'nums':[1,2,3,6]},'expected':4}
                if failure=='external_runtime':
                    args.candidate_dir=root/'inputs'
                    w.save(args.candidate_dir/'2576.json',{'qid':2576,'case':{'args':found['args'],'expected':999}})
                vr={'planned':1,'executed':1,'missing':0,'judge_error':0,'broken':int(failure=='regression'),
                    'regressed':0,'results':[{**slot,'outcome':'fixed','identity':{}}]}
                def reference(qid,lang,*args):
                    return {'lang':lang,'status_full':'Wrong Answer' if failure=='reference' and lang=='cpp' else 'Accepted','runtime_ms':1}
                with patch.object(w,'CORPUS',corpus),\
                     patch.object(w,'observe',side_effect=[{'identity':{},'result':{'ac_status':'Accepted'}},
                           {'result':{'ac_status':'Runtime Error' if failure=='external_runtime' else 'Wrong Answer',
                                      'total_correct':0 if failure=='external_runtime' else 1}}]),\
                     patch('local.harness.typespec.parse_python_snippet',return_value=object()),\
                     patch('local.gen_testcases.auto_fuzz.gen_args',return_value=found['args']),\
                     patch('local.gen_testcases.routed_inputs.generate',return_value=found['args']),\
                     patch('local.gen_testcases.differential.python_outputs',return_value=[4]),\
                     patch('local.gen_testcases.shrink.shrink_case',return_value=found),\
                     patch('local.gen_testcases.scale_expand.validate',return_value=([found],{})),\
                     patch('local.gen_testcases.validate.golden_one',side_effect=reference),\
                     patch('local.gen_testcases.apply_found.verify_candidate',return_value=vr),\
                     patch('local.harness.identity.verification_identity',return_value={}),\
                     patch.object(w,'backup_database'),patch.object(w,'invalidate'),\
                     patch('local.gen_testcases.corpus_io.publish_cases') as publish:
                    if failure in ('reference','regression'):
                        with self.assertRaises(ValueError):w.repair_wa(task,job,directory,args)
                        publish.assert_not_called()
                        self.assertNotEqual(task['status'],'publishing')
                    else:
                        self.assertEqual(w.repair_wa(task,job,directory,args)['status'],'published')
                        publish.assert_called_once()
                        # Intent was checkpointed before the publisher was invoked.
                        self.assertEqual(json.loads((args.job/'job.json').read_bytes())['tasks'][0]['status'],'publishing')
                self.assertEqual((corpus/'2576/cases.json').read_bytes(),raw)

    def test_diagnostic_infrastructure_failure_preserves_raw_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'corpus/1').mkdir(parents=True)
            w.save(root/'corpus/1/cases.json',[{'args':{},'expected':0}])
            code=root/'code.txt';code.write_text('submission',encoding='utf-8')
            evidence={'result':{'state':'INCOMPLETE','_meta':{'error':'Docker connection failed'}},
                      'result_validation_errors':['execution:incomplete']}
            dest=root/'diagnostic';dest.mkdir()
            with patch.object(w,'CORPUS',root/'corpus'),patch.object(w,'code_path',return_value=code),\
                 patch.object(w,'observe',return_value=evidence):
                out=w.diagnose({'qid':1,'leetcode':'Accepted'},dest)
            self.assertEqual(out['status'],'diagnostic_incomplete')
            self.assertEqual(json.loads((dest/'diagnostic.json').read_bytes())['result']['_meta']['error'],'Docker connection failed')
            self.assertTrue((dest/'submission.txt').exists())

    def test_independent_matching_oracle_detects_bad_expected(self):
        from local.gen_testcases.small_oracles import evaluate
        case={'args':{'nums':[1,2,11,5,11,12,3,1,12]},'expected':8}
        self.assertEqual(evaluate(2576,case)['status'],'verified')
        case['expected']=6
        self.assertEqual(evaluate(2576,case)['status'],'disagrees')
        self.assertEqual(evaluate(2576,{'args':{'nums':[1]*17},'expected':0})['status'],'unsupported')
        self.assertEqual(evaluate(624,{})['status'],'unsupported')
    def test_plan_selects_current_default_scope_and_protects_holdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'local.db'
            with sqlite3.connect(db) as c:
                c.executescript('''
                CREATE TABLE problems(qid INTEGER,in_ft_test INTEGER,split TEXT);
                CREATE TABLE slots(qid INTEGER,model TEXT,lang TEXT,cand INTEGER,
                task TEXT,lc_origin TEXT,local_origin TEXT,identity_status TEXT,
                identity_reason TEXT,klass TEXT,leetcode TEXT);
                INSERT INTO problems VALUES(1,1,'dev'),(2,1,'holdout'),(3,0,'dev');
                ''')
                def row(q, model, identity='current', origin='all_models'):
                    return (q,model,'python3',1,'gen','submissions',origin,identity,'','false_ac','Wrong Answer')
                c.executemany('INSERT INTO slots VALUES(?,?,?,?,?,?,?,?,?,?,?)',[
                    row(1,'eligible'),row(2,'holdout'),row(1,'old','stale'),
                    row(1,'missing','unverifiable'),row(3,'outside'),row(1,'cache',origin='cache')])
            c.close()
            job=w.plan(db)
            self.assertEqual([(t['slot']['model'],t['branch']) for t in job['tasks']],
                             [('eligible','wa'),('holdout','holdout_readonly')])
            self.assertEqual(len(job['covered_slots']),2)
            self.assertEqual(len(job['skipped_slots']),2)

    def fixtures(self):
        target={'model':'m','lang':'python3','cand':1,'task':'gen'}
        vr={'planned':1,'executed':1,'missing':0,'judge_error':0,'broken':0,'regressed':0,
            'results':[{**target,'outcome':'fixed'}]}
        refs=[{'lang':lang,'status_full':'Accepted','runtime_ms':1} for lang in LANGS]
        return vr,refs,target

    def test_gate_rejects_regression_incomplete_and_wrong_target(self):
        vr,refs,target=self.fixtures()
        w.gate(vr,refs,target)
        for key in ('missing','judge_error','broken','regressed'):
            bad=copy.deepcopy(vr);bad[key]=1
            with self.subTest(key=key),self.assertRaises(ValueError):w.gate(bad,refs,target)
        bad=copy.deepcopy(vr);bad['executed']=0
        with self.assertRaises(ValueError):w.gate(bad,refs,target)
        bad=copy.deepcopy(vr);bad['results'][0]['outcome']='same'
        with self.assertRaises(ValueError):w.gate(bad,refs,target)

    def test_gate_requires_all_languages_and_finite_trusted_measurement(self):
        vr,refs,target=self.fixtures()
        for value in (None,float('nan'),float('inf'),-1):
            bad=copy.deepcopy(refs);bad[0]['runtime_ms']=value
            with self.subTest(value=value),self.assertRaises(ValueError):w.gate(vr,bad,target)
        bad=copy.deepcopy(refs);bad[0]['lang']=bad[1]['lang']
        with self.assertRaises(ValueError):w.gate(vr,bad,target)
        bad=copy.deepcopy(refs);bad[0]['status_full']='Wrong Answer'
        with self.assertRaises(ValueError):w.gate(vr,bad,target)

    def test_scope_cannot_fabricate_lc_truth_or_drop_current_slots(self):
        from local.gen_testcases import apply_found as a
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'local.db'
            with sqlite3.connect(db) as c:
                c.executescript('''CREATE TABLE slots(qid INTEGER,model TEXT,lang TEXT,cand INTEGER,
                    task TEXT,leetcode TEXT,lc_origin TEXT,local_origin TEXT,identity_status TEXT);
                    INSERT INTO slots VALUES(1,'m','python3',1,'gen','Accepted','submissions','all_models','current');''')
            c.close()
            with patch.object(a,'LOCAL_DB',db):
                out=a.verify_candidate(1,[{'args':{},'expected':0}],'docker',
                                       baseline_corpus=[],slot_plan=[])
                self.assertIn('differs',out['skipped'])
                out=a.verify_candidate(1,[{'args':{},'expected':0}],'docker',baseline_corpus=[],
                                       slot_plan=[('m','python3',1,'gen','Wrong Answer')])
                self.assertIn('differs',out['skipped'])

    def test_completed_refresh_does_not_execute_again(self):
        with patch.object(w,'command') as command:
            w.refresh({'refresh_qids':[1],'refresh_done':True},Path('unused'))
            command.assert_not_called()

    def test_combined_cleanup_forward_skips_changed_corpus_and_holdout(self):
        # A cleanup makes that qid stale until refresh. Never evaluate another
        # target against its frozen old plan; other dev qids may proceed.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);jobpath=root/'job'
            tasks=[{'id':str(q),'status':'pending','branch':branch,
                    'slot':{'qid':q,'eval_split':split}} for q,branch,split in
                    [(1,'wa','dev'),(2,'crash','dev'),(3,'holdout_readonly','holdout'),(4,'diagnose','dev')]]
            job={'python':w.platform.python_version(),'tasks':tasks,'refresh_qids':[],
                 'refresh_done':False,'commands':[]}
            w.save(jobpath/'job.json',job)
            with patch.object(w,'JOBS',root/'jobs'),\
                 patch.object(w.sys,'argv',['workflow','run','--job',str(jobpath),'--branch','forward',
                     '--cleanup-qids','1','--candidate-dir',str(root/'inputs'),'--publish']),\
                 patch('local.harness.identity.image_digest',return_value='sha256:test'),\
                 patch('local.harness.runner.DOCKER_IMAGE','local-judge:1'),\
                 patch.object(w,'require_dashboard'),\
                 patch.object(w,'cleanup',return_value={'status':'published'}) as cleanup,\
                 patch.object(w,'assert_current'),\
                 patch.object(w,'repair_wa',return_value={'status':'verified_proposal'}) as repair,\
                 patch.object(w,'diagnose') as diagnose,patch.object(w,'refresh') as refresh:
                w.main()
                cleanup.assert_called_once()
                repair.assert_called_once()
                self.assertEqual(repair.call_args.args[0]['slot']['qid'],2)
                self.assertTrue(repair.call_args.args[3].publish)
                self.assertEqual(repair.call_args.args[3].candidate_dir,root/'inputs')
                diagnose.assert_not_called()
                self.assertEqual(refresh.call_args.args[0]['refresh_qids'],[1])

    def test_service_failure_blocks_before_cleanup_or_candidate_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);jobpath=root/'job'
            job={'python':w.platform.python_version(),'tasks':[],'refresh_qids':[],
                 'refresh_done':False,'commands':[]}
            w.save(jobpath/'job.json',job)
            with patch.object(w,'JOBS',root/'jobs'),\
                 patch.object(w.sys,'argv',['workflow','run','--job',str(jobpath),'--publish','--cleanup-qids','1']),\
                 patch.object(w.urllib.request,'urlopen',side_effect=OSError('service stopped')),\
                 patch.object(w,'cleanup') as cleanup,patch.object(w,'repair_wa') as repair:
                with self.assertRaisesRegex(RuntimeError,'before any publication'):w.main()
                cleanup.assert_not_called();repair.assert_not_called()
            self.assertFalse((root/'jobs/.workflow.lock').exists())

    def test_resuming_published_and_verified_job_does_not_requeue_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);corpus=root/'corpus';(corpus/'1').mkdir(parents=True)
            data=b'[]';(corpus/'1'/'cases.json').write_bytes(data)
            jobpath=root/'job'
            job={'python':w.platform.python_version(),'tasks':[{'status':'published','slot':{'qid':1},
                 'publication':{'new_sha256':w.sha(b'earlier corpus')}}], 'refresh_qids':[1],
                 'refresh_done':True,'commands':[]}
            w.save(jobpath/'job.json',job)
            with patch.object(w,'JOBS',root/'jobs'),patch.object(w,'CORPUS',corpus),\
                 patch.object(w.sys,'argv',['workflow','run','--job',str(jobpath)]),\
                 patch('local.harness.identity.image_digest',return_value='sha256:test'),\
                 patch('local.harness.runner.DOCKER_IMAGE','local-judge:1'),\
                 patch.object(w,'command') as command:
                w.main()
                command.assert_not_called()
            saved=json.loads((jobpath/'job.json').read_bytes())
            self.assertTrue(saved['refresh_done'])
            self.assertEqual(saved['refresh_qids'],[1])

    def test_command_failure_is_checkpointed_and_uses_running_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            job={'commands':[]};path=Path(tmp)
            with patch.object(w.subprocess,'run',return_value=type('R',(),{'returncode':7})()) as run:
                with self.assertRaises(RuntimeError):w.command(job,path,'example.module')
            self.assertEqual(run.call_args.args[0][0],w.sys.executable)
            self.assertEqual(json.loads((path/'job.json').read_bytes())['commands'][0]['exit_code'],7)

    def test_invalidation_excludes_affected_rows_without_rewriting_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);db=root/'local.db'
            with sqlite3.connect(db) as c:
                c.executescript('''
                CREATE TABLE slots(qid INTEGER,identity_status TEXT,stale INTEGER,identity_reason TEXT,
                    local_origin TEXT,local TEXT);
                CREATE TABLE local_results(qid INTEGER,identity_status TEXT,identity_reason TEXT,
                    task TEXT,run_name TEXT,model TEXT,ac_status TEXT);
                INSERT INTO slots VALUES(1,'current',0,'','all_models','Accepted'),
                    (2,'current',0,'','all_models','Accepted'),(1,'unverifiable',1,'missing','all_models','');
                INSERT INTO local_results VALUES(1,'current','','gen','m_local','m','Accepted');
                ''')
            c.close()
            with patch.object(w,'DB',db):w.invalidate([1],root)
            c=sqlite3.connect(db)
            try:
                rows=c.execute('SELECT qid,identity_status,local FROM slots ORDER BY rowid').fetchall()
                self.assertEqual(rows,[(1,'stale','Accepted'),(2,'current','Accepted'),(1,'unverifiable','')])
                self.assertEqual(c.execute('SELECT identity_status,ac_status FROM local_results').fetchone(),('stale','Accepted'))
            finally:c.close()


    def test_diagnostic_failure_case_requires_full_coverage(self):
        # F-002 的函数契约：失败下标只允许在"语料被完整覆盖"时给出。
        # 注意这是**契约级防御**：生产调用路径上 observe 已把覆盖不足写进
        # result_validation_errors，所以负例 1 与负例 3 在线上等价；此测试锁定的是
        # "双重保险"在函数边界上的行为，不代表线上曾出现过该缺陷。
        cases=[{'args':{'x':1}},{'args':{'x':2}}]
        def covered(**kw):return {'result_validation_errors':[],'result':None,**kw}
        # 正常情形：覆盖完整 + WA -> 给出下标对应的输入
        self.assertEqual(w._candidate_failure_case(
            covered(),{'total_testcases':2,'total_correct':1,'ac_status':'Wrong Answer'},cases),
            {'args':{'x':2}})
        # 负向 1：覆盖不完整（例如有 1 条被 drop）-> 不给任何下标
        self.assertIsNone(w._candidate_failure_case(
            covered(),{'total_testcases':1,'total_correct':1,'ac_status':'Wrong Answer'},cases))
        # 负向 2：判定不是 WA（TLE/RE/CE 无法定位单个失败输入）
        for status in ('Time Limit Exceeded','Runtime Error','Compile Error'):
            self.assertIsNone(w._candidate_failure_case(
                covered(),{'total_testcases':2,'total_correct':1,'ac_status':status},cases))
        # 负向 3：结果本身校验失败 -> 不给下标
        self.assertIsNone(w._candidate_failure_case(
            {'result_validation_errors':['supervisor mismatch']},
            {'total_testcases':2,'total_correct':1,'ac_status':'Wrong Answer'},cases))
        # 负向 4：下标越界
        self.assertIsNone(w._candidate_failure_case(
            covered(),{'total_testcases':2,'total_correct':9,'ac_status':'Wrong Answer'},cases))

    @staticmethod
    def _observe(slot,cases,diagnostic=False):
        # 基线（只含原语料）必须 Accepted，否则 repair_wa 会以 baseline_changed 返回；
        # 追加候选后必须 WA，且失败下标落在**新增区间**内，否则搜索会跳过该批。
        n=len(cases)
        return {'identity':{},'result':{'ac_status':'Accepted' if n==1 else 'Wrong Answer',
                                        'total_correct':1 if n==1 else n-1}}

    def _oracle_harness(self,root,status,candidate,publish=False,golden='Accepted',
                        verified_target=False):
        corpus=root/'corpus';(corpus/'2576').mkdir(parents=True)
        (corpus/'2576/cases.json').write_bytes(json.dumps([{'args':{'nums':[2,2]},'expected':0}]).encode())
        slot={'qid':2576,'model':'m','lang':'python3','cand':1,'task':'gen','leetcode':'Wrong Answer'}
        task={'id':'target','slot':slot,'status':'running'}
        # job['tasks'] 里放**同一个** task，这样"未发布"的断言检查的是真实对象，
        # 而不是空列表上的恒真判断。
        job={'tasks':[task],'covered_slots':[slot],'skipped_slots':[]}
        args=SimpleNamespace(job=root/'job',seed=1,samples=1,publish=publish)
        directory=args.job/'target';directory.mkdir(parents=True)
        patches=[patch.object(w,'CORPUS',corpus),
                 patch.object(w,'observe',side_effect=self._observe),
                 patch('local.harness.typespec.parse_python_snippet',return_value=object()),
                 patch.dict('local.gen_testcases.routed_inputs.SUPPORTED',{2576:None}),
                 patch('local.gen_testcases.routed_inputs.generate',return_value=candidate['args']),
                 patch('local.gen_testcases.auto_fuzz.violates_constraints',return_value=None),
                 patch('local.gen_testcases.auto_fuzz.parse_rules',return_value={}),
                 patch('local.gen_testcases.differential.python_outputs',return_value=[candidate['expected']]),
                 patch('local.gen_testcases.validate.golden_one',
                       side_effect=((lambda qid,lang,*a: {'lang':lang,'status_full':golden,'runtime_ms':1})
                                    if isinstance(golden,str) else (lambda qid,lang,*a: {g['lang']:g for g in golden}[lang]))),
                 # verified_target=True 时 gate 的 target 检查会通过（用于"到达发布段"的用例）；
                 # False 时 results 为空，gate 会在 target 检查处抛错（用于"被门禁拦下"的用例）。
                 patch('local.gen_testcases.apply_found.verify_candidate',
                       return_value={'planned':1,'executed':1,'missing':0,'judge_error':0,
                                     'broken':0,'regressed':0,
                                     'results':([{**slot,'outcome':'fixed','identity':{}}]
                                                if verified_target else [])}),
                 patch('local.gen_testcases.shrink.shrink_case',return_value=candidate),
                 patch('local.gen_testcases.scale_expand.validate',return_value=([candidate],['python3'])),
                 patch('local.gen_testcases.small_oracles.evaluate',return_value={'status':status})]
        return task,job,args,directory,patches

    def test_oracle_disagreement_blocks_before_any_publication(self):
        # F-001：只有**意见分歧**才阻断，且阻断发生在任何发布动作之前。
        # 用 publish=True 才具备判别力：若 oracle 门禁失效，代码会走到发布段并调用
        # publish_cases（reviewer R-003/01）。
        candidate={'args':{'nums':[1,2,3,6]},'expected':4}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            # 参考段返回**八个真实语言**的 Accepted，且不 patch gate()：这样若 oracle 门禁
            # 失效，流程会真的走到发布段并调用 publish_cases（reviewer 08）——否则会先被
            # 参考门禁抛错截断，两条"未发布"断言就不执行。
            golden=[{'lang':l,'status_full':'Accepted','runtime_ms':1} for l in LANGS]
            task,job,args,directory,patches=self._oracle_harness(root,'disagrees',candidate,
                                                                publish=True,golden=golden,
                                                                verified_target=True)
            patches.append(patch.object(w,'backup_database'))
            patches.append(patch.object(w,'invalidate'))
            from contextlib import ExitStack
            with ExitStack() as stack:
                for p in patches:stack.enter_context(p)
                publish=stack.enter_context(patch('local.gen_testcases.corpus_io.publish_cases'))
                result=w.repair_wa(task,job,directory,args)
            self.assertEqual(result['status'],'blocked_oracle')
            recorded=json.loads((directory/'independent-oracle.json').read_bytes())
            self.assertEqual(recorded['status'],'disagrees')
            # 绑定的是 candidate.json 的**文件字节**（与 independent-recheck 同口径）
            self.assertEqual(recorded['candidate_sha256'],w.sha((directory/'candidate.json').read_bytes()))
            # oracle 版本也要绑定：历史 q2187 的盲点就是"发布后 oracle 才被扩展"
            self.assertEqual(recorded['oracle_sha256'],
                             w.sha((Path(w.ROOT)/'local/gen_testcases/small_oracles.py').read_bytes()))
            # 真实对象上的"未发布"断言：任务既没进 publishing，也没有调用发布函数
            self.assertEqual(task.get('status'),'running')
            publish.assert_not_called()

    def test_oracle_unsupported_is_recorded_and_not_blocking(self):
        # R-001 回归：unsupported 是**记录**而非拒绝（文档 line 49/83）；TLE 路径本就
        # 不要求独立 oracle。若这里被拦成 blocked_oracle，文档承诺的合法反例就被误杀。
        candidate={'args':{'nums':[1,2,3,6]},'expected':4}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            task,job,args,directory,patches=self._oracle_harness(root,'unsupported',candidate)
            from contextlib import ExitStack
            with ExitStack() as stack:
                for p in patches:stack.enter_context(p)
                # 不再停在 oracle 门禁：继续走到八语言参考门禁，由它拒绝
                with self.assertRaises(ValueError):w.repair_wa(task,job,directory,args)
            # 断言真实产物而不是异常文案（reviewer 07）：gate.json 只在走到参考/非退化段后才写
            self.assertTrue((directory/'gate.json').exists())
            recorded=json.loads((directory/'independent-oracle.json').read_bytes())
            self.assertEqual(recorded['status'],'unsupported')
            # 即使未被独立核验，也要绑定候选字节与 oracle 版本，供发布记录追溯
            self.assertEqual(recorded['candidate_sha256'],w.sha((directory/'candidate.json').read_bytes()))
            self.assertIn('oracle_sha256',recorded)

    def test_cleanup_publication_records_verified_oracle_shape(self):
        # reviewer 09：cleanup 的 publication 顶层也要有 no_independent_answer /
        # independent_oracle（形状与 repair_wa 一致），否则统一扫描的审计脚本会得到 None；
        # 并锁定 candidate_sha256 的可复算公式（reviewer 06：不得绑定含自身的文件）。
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);corpus=root/'corpus';(corpus/'2576').mkdir(parents=True)
            baseline=[{'args':{'nums':[9]},'expected':0},          # 非法（违反自定约束的桩）
                      {'args':{'nums':[2,2]},'expected':0}]        # 合法
            (corpus/'2576/cases.json').write_bytes(json.dumps(baseline).encode())
            (corpus/'2576/meta.json').write_bytes(json.dumps({'source':'x','n_cases':2}).encode())
            inputs=root/'inputs';inputs.mkdir();(inputs/'2576.json').write_bytes(
                json.dumps({'qid':2576,'case':{'args':{'nums':[1,2,3,6]}}}).encode())
            added={'args':{'nums':[1,2,3,6]},'expected':4}
            task={'id':'t','status':'pending','branch':'wa',
                  'slot':{'qid':2576,'model':'m','lang':'python3','cand':1,'task':'gen',
                          'eval_split':'dev','leetcode':'Wrong Answer'}}
            job={'tasks':[task],'covered_slots':[task['slot']],'skipped_slots':[],'cleanups':[]}
            args=SimpleNamespace(job=root/'job',publish=True,candidate_dir=inputs,
                                 cleanup_add_candidates=True,qids='2576')
            args.job.mkdir(parents=True)
            golden=[{'lang':l,'status_full':'Accepted','runtime_ms':1} for l in LANGS]
            with patch.object(w,'CORPUS',corpus),\
                 patch('local.gen_testcases.constraints.check',side_effect=lambda q,c: ['x'] if c['args']=={'nums':[9]} else []),\
                 patch('local.gen_testcases.constraints.unparsed',return_value=[]),\
                 patch('local.gen_testcases.validate.golden_one',side_effect=lambda q,lang,*a: {g['lang']:g for g in golden}[lang]),\
                 patch('local.gen_testcases.apply_found.verify_candidate',return_value={'planned':1,'executed':1,'missing':0,'judge_error':0,'broken':0,'regressed':0,'results':[{**task['slot'],'outcome':'fixed','identity':{}}]}),\
                 patch('local.gen_testcases.differential.python_outputs',return_value=[4]),\
                 patch('local.gen_testcases.small_oracles.evaluate',return_value={'status':'verified'}),\
                 patch('local.gen_testcases.scale_expand.validate',return_value=([added],['python3'])),\
                 patch('local.harness.identity.verification_identity',return_value={}),\
                 patch.object(w,'backup_database'),patch.object(w,'invalidate'),\
                 patch('local.gen_testcases.corpus_io.publish_cases') as publish:
                result=w.cleanup({'qid':2576,'status':'pending'},job,args)
            self.assertEqual(result['status'],'published')
            publish.assert_called_once()
            meta=publish.call_args.args[2]
            pub=meta['publications'][-1]
            self.assertIs(pub['no_independent_answer'],False)
            self.assertEqual(pub['independent_oracle']['status'],'verified')
            self.assertEqual(pub['independent_oracle']['candidate_sha256'],
                             w.sha(json.dumps([added],ensure_ascii=False,indent=2).encode()))
            self.assertIn('oracle_sha256',pub['independent_oracle'])
            self.assertIn('removed_invalid',pub)

    def test_verified_oracle_continues_to_reference_gate(self):
        # 正向对照：oracle=verified 时不再被 oracle 门禁拦下，而是继续走到八语言参考，
        # 由**参考门禁**拒绝。避免只测负向造成"什么都拒绝也算过"的退化通过。
        candidate={'args':{'nums':[1,2,3,6]},'expected':4}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            task,job,args,directory,patches=self._oracle_harness(root,'verified',candidate)
            patches.append(patch('local.gen_testcases.validate.golden_one',
                                 return_value={'lang':'cpp','status_full':'Wrong Answer','runtime_ms':1}))
            from contextlib import ExitStack
            with ExitStack() as stack:
                for p in patches:stack.enter_context(p)
                with self.assertRaises(ValueError):w.repair_wa(task,job,directory,args)
            # 断言真实产物而不是异常文案（reviewer R-005）：gate.json 只在走到参考/非退化段后才写
            self.assertTrue((directory/'gate.json').exists())

    def test_publication_records_absence_of_independent_answer(self):
        # reviewer R-003/02：no_independent_answer 分支此前从未被任何测试执行。
        # publish=True + unsupported + 门禁全过，才能走到 publication 字典。
        candidate={'args':{'nums':[1,2,3,6]},'expected':4}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            task,job,args,directory,patches=self._oracle_harness(root,'unsupported',candidate,publish=True)
            patches.append(patch.object(w,'backup_database'))
            patches.append(patch.object(w,'invalidate'))
            patches.append(patch.object(w,'gate'))
            # observe 的桩返回 identity={}，这里必须返回同一个对象值，否则身份复核会失败
            patches.append(patch('local.harness.identity.verification_identity',
                                 return_value={}))
            patches.append(patch('local.gen_testcases.apply_found.verify_candidate',
                                 return_value={'planned':1,'executed':1,'missing':0,'judge_error':0,
                                               'broken':0,'regressed':0,
                                               'results':[{**task['slot'],'outcome':'fixed','identity':{}}]}))
            from contextlib import ExitStack
            with ExitStack() as stack:
                for p in patches:stack.enter_context(p)
                publish=stack.enter_context(patch('local.gen_testcases.corpus_io.publish_cases'))
                result=w.repair_wa(task,job,directory,args)
            self.assertEqual(result['status'],'published')
            publish.assert_called_once()
            meta=publish.call_args.args[2]
            latest=meta['publications'][-1]
            self.assertIs(latest['no_independent_answer'],True)
            self.assertEqual(latest['independent_oracle']['status'],'unsupported')
            self.assertIn('oracle_sha256',latest['independent_oracle'])
            self.assertIn('candidate_sha256',latest['independent_oracle'])

if __name__=='__main__':
    unittest.main()
