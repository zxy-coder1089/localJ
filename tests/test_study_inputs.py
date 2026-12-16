import unittest

from local.lab.study_inputs import oracle, QIDS, cases_for
from local.lab.probes import select, digest, inputs
from local.judge import load_cases


class IndependentOracleTests(unittest.TestCase):
    def test_hand_reviewed_answers(self):
        examples = [(781, ([1, 1, 2],), 5), (1103, (7, 4), [1, 2, 3, 1]),
                    (1277, ([[1, 1], [1, 1]],), 5), (1287, ([1, 2, 2, 2, 3, 4, 5],), 2),
                    (1323, (9669,), 9969), (1394, ([2, 2, 3, 4],), 2), (1399, (13,), 4),
                    (1493, ([1, 1, 0, 1],), 3), (1493, ([1],), 0),
                    (1695, ([4, 2, 4, 5, 6],), 17), (1702, ('000110',), '111011'),
                    (1793, ([1, 4, 3, 7, 4, 5], 3), 15), (1884, (100,), 14),
                    (1920, ([0, 2, 1, 5, 3, 4],), [0, 1, 2, 4, 5, 3]),
                    (1935, ('hello world', 'ad'), 1), (1963, (']]][[[',), 2),
                    (1969, (3,), 1512), (2073, ([2, 3, 2], 2), 6),
                    (2094, ([2, 1, 3, 0],), [102, 120, 130, 132, 210, 230, 302, 310, 312, 320]),
                    (2138, ('abcdefg', 3, 'x'), ['abc', 'def', 'gxx']),
                    (2225, ([[1, 2], [10, 2], [2, 20]],), [[1, 10], [20]])]
        for qid, positional, expected in examples:
            with self.subTest(qid=qid):
                self.assertEqual(oracle(qid, positional), expected)

    def test_frozen_seed_legal_inputs_and_probe_disjointness(self):
        for qid in QIDS:
            probes, _, _ = select(qid, load_cases(qid), 8)
            cases = cases_for(qid, 20261014, probes)
            self.assertEqual(cases, cases_for(qid, 20261014, probes))
            self.assertFalse({digest(p) for p in probes} & {digest(inputs(c)) for c in cases})
            self.assertGreaterEqual(len(cases), 10)


if __name__ == '__main__':
    unittest.main()
