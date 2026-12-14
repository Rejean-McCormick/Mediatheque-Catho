import unittest, collections
from build_lexicon import *
class Tests(unittest.TestCase):
 def test_normalization(self):
  self.assertEqual(key('Jūstitia Æterna'), 'iustitia aeterna')
  self.assertEqual(key('Vulgata'), 'uulgata')
 def test_marker(self):
  s='s . ParamX.Sg => ResLat.Nom => katholikmarker000001\ns . ParamX.Sg => ResLat.Nom => veritas\ns . ParamX.Sg => ResLat.Acc => veritatem\ns . ParamX.Sg => ResLat.Gen => Predef.nonExist\ns . ParamX.Sg => ResLat.Nom => katholikmarker000002\ns . ParamX.Sg => ResLat.Acc => katholikmarker000002\ns . libere\ns . ParamX.Sg => ResLat.Nom => katholikmarker000003\n'
  tables,errors=parse_table(s,[1,2]);self.assertEqual([v for _,v in tables[1]],['veritas','veritatem']);self.assertEqual([v for _,v in tables[2]],['libere']);self.assertFalse(errors)
 def test_missing_marker(self):
  with self.assertRaises(RuntimeError):parse_table('s . X => katholikmarker000001\ns . X => veritas',[1])
 def test_invalid_form(self):
  for x in ['Predef.nonExist','[]','123','@abc','θεός']:self.assertFalse(valid_form(x))
 def test_bank_scope(self):
  r=read_csv(HERE/'seeds.csv');p=read_csv(HERE/'phrases.csv')
  self.assertEqual({x['theme_id'] for x in r if x['theme_id']},{f'T{d:02d}.{i:02d}' for d in range(1,17) for i in range(1,9)})
  self.assertEqual(len({x['notion_id'] for x in r+p if x['notion_id']}),27)
  self.assertEqual(len({x['lemma'] for x in r}),760)
  for x in r:
   if x['gf_expression']:self.assertRegex(x['gf_expression'],EXPR)
 def test_no_wrong_fides(self):
  r=read_csv(HERE/'seeds.csv');self.assertEqual({x['gf_expression'] for x in r if x['lemma']=='fides'},{'mkN "fides" "fidei" feminine'})
 def test_immaculate(self):
  r=read_csv(HERE/'phrases.csv');self.assertTrue(all('conceptio' in x['expression'] for x in r if x['notion_id']=='immaculate-conception'))
if __name__=='__main__':unittest.main()
