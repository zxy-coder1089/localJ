"""Deterministic structural adapters: shapes it understands, and honest refusals."""
import unittest

from local.lab import native_structural as ns


class SignatureTest(unittest.TestCase):
    def test_linked_list_signature(self):
        name, params, returns = ns.python_signature(2)
        self.assertEqual(name, 'addTwoNumbers')
        self.assertEqual([p[0] for p in params], ['l1', 'l2'])
        self.assertEqual(returns, 'Optional[ListNode]')

    def test_tree_signature(self):
        name, params, returns = ns.python_signature(94)
        self.assertEqual(name, 'inorderTraversal')
        self.assertEqual(params[0][1], 'Optional[TreeNode]')
        self.assertEqual(returns, 'List[int]')


class CppBridgeTest(unittest.TestCase):
    def _descriptor(self, qid, names):
        return {'qid': qid, 'official': [{'args': {n: 0 for n in names}, 'expected': 0}]}

    def test_linked_list_bridge_builds_and_encodes_nodes(self):
        bridge = ns.cpp_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIsNotNone(bridge)
        self.assertIn('struct ListNode', bridge['prefix'])
        self.assertIn('mci_decode_list', bridge['suffix'])
        self.assertIn('Solution().addTwoNumbers(_arg0,_arg1)', bridge['suffix'])
        self.assertIn('return mci_encode_list(_result)', bridge['suffix'])

    def test_tree_bridge_decodes_tree_and_returns_list(self):
        bridge = ns.cpp_bridge(94, self._descriptor(94, ['root']))
        self.assertIn('mci_decode_tree(data["root"])', bridge['suffix'])
        self.assertIn('vector<int> _result', bridge['suffix'])

    def test_unknown_shape_is_refused_not_guessed(self):
        # A shape this module cannot serialise must return None so the caller keeps
        # whatever behaviour it had, instead of running a wrong adapter.
        descriptor = {'qid': 999999, 'official': []}
        self.assertIsNone(ns.cpp_bridge(999999, descriptor))

    def test_case_keys_must_match_the_signature(self):
        descriptor = {'qid': 2, 'official': [{'args': {'other': 1}, 'expected': 0}]}
        self.assertIsNone(ns.cpp_bridge(2, descriptor))

    def test_type_mapping_refuses_unsupported_types(self):
        self.assertIsNone(ns._cpp_type('Optional[Node]'))
        self.assertIsNone(ns._cpp_type('List[List[int]]'))
        # string vs char cannot be decided from the annotation alone.
        self.assertIsNone(ns._cpp_type('List[str]'))
        self.assertEqual(ns._cpp_type('Optional[ListNode]'), 'ListNode*')
        self.assertEqual(ns._cpp_type('List[int]'), 'vector<int>')


class JavaBridgeTest(unittest.TestCase):
    def _descriptor(self, qid, names):
        return {'qid': qid, 'official': [{'args': {n: 0 for n in names}, 'expected': 0}]}

    def test_linked_list_bridge_uses_the_documented_entry(self):
        bridge = ns.java_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIsNotNone(bridge)
        self.assertIn('class MciAdapter', bridge['suffix'])
        self.assertIn('public Object solve(Map<String,Object> data)', bridge['suffix'])
        self.assertIn('MciCodec.list(data.get("l1"))', bridge['suffix'])
        self.assertIn('new Solution().addTwoNumbers(_arg0,_arg1)', bridge['suffix'])

    def test_tree_bridge_returns_integer_list(self):
        bridge = ns.java_bridge(94, self._descriptor(94, ['root']))
        self.assertIn('MciCodec.tree(data.get("root"))', bridge['suffix'])
        self.assertIn('List<Integer> _result', bridge['suffix'])
        self.assertIn('MciCodec.encodeInts(_result)', bridge['suffix'])

    def test_unknown_shape_is_refused(self):
        self.assertIsNone(ns.java_bridge(999999, {'qid': 999999, 'official': []}))
        self.assertIsNone(ns._java_type('Optional[Node]'))
        self.assertIsNone(ns._java_type('List[str]'))


class GoBridgeTest(unittest.TestCase):
    def _descriptor(self, qid, names):
        return {'qid': qid, 'official': [{'args': {n: 0 for n in names}, 'expected': 0}]}

    def test_linked_list_bridge_calls_package_level_func(self):
        bridge = ns.golang_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIsNotNone(bridge)
        self.assertIn('type ListNode struct', bridge['prefix'])
        self.assertIn('func mci_adapter_solve(data map[string]interface{}) interface{}', bridge['suffix'])
        self.assertIn('addTwoNumbers(_arg0, _arg1)', bridge['suffix'])
        self.assertIn('mciEncodeList(_result)', bridge['suffix'])

    def test_tree_bridge_returns_int_slice(self):
        bridge = ns.golang_bridge(94, self._descriptor(94, ['root']))
        self.assertIn('var _result []int = inorderTraversal(_arg0)', bridge['suffix'])
        self.assertIn('mciEncodeInts(_result)', bridge['suffix'])

    def test_unknown_shape_is_refused(self):
        self.assertIsNone(ns.golang_bridge(999999, {'qid': 999999, 'official': []}))
        self.assertIsNone(ns._go_type('Optional[Node]'))


class CsharpBridgeTest(unittest.TestCase):
    def _descriptor(self, qid, names):
        return {'qid': qid, 'official': [{'args': {n: 0 for n in names}, 'expected': 0}]}

    def test_node_types_are_public(self):
        # A public Solution exposing an internal node type fails CS0050/CS0051.
        # This assertion pins the fix: the whole csharp path depends on it.
        bridge = ns.csharp_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIn('public class ListNode', bridge['prefix'])
        self.assertIn('public class TreeNode', bridge['prefix'])

    def test_adapter_uses_documented_entry_and_pascal_case(self):
        bridge = ns.csharp_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIn('class MciAdapter', bridge['suffix'])
        self.assertIn('public object Solve(System.Text.Json.JsonElement data)', bridge['suffix'])
        self.assertIn('new Solution().AddTwoNumbers(_arg0,_arg1)', bridge['suffix'])
        self.assertIn('MciCodec.EncodeList(_result)', bridge['suffix'])

    def test_tree_bridge_encodes_int_list(self):
        bridge = ns.csharp_bridge(94, self._descriptor(94, ['root']))
        self.assertIn('MciCodec.DecodeTree(data.GetProperty("root"))', bridge['suffix'])
        self.assertIn('System.Collections.Generic.List<int> _result', bridge['suffix'])

    def test_unknown_shape_is_refused(self):
        self.assertIsNone(ns.csharp_bridge(999999, {'qid': 999999, 'official': []}))


class CBridgeTest(unittest.TestCase):
    def _descriptor(self, qid, names):
        return {'qid': qid, 'official': [{'args': {n: 0 for n in names}, 'expected': 0}]}

    def test_node_structs_are_defined_by_the_bridge(self):
        # C references use struct ListNode without defining it.
        bridge = ns.c_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIn('struct ListNode{int val;struct ListNode*next;}', bridge['prefix'])
        self.assertIn('struct TreeNode{int val;', bridge['prefix'])

    def test_decoders_do_not_use_mci_truth(self):
        # mci_truth aborts unless the value is a boolean; a JSON null in a tree
        # array made the whole run fail until this was replaced by a type check.
        bridge = ns.c_bridge(2, self._descriptor(2, ['l1', 'l2']))
        # a call, not the word: the explanation comment is allowed to name it
        self.assertNotIn('mci_truth(', bridge['prefix'])
        self.assertIn('item->type!=0', bridge['prefix'])

    def test_linked_list_adapter(self):
        bridge = ns.c_bridge(2, self._descriptor(2, ['l1', 'l2']))
        self.assertIn('Mci* mci_adapter_solve(Mci* data)', bridge['suffix'])
        self.assertIn('addTwoNumbers(_arg0, _arg1)', bridge['suffix'])
        self.assertIn('mci_encode_list(_result)', bridge['suffix'])

    def test_int_list_return_uses_out_parameter(self):
        bridge = ns.c_bridge(94, self._descriptor(94, ['root']))
        self.assertIn('int _retSize=0;', bridge['suffix'])
        self.assertIn('inorderTraversal(_arg0, &_retSize)', bridge['suffix'])
        self.assertIn('mci_encode_ints(_result, _retSize)', bridge['suffix'])

    def test_unknown_shape_is_refused(self):
        self.assertIsNone(ns.c_bridge(999999, {'qid': 999999, 'official': []}))


if __name__ == '__main__':
    unittest.main()
