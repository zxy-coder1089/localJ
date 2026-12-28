import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import matrix_store as store
import worker

class MatrixQueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for module,name,path in ((store,'HERE',root),(store,'BASE',root),(worker,'BASE',root)):
            patch=mock.patch.object(module,name,path)
            patch.start()
            self.addCleanup(patch.stop)
        store.save(root/'matrix-ids.json',[40,47,120,134,624])
        (root/'heartbeat').touch()

    def test_read_is_passive_and_only_allowed_problems_can_run(self):
        self.assertEqual(store.query('read',47)['status'],'idle')
        self.assertIn('error',store.query('replay',99999))
        self.assertFalse(store.read_state())

    def test_double_clicks_and_concurrent_requests(self):
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            states=list(pool.map(lambda _:store.query('compute',134),range(24)))
        self.assertTrue(all(x['status']=='queued' for x in states))
        self.assertEqual(store.query('list',0)['active'],[134])
        worker.update(134,status='running',done=120,total=500)
        self.assertEqual(store.query('replay',134)['completed'],120)
        self.assertEqual(store.query('compute',47)['ahead'],1)
        for q in [120,624]:store.query('compute',q)
        self.assertIn('error',store.query('compute',40))

    def test_previous_result_survives_replay_validation_failure(self):
        old={'qid':40,'prior':True}
        store.save(store.result(40),old)
        self.assertEqual(store.query('compute',40)['status'],'done')
        self.assertEqual(store.query('replay',40)['data'],old)
        broken=store.BASE/'unverified.json'
        store.save(broken,dict(batch=store.BATCH,qid=134,cases=5,method='code-mue-v1-spec-normalized'))
        with self.assertRaises(ValueError):worker.publish(40,broken)
        worker.failed(40,'bad')
        self.assertEqual(store.query('read',40)['data'],old)
        self.assertEqual(store.query('read',40)['status'],'failed')
        self.assertIn('error',store.query('replay',40))

    def test_completed_replay_updates_progress_and_data(self):
        store.query('compute',47)
        d={'qid':47}
        fresh=store.BASE/'new.json'
        store.save(fresh,d)
        with mock.patch.object(worker,'validate',return_value=500):
            worker.publish(47,fresh)
        self.assertEqual(store.query('list',0)['ready'],[47])
        status=store.query('read',47)
        self.assertEqual(status['completed'],500)
        self.assertEqual(status['data'],d)
        self.assertEqual(status['active'],[])

    def test_bulk_restart_is_bounded(self):
        store.save(store.BASE/'jobs.json',{'47':dict(status='running',bulk=True,done=10)})
        for i in range(2):
            worker.retry_or_fail(47,'retry')
            j=store.read_state()['47']
            self.assertEqual((j['status'],j['retries'],j['done']), ('queued',i+1,0))
        worker.retry_or_fail(47,'stop')
        self.assertEqual(store.query('read',47)['status'],'failed')

    def test_offline_worker(self):
        (store.BASE/'heartbeat').unlink()
        self.assertIn('error',store.query('compute',134))
        self.assertFalse(store.read_state())

if __name__ == '__main__':
    unittest.main()
