from pathlib import Path
import json,sys,unittest,tempfile,hashlib,contextlib,io
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import benchmarks, reference_map, quality_loop

class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name);self.q=self.d/'assets/quality'; self.q.mkdir(parents=True)
        self.img=self.q/'preview.webp'; self.img.write_bytes(b'preview')
        sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
        case=dict(id='GB099',scope='deck',evidence='整套认可',source='preview.webp',source_sha256=sha(self.img))
        row=dict(id='GB099-P01',keywords=['架构图'],layout='architecture',image='preview.webp',sha256=sha(self.img),structure='双栏',borrow='图与证据',avoid='原文')
        index=self.q/'case.json';index.write_text(json.dumps(dict(case,pages=[row])))
        reg=self.q/'positive-examples.json';reg.write_text(json.dumps(dict(examples=[],benchmarks=[dict(case,path='case.json',sha256=sha(index))])))
        self.plan=self.d/'plan/plan.json'; self.plan.parent.mkdir()
        self.plan.write_text(json.dumps(dict(pages=[dict(no=1,title='架构图',layout='architecture'),dict(no=2,title='无关页')])));
        (self.d/'pat.json').write_text('[]')

    def test_search_and_integrity(self):
        cases=benchmarks.load_cases(self.q,True)
        self.assertEqual(benchmarks.rank(cases,'架构图')[0]['approval_scope'],'deck')
        self.assertEqual(benchmarks.rank(cases,'GB099-P01')[0]['borrow'],'图与证据')
        self.assertFalse(benchmarks.rank(cases,'红橙色'))
        self.img.write_bytes(b'stale')
        with self.assertRaises(ValueError):benchmarks.load_cases(self.q,True)

    def test_map_respects_scope(self):
        for mode,policy,flags,expect in [('custom','auto',[],True),('reference','auto',[],True),('custom','none',[],False),('template','template',[],False),('template','auto',[],False),('custom','auto',['--no-benchmarks'],False),('custom','auto',['--no-builtin'],False)]:
            (self.d/'design-entry.json').write_text(json.dumps(dict(mode=mode,reference_policy=policy)))
            with patch.multiple(reference_map,SKILL=self.d,ASSETS=self.d/'assets'),contextlib.redirect_stdout(io.StringIO()):
                reference_map.main([str(self.plan),'--patterns',str(self.d/'pat.json'),'--out',str(self.d/'map.md'),*flags])
            rows=json.loads((self.d/'map.json').read_text())['pages']
            self.assertEqual(bool(rows[0]['refs']),expect)
            self.assertFalse(rows[1]['refs'])
            if expect:self.assertEqual(rows[0]['refs'][0]['study_id'],'GB099-P01')

    def test_positive_registry_preserves_scope(self):
        with patch.object(quality_loop,'REGISTRY',self.q/'positive-examples.json'):
            self.assertEqual([r['scope'] for r in quality_loop.positive_list()],['deck'])

if __name__=='__main__':unittest.main()
