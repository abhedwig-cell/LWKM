import unittest
import numpy as np
import production_v04 as v
class TestV04(unittest.TestCase):
 def test_candidate_not_strict(self):
  x={'comparisons':{'mapped':{'complete_decades':360,'relative_abs_error':.000389,'over_1mm':94716}},'conflicts':0,'historical_mapping_errors':[]}
  self.assertTrue(v.candidate_gate(x));self.assertFalse(v.m.gate(x['comparisons']['mapped'],360,True,0));x['conflicts']=1;self.assertFalse(v.candidate_gate(x))
 def test_population(self):
  a=np.array([.01,-.02]);b=np.array([.1,.2]);w=np.array([100.,200.]);s=v.group_report(a,b,w);self.assertAlmostEqual(s['weighted_abs_sum'],5.);self.assertAlmostEqual(s['weighted_sum'],-3.)
if __name__=='__main__':unittest.main()
