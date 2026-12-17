# -*- coding: utf-8 -*-
"""JavaScript dependency policy: lodash _ subset + LeetCode priority-queue classes."""
import subprocess, shutil, textwrap, unittest

from local.harness.output_javascript import helpers


class JsDependencyShimTests(unittest.TestCase):
    def test_injected_only_when_used(self):
        self.assertIn('const _ =', helpers('function f(a) { return _.sum(a); }'))
        self.assertIn('class MinPriorityQueue', helpers('let q = new MinPriorityQueue();'))
        self.assertNotIn('const _ =', helpers('function f(a) { return a.length; }'))
        self.assertNotIn('class MinPriorityQueue', helpers('let q = {size(){return 1}};'))
        # user-defined symbols win; do not create a duplicate declaration
        self.assertNotIn('const _ =', helpers('const _ = {sum:()=>0}; function f(a){return _.sum(a);}'))

    def test_shims_work_in_node(self):
        if not shutil.which('node'):
            self.skipTest('node not installed')
        code = textwrap.dedent(r'''
            const a = _.sum([1,2,3]);
            const b = _.countBy("aab");
            const c = _.isEqual([1,[2]], [1,[2]]);
            const q = new MinPriorityQueue(); q.enqueue(3); q.enqueue(1); q.enqueue(2);
            const mn = q.dequeue().element;
            const h = new MaxPriorityQueue(); h.push(5); h.push(7);
            const mx = h.pop() + 1;
            const pq = new PriorityQueue((x, y) => x - y); pq.enqueue(4); pq.enqueue(2);
            console.log(JSON.stringify([a, b, c, mn, mx, pq.dequeue()]));
            ''')
        out = subprocess.run(['node', '-e', helpers(code) + '\n' + code], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr[:500])
        self.assertEqual(out.stdout.strip(), '[6,{"a":2,"b":1},true,1,8,2]')

    def test_pq_matches_expected_tie_style(self):
        # dequeue() keeps .element/.priority while coercing to the element value
        # (2163/3362 do arithmetic on the returned value).
        if not shutil.which('node'):
            self.skipTest('node not installed')
        code = 'const q = new MaxPriorityQueue(); q.enqueue(5, 1); q.enqueue(3, 9); const a = q.dequeue(); console.log(String(a.element), String(a.priority), Number(a));'
        out = subprocess.run(['node', '-e', helpers(code) + '\n' + code], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr[:500])
        self.assertEqual(out.stdout.strip(), '3 9 3')


if __name__ == '__main__':
    unittest.main()