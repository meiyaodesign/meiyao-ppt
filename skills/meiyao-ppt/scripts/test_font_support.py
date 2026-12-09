import tempfile
from pathlib import Path
import unittest
import zipfile
from font_support import pptx_fonts, scan_fonts, matching_faces


class FontsTest(unittest.TestCase):
    def test_theme_is_resolved_per_master(self):
        a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        rel = 'http://schemas.openxmlformats.org/package/2006/relationships'
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'two-themes.pptx'
            with zipfile.ZipFile(p, 'w') as z:
                for n, name in [(1, 'Face One'), (2, 'Face Two')]:
                    z.writestr('ppt/theme/theme%d.xml' % n,
                               '<a:theme xmlns:a="%s"><a:fontScheme><a:majorFont><a:latin typeface="Latin"/><a:ea typeface="%s"/></a:majorFont></a:fontScheme></a:theme>' % (a, name))
                    z.writestr('ppt/slides/slide%d.xml' % n,
                               '<a:r xmlns:a="%s"><a:rPr><a:ea typeface="+mj-ea"/></a:rPr><a:t>中文</a:t></a:r>' % a)
                    z.writestr('ppt/slides/_rels/slide%d.xml.rels' % n,
                               '<Relationships xmlns="%s"><Relationship Type="x/theme" Target="../theme/theme%d.xml" Id="rId1"/></Relationships>' % (rel, n))
            self.assertEqual(pptx_fonts(p), ['Face One', 'Face Two'])

    def test_collection_survives_bad_localized_name(self):
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.ttLib import TTCollection
        from fontTools.ttLib.tables._n_a_m_e import NameRecord
        def make(name):
            builder = FontBuilder(1000, isTTF=True)
            builder.setupGlyphOrder(['.notdef', 'A'])
            builder.setupCharacterMap({65: 'A'})
            builder.setupGlyf({g: TTGlyphPen(None).glyph() for g in ['.notdef', 'A']})
            builder.setupHorizontalMetrics({g: (500, 0) for g in ['.notdef', 'A']})
            builder.setupHorizontalHeader(ascent=800, descent=-200)
            builder.setupNameTable({'familyName': name, 'styleName': 'Regular', 'fullName': name, 'psName': name.replace(' ', '')})
            builder.setupOS2()
            builder.setupPost()
            return builder.font
        with tempfile.TemporaryDirectory() as d:
            c = TTCollection()
            c.fonts = [make('First Face'), make('Second Face')]
            bad = NameRecord()
            bad.nameID, bad.platformID, bad.platEncID, bad.langID = 4, 2, 0, 0
            bad.string = b'\xff\xfe'
            c.fonts[0]['name'].names.append(bad)
            c.save(Path(d) / 'faces.ttc')
            rows = scan_fonts([d])
            self.assertEqual(len(rows), 2)
            self.assertEqual(matching_faces('Second Face', rows)[0]['index'], 1)
            self.assertFalse(matching_faces('Regular', rows))


if __name__ == '__main__':
    unittest.main()
