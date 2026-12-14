# -*- coding: utf-8 -*-
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from PIL import Image

S = Path(__file__).resolve().parents[1] / 'scripts'


def main():
    skill = (Path(__file__).resolve().parents[1] / 'SKILL.md').read_text(encoding='utf-8')
    # Current contract: optional directions, scoped image approval, one sample first.
    assert '一版或三版' in skill and '不机械做三版' in skill
    assert 'visuals_evidence' in skill and 'image-policy' in skill and '全程不生图' in skill
    assert '图片样张和代表页均获确认后才能批量生图' in skill and '1 张最高风险页面' in skill
    assert 'brief.md' in skill and 'design-entry.json' in skill
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # A default invocation must not overwrite existing work with presets.
        out = root/'directions'; out.mkdir(); sentinel=out/'a'; sentinel.mkdir()
        (sentinel/'01.html').write_text('keep authored work')
        result = subprocess.run([sys.executable,str(S/'design_directions.py'),'--out',str(out),'--no-render'],capture_output=True)
        assert result.returncode != 0
        assert (sentinel/'01.html').read_text()=='keep authored work'
        for key in 'abc':
            folder=out/key;folder.mkdir(exist_ok=True)
            for filename in ('01.html','02.html'):(folder/filename).write_text('<div class="stage">authored %s %s</div>'%(key,filename))
            (folder/'direction.json').write_text(json.dumps({'name':'authored '+key,'preset':'custom','pages':['01.html','02.html']}))
        files=list(out.rglob('*.html')); before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        result=subprocess.run([sys.executable,str(S/'design_directions.py'),'--out',str(out),'--authored',str(out)],capture_output=True)
        assert result.returncode==0,result.stderr
        assert before=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        manifest=json.loads((out/'authored-manifest.json').read_text())
        assert manifest['status']=='observation-required'
        assert not (root/'direction-approved.md').exists()
        result=subprocess.run([sys.executable,str(S/'design_directions.py'),'--out',str(out),'--approve','a'],capture_output=True)
        assert result.returncode!=0
        assert not (root/'direction-approved.md').exists()
        # Visual board preserves full source, no rating is manufactured.
        candidate=root/'candidate.png';reference=root/'reference.png'
        Image.new('RGB',(1600,900),'#cc4400').save(candidate)
        Image.new('RGB',(800,1000),'#0088aa').save(reference)
        result=subprocess.run([sys.executable,str(S/'review_board.py'),'--candidate',str(candidate),'--reference',str(reference),'--out',str(root/'board')],capture_output=True)
        assert result.returncode==0,result.stderr
        data=json.loads((root/'board/board.json').read_text())
        assert data['quality_score'] is None and data['status']=='observation-required'
        assert data['panels'][0]['size']==[800,1000]
        assert data['panels'][1]['sha256']==hashlib.sha256(candidate.read_bytes()).hexdigest()
        image=Image.open(root/'board/board.png');assert image.size==(1600,1012)
    print('PASS: default preset generation blocked without mutation; authored files preserved; no silent approval; review board preserves source and reports no aesthetic score.')


if __name__=='__main__':main()
