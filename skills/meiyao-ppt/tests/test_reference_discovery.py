# coding: utf-8
"""Exercise mapper discovery through its public CLI entry point."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import reference_map


class StudyDiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.indexes = []
        for batch in ['old', 'new']:
            index = self.root / 'references/studies' / batch / 'index.json'
            index.parent.mkdir(parents=True)
            pages = []
            for scope in ['slide', 'atlas', 'asset']:
                pages.append(dict(id=batch+'-'+scope, source_id=batch,
                    crop='image.png', analysis_scope=scope, name='comparison',
                    page_types=['compare'], relations=['comparison'],
                    image_roles=['evidence'], layout='aligned rows',
                    transfer='same fields', avoid_when='different units'))
            index.write_text(json.dumps(dict(sources=[dict(id=batch,
                file='source.png', family=batch)], pages=pages)))
            self.indexes.append(index)
        self.plan = self.root / 'plan.json'
        self.plan.write_text(json.dumps({'pages':[{'no':1, 'layout':'compare',
            'relation':'comparison', 'title':'comparison'}]}))
        self.patterns = self.root / 'patterns.json'
        self.patterns.write_text('[]')
        self.out = self.root / 'map.md'

    def run_cli(self, extra=()):
        # Both values are bound at module import; never mix the real library into fixtures.
        with patch.multiple(reference_map, SKILL=self.root, ASSETS=self.root / 'assets'):
            with contextlib.redirect_stdout(io.StringIO()):
                result = reference_map.main([str(self.plan), '--out', str(self.out),
                    '--patterns', str(self.patterns), '--top', '20', *extra])
        self.assertEqual(result, 0)
        return json.loads(self.out.with_suffix('.json').read_text())

    def test_default_discovers_both_batches_and_excludes_non_slides(self):
        result = self.run_cli()
        self.assertEqual(set(result['study_indexes']), set(map(str, self.indexes)))
        self.assertTrue({'old-slide', 'new-slide'}.issubset(
            {r['study_id'] for r in result['pages'][0]['refs']}))

    def test_explicit_indexes_replace_discovery(self):
        result = self.run_cli(['--studies', str(self.indexes[0])])
        self.assertEqual(result['study_indexes'], [str(self.indexes[0])])
        self.assertEqual([r['study_id'] for r in result['pages'][0]['refs']], ['old-slide'])

    def test_default_uses_portable_bundled_index(self):
        index = self.root / 'assets/reference-library/_refs/references.json'
        image = index.parent.parent / '表格排版' / 'sample.png'
        image.parent.mkdir(parents=True)
        image.touch()
        index.parent.mkdir()
        index.write_text(json.dumps({'path_base': 'skill', 'assets': [{
            'path': image.relative_to(self.root).as_posix(),
            'relative': '表格排版/sample.png',
            'kind': 'image',
            'layout': ['compare'],
            'relation': ['comparison'],
            'keywords': [],
        }]}))
        result = self.run_cli()
        self.assertEqual(result['index'], str(index))
        self.assertIn(str(image), [r['path'] for r in result['pages'][0]['refs']])

    def test_page_mapper_excludes_whole_deck_references(self):
        index = self.root / 'external.json'
        index.write_text(json.dumps({'assets': [
            dict(relative='deck.png', kind='image', layout=['deck'],
                 relation=['comparison'], keywords=['comparison']),
            dict(relative='comparison.png', kind='image', layout=['compare'],
                 relation=['comparison'], keywords=[]),
        ]}))
        result = self.run_cli(['--no-studies', '--index', str(index)])
        self.assertEqual([r['path'] for r in result['pages'][0]['refs']], ['comparison.png'])

    def test_opt_out_preserves_external_index(self):
        external = self.root / 'external.json'
        external.write_text(json.dumps({'assets':[dict(relative='custom.png',
            kind='image', layout=['compare'], relation=['comparison'], keywords=[])]}))
        result = self.run_cli(['--no-studies', '--index', str(external)])
        self.assertEqual(result['study_indexes'], [])
        self.assertEqual([r['path'] for r in result['pages'][0]['refs']], ['custom.png'])


if __name__ == '__main__':
    unittest.main()
