"""Reviewed native references cannot use model repair or incomplete evidence."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from local.lab import mysql_packages as gates,problem_packages as packages,portable_judging as judging


class NativeReferenceTests(unittest.TestCase):
    def inputs(self):
        descriptor={'official':[{'args':{'x':1},'expected':1}],'comparison':{'mode':'table'}}
        package={'cases':descriptor['official']+[{'args':{'x':2},'expected':2}],'comparison':descriptor['comparison']}
        return descriptor,package

    def complete(self,count):
        return {'state':'SUCCESS','ac_status':'Accepted','total_testcases':count,'total_correct':count}

    def test_reviewed_reference_keeps_complete_public_and_full_evidence_without_model_calls(self):
        descriptor,package=self.inputs()
        with (tempfile.TemporaryDirectory() as folder,patch.object(gates,'binding',return_value={'reference_contract':{'collation':'utf8mb4_0900_bin'}}),
              patch.object(packages,'_oracle') as model,patch.object(judging,'execute',side_effect=[self.complete(1),self.complete(2)])):
            record=gates.prepare(1484,descriptor,package,{},directory=folder)
            model.assert_not_called();self.assertEqual(record['oracle']['origin'],'reviewed_native_reference')
            self.assertTrue((Path(folder)/'1484.json').exists())
            self.assertEqual(record['verdict']['total_correct'],2)

    def test_failed_or_partial_full_gate_is_not_published(self):
        descriptor,package=self.inputs()
        for verdict in ({**self.complete(2),'total_correct':1},{**self.complete(1)},
                        {**self.complete(2),'state':'ERROR'},{**self.complete(2),'ac_status':'Time Limit Exceeded'}):
            with (self.subTest(verdict=verdict),tempfile.TemporaryDirectory() as folder,
                  patch.object(gates,'binding',return_value={}),patch.object(packages,'_oracle') as model,
                  patch.object(judging,'execute',side_effect=[self.complete(1),verdict])):
                with self.assertRaises(ValueError):gates.prepare(1484,descriptor,package,{},directory=folder)
                self.assertFalse((Path(folder)/'1484.json').exists());model.assert_not_called()

    def test_failed_public_gate_cannot_be_automatically_repaired(self):
        descriptor,package=self.inputs()
        with (tempfile.TemporaryDirectory() as folder,patch.object(gates,'binding',return_value={}),
              patch.object(packages,'_oracle') as model,patch.object(judging,'execute',return_value={**self.complete(1),'total_correct':0})):
            with self.assertRaisesRegex(ValueError,'禁止模型自动修补'):gates.prepare(1484,descriptor,package,{},directory=folder)
            self.assertFalse((Path(folder)/'1484.json').exists());model.assert_not_called()


if __name__=='__main__':unittest.main()
