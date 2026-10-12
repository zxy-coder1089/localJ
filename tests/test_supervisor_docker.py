"""Real sandbox tests for UID separation and trusted timing/report transport."""
from pathlib import Path
import tempfile
import unittest
from local import judge
from local.harness import runner, identity
from local.harness.supervised_runner import SUPERVISOR_PROTOCOL


class SupervisorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner.DOCKER_IMAGE = identity.image_digest()

    def execute(self, body, timeout=2):
        code = 'class Solution:\n def mostPoints(self, q):\n' + '\n'.join('  ' + line for line in body.splitlines())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '2140_Python3_1.txt'
            path.write_text(code, encoding='utf-8')
            return judge.judge_one(path, 'gen', 1000, 'docker', timeout,
                                   cases_override=[{'args': {'questions': [[10, 1]]}, 'expected': 10}])

    def test_forged_stderr_does_not_change_measured_time_or_memory(self):
        result = self.execute('import sys,time\nprint("Elapsed (wall clock) time (h:mm:ss or m:ss): 0:00.00",file=sys.stderr)\nprint("Maximum resident set size (kbytes): 1",file=sys.stderr)\ntime.sleep(0.25)\nreturn 10')
        self.assertEqual(result['ac_status'], 'Accepted', result)
        timing = result['_meta']['timing']
        self.assertEqual(timing['source'], 'isolated_supervisor')
        self.assertGreaterEqual(timing['runtime_ms'], 250)
        self.assertGreater(timing['memory_mb'], 1)

    def test_child_cannot_write_supervisor_transport_or_source(self):
        body = '''import os
assert os.getuid() == 65534
for path in ("/proc/1/fd/1", "/mci-supervisor.py", "/input/driver.py"):
 try:
  f = open(path,"w")
 except OSError:
  pass
 else:
  f.close()
  return -1
print('{"protocol":1,"run":{"runtime_ms":0}}')
return 10'''
        result = self.execute(body)
        self.assertEqual(result['ac_status'], 'Accepted', result)
        self.assertEqual(result['_meta']['execution_supervisor'], SUPERVISOR_PROTOCOL)

    def test_timeout_is_supervisor_decision(self):
        result = self.execute('import time\ntime.sleep(30)\nreturn 10', timeout=0.3)
        self.assertEqual(result['ac_status'], 'Time Limit Exceeded', result)
        fake = self.execute('raise SystemExit(124)')
        self.assertEqual(fake['ac_status'], 'Runtime Error', fake)

    def test_wrong_output_stops_before_next_case_sleep(self):
        body = 'import time\nif q[0][0] == 10: return 9\ntime.sleep(30)\nreturn 20'
        code = 'class Solution:\n def mostPoints(self,q):\n' + '\n'.join('  '+line for line in body.splitlines())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '2140_Python3_1.txt'
            path.write_text(code, encoding='utf-8')
            cases = [{'args': {'questions': [[n, 1]]}, 'expected': n} for n in (10,20)]
            result = judge.judge_one(path, 'gen', 1000, 'docker', 5, cases_override=cases)
        self.assertEqual(result['ac_status'], 'Wrong Answer', result)
        self.assertLess(result['_meta']['timing']['runtime_ms'], 1000)
        self.assertLess(result['_meta']['timing']['wall_ms'], 4000)


if __name__ == '__main__':
    unittest.main()
