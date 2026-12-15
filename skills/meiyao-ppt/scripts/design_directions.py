# -*- coding: utf-8 -*-
"""Build three real design directions, two representative pages each.

A direction is not a colour preset: it pairs a visual language (palette, type,
material) with a composition bias and a reason to exist. The gate is:

    content plan -> 3 directions (2 pages each) -> user picks one
                 -> lock style.md / tone.txt -> 3 composition demos -> build

Usage:
    python3 design_directions.py --draft --plan plan/plan.json --out directions
    python3 design_directions.py --draft --out directions --title "全域感知平台"
    python3 design_directions.py --out directions --approve a --note "用户说：A 稳，就用 A" \
        --image-choice generate --image-pages "all" --image-note "深蓝科技；用户指定工具"

With --plan the two pages come from render_plan --only (real content).
Without a plan they come from apply_style (cover + complex starter).
"""
import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)

TONE = {'l1': 'light', 'l2': 'light', 'l3': 'light', 'l4': 'light',
        'l5': 'light', 'l6': 'light',
        'd1': 'dark', 'd2': 'dark', 'd3': 'dark', 'd4': 'dark'}

DEFAULT_CONCEPT = {
    'l1': ('稳健演示', '亮蓝玻璃 + 清晰栅格，先让人相信，再让人记住',
           '左文右图 / 顶部品牌条 / 中等密度', '玻璃卡片、发光边缘、3D 主视觉'),
    'l2': ('编辑部', '纸感极简 + 细线分隔，像一份被认真编辑过的报告',
           '大标题压左 / 单栏阅读 / 大量留白', '纸纹、细线、低饱和照片'),
    'l3': ('数据冷静', '浅灰底 + 细网格，让数字自己说话',
           '数据先行 / 图表占主位 / 注释克制', '浅灰面板、细网格、单色强调'),
    'd1': ('电影感', '深色空间 + 单一冷光，适合发布会和品牌片',
           '满幅主视觉 / 大字压底 / 强对比', '暗场、冷光、局部材质'),
    'd2': ('石墨钢灰', '石墨底 + 钢灰层次，稳、硬、工程感',
           '左右分栏 / 模块化卡片 / 低装饰', '金属灰、细描边、弱阴影'),
    'd3': ('深空蓝', '深空蓝 + 星点微光，技术叙事的长焦感',
           '中心辐射 / 大留白 / 远景主视觉', '深蓝渐变、微光、星点'),
    'l4': ('企业画册', '红白分区 + 真实场景，像一本正式的企业画册',
           '左文右图 / 数据带 / 章节大编号', '建筑/团队照片、红色品牌带、证书'),
    'd4': ('红黑商务', '红黑 + 建筑主视觉，稳、硬、有分量',
           '左右分栏 / PART 大编号 / 满幅建筑', '暗场建筑、红色光带、金属质感'),
    'l5': ('绿能清新', '薄荷白 + 森林绿，像一份可持续报告',
           '大图风场 / 三数字 / 四价值卡', '风场/山谷、植物、浅绿渐变'),
    'l6': ('深蓝科技', '白色正文 + 深蓝页头，科技企业的可信感',
           '深蓝页头 / 四产品卡 / 世界地图', '地球、芯片、蓝色渐变、光点'),
}

CONCEPT_RISK = {
    'l1': '容易像“标准科技模板”；主视觉必须是真素材，不能只靠渐变。',
    'l2': '信息密度低，页数会变多；不适合必须一页塞很多指标的汇报。',
    'l3': '对比度偏弱，投影环境差时数字会发灰；强调色只留一个。',
    'd1': '暗场打印和投影都吃亏；正文对比度要单独校验。',
    'd2': '容易显得冷、远；需要一张有人味的主视觉或引语页。',
    'd3': '深蓝渐变容易被当成 AI 默认审美；必须有真实主体和明确光源。',
    'l4': '容易变成红白模板；必须用真实业务照片和可核实数字，红块不能超过三成。',
    'd4': '暗场打印/投影吃亏；红色面积过大会压住信息，正文必须保持高对比。',
    'l5': '容易变成环保宣传册；必须有真实项目和数字，绿色面积不能超过四成。',
    'l6': '蓝色渐变容易泛 AI 味；必须有真实产品/场景图和明确层级，不能只放发光球。',
}

OVERRIDES = {
    'l1': '',
    'l2': """
/* direction B · editorial: narrow text column + tall image, no watermark */
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{font-size:84px!important;width:860px!important;
  top:236px!important}
.stage[data-layout="cover"] .p-lead,
.stage[data-layout="cover"] .subline{top:600px!important;width:640px!important}
.stage[data-layout="cover"] .chips{top:700px!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{left:980px!important;top:110px!important;
  width:520px!important;height:680px!important;border-radius:2px!important;
  box-shadow:none!important}
.stage[data-layout="cover"] .wm{display:none!important}
.stage[data-layout="cover"] .rule,
.stage[data-layout="cover"] .p-kick{letter-spacing:.14em}
""",
    'l3': """
/* direction C · data: tighter grid, quieter chrome */
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{font-size:100px!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{border-radius:8px!important}
""",
    'd1': """
/* direction C · cinematic: full-bleed art, type sits on the image */
.stage[data-layout="cover"]{background:#05090F!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{left:0!important;top:0!important;width:1600px!important;
  height:900px!important;border:0!important;border-radius:0!important;opacity:.62!important}
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{top:520px!important;left:96px!important;
  font-size:112px!important;color:#F2F7FF!important;width:1300px!important}
.stage[data-layout="cover"] .p-lead,
.stage[data-layout="cover"] .subline{display:none!important}
.stage[data-layout="cover"] .chips{display:none!important}
.stage[data-layout="cover"] .rule{display:none!important}
.stage[data-layout="cover"] .enline{display:none!important}
.stage[data-layout="cover"] .wm{top:70px!important;font-size:220px!important}
.stage[data-layout="cover"] .art,
.stage[data-layout="cover"] .artbox{z-index:0!important}
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{z-index:3!important}
""",
    'd2': '',
    'l4': """
/* direction · corporate brochure: editorial left column, wide hero */
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{font-size:100px!important;width:900px!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{right:0!important;top:0!important;width:760px!important;
  height:900px!important;border-radius:0!important;border:0!important}
""",
    'l5': """
/* direction · green energy: soft mint field, wide hero, round chips */
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{font-size:96px!important;width:900px!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{right:0!important;top:0!important;width:780px!important;
  height:900px!important;border-radius:0!important;border:0!important;opacity:.86!important}
""",
    'l6': """
/* direction · blue tech: deep navy header, white body */
.stage[data-layout="cover"] .topbar{background:#0B1B4A!important}
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{font-size:100px!important;width:1050px!important;color:#0B1B4A!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{right:0!important;top:0!important;width:820px!important;
  height:900px!important;border-radius:0!important;border:0!important;opacity:.80!important}
""",
    'd4': """
/* direction · red/black corporate: full-bleed building, type lower-left */
.stage[data-layout="cover"]{background:#0B0B0D!important}
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{right:0!important;top:0!important;width:980px!important;
  height:900px!important;border-radius:0!important;border:0!important;opacity:.72!important}
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{top:430px!important;font-size:104px!important;
  width:1100px!important;color:#F5F5F5!important}
""",
    'd3': """
/* direction C · deep space: centred halo, quieter grid */
.stage[data-layout="cover"] .artbox,
.stage[data-layout="cover"] .art{border-radius:50%!important;opacity:.8!important}
.stage[data-layout="cover"] .title,
.stage[data-layout="cover"] .p-title{font-size:104px!important}
""",
}


COMMON_OVERRIDE = """
/* direction demo: show where the hero asset goes until a real one is attached */
.stage[data-layout="cover"] .art:empty::after,
.stage[data-layout="cover"] .artbox:empty::after{
  content:'主视觉 / HERO IMAGE';position:absolute;inset:0;display:flex;
  align-items:center;justify-content:center;font:12px/1 'DDIN',monospace;
  letter-spacing:.22em;color:var(--muted);opacity:.55}
.stage[data-layout="cover"] .art:empty,
.stage[data-layout="cover"] .artbox:empty{
  border:1px solid var(--line);background:linear-gradient(140deg,var(--bg1),var(--bg0))}
"""


def read_tokens(preset):
    css = (ASSETS / 'styles' / (preset + '.css')).read_text(encoding='utf-8')
    pairs = re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', css)
    out = {}
    for key, value in pairs:
        if key not in out:
            out[key] = value.strip()
    return out


def parse_list(text, n, fallback):
    if not text:
        return list(fallback)
    parts = [p.strip() for p in text.split(',') if p.strip()]
    if len(parts) != n:
        raise SystemExit('需要 %d 项，收到 %d 项：%s' % (n, len(parts), text))
    return parts


def run(cmd):
    print('$ ' + ' '.join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], check=True)


def pick_content_page(plan, wanted=0):
    pages = plan.get('pages') or []
    if wanted:
        return wanted
    weight = {'table': 6, 'chart': 6, 'images': 5, 'image-full': 5,
              'compare': 4, 'steps': 4, 'cards': 3, 'feature': 3,
              'image-text': 3, 'bullets': 1}
    best, score = None, -1
    for page in pages[1:]:
        s = weight.get(page.get('layout'), 1)
        s += len(page.get('items') or []) * 0.2
        if page.get('table'):
            s += 2
        if s > score:
            best, score = page['no'], s
    return best or (pages[-1]['no'] if pages else 1)


def make_pages(preset, out, args):
    """Create 01.html (cover) + 02.html (content) inside out/."""
    preset_applied = False
    if args.plan:
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
        pages = plan.get('pages') or []
        cover = next((p['no'] for p in pages if p.get('layout') == 'cover'),
                     pages[0]['no'] if pages else 1)
        content = pick_content_page(plan, args.content_page)
        if content == cover and len(pages) > 1:
            content = pages[1]['no']
        tmp = out / '_plan'
        cmd = [sys.executable, HERE / 'render_plan.py', args.plan,
               '--out', tmp, '--tone', TONE[preset], '--style', preset,
               '--only', '%d,%d' % (cover, content), '--renumber']
        if args.brand:
            cmd += ['--brand', args.brand]
        if args.brand_sub:
            cmd += ['--brand-sub', args.brand_sub]
        if args.meta:
            cmd += ['--meta', args.meta]
        run(cmd)
        for i, src in enumerate(sorted(tmp.glob('*.html')), 1):
            shutil.copyfile(src, out / ('%02d.html' % i))
        if (tmp / 'media').exists():
            shutil.copytree(tmp / 'media', out / 'media', dirs_exist_ok=True)
        shutil.copyfile(tmp / 'style.css', out / 'style.css')
        preset_applied = True
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        tmp = out / '_starter'
        run([sys.executable, HERE / 'apply_style.py', tmp, '--style', preset,
             '--with-complex'])
        cover = (tmp / 'cover.html').read_text(encoding='utf-8')
        cover = cover.replace('<div class="stage">',
                              '<div class="stage" data-layout="cover">', 1)
        (out / '01.html').write_text(cover, encoding='utf-8')
        src = tmp / 'complex.html' if (tmp / 'complex.html').exists() else tmp / 'content.html'
        page = src.read_text(encoding='utf-8')
        page = page.replace('<div class="stage">',
                            '<div class="stage" data-layout="content">', 1)
        (out / '02.html').write_text(page, encoding='utf-8')
        shutil.copyfile(tmp / 'style.css', out / 'style.css')
        preset_applied = True
        shutil.rmtree(tmp, ignore_errors=True)

    # plan path copied the bare starter; starter path already has the preset.
    if not preset_applied:
        css = (ASSETS / 'styles' / (preset + '.css')).read_text(encoding='utf-8')
        with open(out / 'style.css', 'a', encoding='utf-8') as f:
            f.write('\n\n/* ===== direction preset %s ===== */\n' % preset)
            f.write(css)
    with open(out / 'style.css', 'a', encoding='utf-8') as f:
        f.write('\n' + OVERRIDES.get(preset, '') + COMMON_OVERRIDE + '\n')
    if args.title and not args.plan:
        for name in ('01.html', '02.html'):
            p = out / name
            html = p.read_text(encoding='utf-8').replace('主标题', args.title)
            html = html.replace('重点词', args.accent)
            p.write_text(html, encoding='utf-8')


def direction_md(name, preset, concept, composition, material, ref, risk, out):
    tokens = read_tokens(preset)
    lines = ['# 方向 %s · %s' % (name.upper(), concept), '',
             '> 这是 preset 技术底稿，尚未形成经过画面评审的设计方向。',
             '> 选定前不要批量出页。', '',
             '| 项目 | 内容 |', '| --- | --- |',
             '| 一句话 | %s |' % concept,
             '| 构图倾向 | %s |' % composition,
             '| 主视觉 / 材质 | %s |' % material,
             '| 参考 | %s |' % (ref or '待补；没有参考就写清借什么结构'),
             '| 适合 | %s |' % ('对外发布 / 高层汇报 / 需要记忆点'
                                if preset.startswith('d') else
                                '常规汇报 / 方案说明 / 需要稳'),
             '| 风险 | %s |' % risk, '',
             '## 色板', '']
    for key in ('--ink', '--body', '--muted', '--accent', '--accent-2',
                '--bg0', '--bg1', '--card', '--line'):
        if key in tokens:
            lines.append('- `%s` %s' % (key, tokens[key]))
    lines += ['', '## 代表页', '',
              '- 封面：`01.html`',
              '- 内容页：`02.html`', '',
              '## 选中后要做什么', '',
              '1. 把本卡写进 `style.md`，`tone.txt` 写 `%s`；' % TONE[preset],
              '2. 不要换色调 / 字体家族，按已选方向验证代表页构图；',
              '3. 代表页通过后才写 `design-spec.md` 并批量出页。', '']
    (out / 'direction.md').write_text('\n'.join(lines), encoding='utf-8')
    (out / 'direction.json').write_text(json.dumps({
        'name': name, 'preset': preset, 'tone': TONE[preset],
        'concept': concept, 'composition': composition, 'material': material,
        'reference': ref, 'risk': risk, 'tokens': tokens,
        'pages': ['01.html', '02.html'], 'status': 'preset-draft-unreviewed',
    }, ensure_ascii=False, indent=1), encoding='utf-8')


def overview(directions, out):
    lines = ['# 三个设计方向', '',
             '以下是三套 preset 技术底稿；同一内容页可能采用相同几何。需重新设计并看图，不能仅换皮肤就作为三个方向交付。',
             '**摆出来就停**：等用户选一个，不要继续做全套。', '',
             '| | 方向 | 概念 | 构图 | 风险 |', '| --- | --- | --- | --- | --- |']
    for d in directions:
        lines.append('| %s | %s | %s | %s | %s |' % (
            d['name'].upper(), d['preset'], d['concept'],
            d['composition'], d['risk']))
    lines += ['', '## 怎么选', '',
              '- 用户选一个字母后：`python3 design_directions.py --out %s '
              '--approve <a|b|c> --note "用户原话" --image-choice <generate|no-generate> '
              '[--image-pages "页码或all"] [--image-note "视觉方向 / 工具"]`' % out,
              '- 选定后再写 `style.md` / `tone.txt`，按已选方向完成代表页验证与全套。',
              '- 三个都不满意：记录具体反馈；用户不想再比较时转一版到底，否则换参考或重做方向卡，不要在没反馈时换色。', '']
    (out / 'directions.md').write_text('\n'.join(lines), encoding='utf-8')


def approve(out, choice, note, image_choice, image_pages, image_note):
    dirs = {p.name: p for p in out.iterdir() if p.is_dir() and p.name in ('a', 'b', 'c')}
    if choice not in dirs:
        raise SystemExit('没有方向 %s；现有：%s' % (choice, ', '.join(sorted(dirs))))
    card = json.loads((dirs[choice] / 'direction.json').read_text(encoding='utf-8'))
    if not note.strip():
        raise SystemExit('确认需要记录用户实际选择；脚本不能代替用户批准')
    if image_choice not in ('generate', 'no-generate'):
        raise SystemExit('确认时必须记录设计入口图片选择：--image-choice generate|no-generate')
    if image_choice == 'generate' and not image_pages.strip():
        raise SystemExit('生成图片时必须用 --image-pages 写明页码范围；整套可写 all')
    if card.get('status') == 'preset-draft-unreviewed':
        raise SystemExit('preset技术底稿未设计评审，不得用approve自动将其当成成品方向。完成手工设计与看图后更新状态为authored-reviewed。')
    image_line = ('- 设计入口图片选择：**不生成**；优先现有授权素材 / 原生图形'
                  if image_choice == 'no-generate' else
                  '- 设计入口图片选择：**生成**；授权范围：整套 PPT（含封面、过渡页、内容页插图）；页码范围：%s；视觉方向 / 工具：%s；关键文字保持原生可编辑'
                  % (image_pages.strip(), image_note.strip() or '见 brief.md'))
    text = ['# 设计方向确认', '',
            '- 选定：**%s · %s**（%s）' % (choice.upper(), card.get('concept') or card.get('name') or choice, card.get('preset') or 'custom'),
            '- 用户原话：%s' % (note or '（未记录，补上原话）'),
            '- 时间：%s' % datetime.date.today().isoformat(),
            '- 代表页：`directions/%s/01.html`、`directions/%s/02.html`' % (choice, choice),
            image_line,
            '- 下一步：写 `style.md` / `tone.txt`，按已选方向完成代表页验证与全套。', '',
            '> 本文件记录代理提供的用户原话；文件存在本身不能证明用户确已批准或设计合格。', '']
    target = out.parent / 'direction-approved.md'
    from project_decisions import record_image_policy, record_design_entry
    record_design_entry(out.parent, 'custom', card.get('concept') or card.get('name') or choice,
                        'user-choice', note, 'three-directions' if len(dirs) == 3 else 'one-version')
    record_image_policy(out.parent, image_choice == 'generate', image_pages, image_note, note)
    target.write_text('\n'.join(text), encoding='utf-8')
    print('approved %s -> %s' % (choice, target))


def approve_template(selection_path, note, image_choice, image_pages, image_note):
    from template_selector import load_catalog, validate_selection

    path = Path(selection_path)
    payload = json.loads(path.read_text(encoding='utf-8'))
    validate_selection(payload, {} if payload.get('source_kind') == 'external' else load_catalog())
    if not note.strip():
        raise SystemExit('确认需要记录用户实际选择；脚本不能代替用户批准')
    has_outline = (path.parent / 'outline-approval.json').exists()
    if has_outline and image_choice not in ('generate', 'no-generate'):
        raise SystemExit('确认时必须记录设计入口图片选择：--image-choice generate|no-generate')
    if has_outline and image_choice == 'generate' and not image_pages.strip():
        raise SystemExit('生成图片时必须用 --image-pages 写明页码范围；整套可写 all')
    item = payload['template']
    from project_decisions import record_image_policy, record_design_entry
    from pptx_template import write_profile
    template_file = SKILL / item['path']
    profile = write_profile(template_file, path.parent / 'template')
    item['recommended_layout'] = profile['recommended_layout']['name']
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    record_design_entry(path.parent, 'template', item['name'], 'user-choice', note)
    if not (path.parent / 'outline-approval.json').exists():
        print('视觉模板已先选定；接下来读取内容并梳理大纲。图片授权页码与方向完成状态在大纲确认后记录。')
        return
    record_image_policy(path.parent, image_choice == 'generate', image_pages, image_note, note)
    if image_choice == 'no-generate':
        image_line = ('- 设计入口图片选择：**不生成**；沿用所选模板图片；'
                      '交付备注须提醒检查图片版权、品牌适配与是否需要替换')
    else:
        image_line = ('- 设计入口图片选择：**生成**；先出代表页样张，确认裁切、主体位置与留白后再批量生成；'
                      '授权范围：整套 PPT（含封面、过渡页、内容页插图）；页码范围：%s；视觉方向 / 工具：%s；关键文字保持原生可编辑'
                      % (image_pages.strip(), image_note.strip() or '见 brief.md'))
    text = ['# 设计方向确认', '',
            '- 模板：**%s**（%s）' % (item['name'], item['category']),
            '- 工作流：**一版到底**；模板已锁定，不再做三版方向比较',
            '- 模板文件：`%s`' % item['path'],
            '- 推荐版式：`%s`' % item['recommended_layout'],
            '- 用户原话：%s' % note,
            '- 时间：%s' % datetime.date.today().isoformat(),
            image_line,
            '- 下一步：运行 `map_template_pages.py` 逐页映射完整模板页面库；HTML 使用 `template/template.css` 与各自页面骨架，构建传入同一模板与 `template/template-lock.json`；完成模板遵循度检查和代表页验证。', '',
            '> 模板选择不等于图片授权，也不免除默认原生可编辑与授权栅格化例外记录。', '']
    target = path.parent / 'direction-approved.md'
    target.write_text('\n'.join(text), encoding='utf-8')
    print('approved template %s -> %s' % (item['name'], target))


def main(argv=None):
    ap = argparse.ArgumentParser(description='three design directions, two pages each')
    ap.add_argument('--out', default='')
    ap.add_argument('--draft', action='store_true', help='explicitly generate preset technical drafts, not finished design directions')
    ap.add_argument('--authored', default='', help='validate an existing a/b/c directory without overwriting authored pages')
    ap.add_argument('--plan', default='', help='plan.json for real content pages')
    ap.add_argument('--presets', default='l1,l2,d1')
    ap.add_argument('--names', default='A,B,C')
    ap.add_argument('--concepts', default='')
    ap.add_argument('--refs', default='')
    ap.add_argument('--title', default='')
    ap.add_argument('--accent', default='', help='accent word in the starter cover title')
    ap.add_argument('--brand', default='')
    ap.add_argument('--brand-sub', default='')
    ap.add_argument('--meta', default='')
    ap.add_argument('--content-page', type=int, default=0)
    ap.add_argument('--brief', default='', help='brief.md copied into directions.md')
    ap.add_argument('--no-render', action='store_true')
    ap.add_argument('--approve', choices=['a', 'b', 'c'], default='')
    ap.add_argument('--template-selection', default='',
                    help='recorded template-selection.json; locks one-version mode')
    ap.add_argument('--note', default='')
    ap.add_argument('--image-choice', choices=['generate', 'no-generate'], default='',
                    help='record whether images may be generated anywhere in the deck')
    ap.add_argument('--image-pages', default='', help='page numbers covered by generated images; use all for the whole deck')
    ap.add_argument('--image-note', default='', help='visual direction and image tool')
    args = ap.parse_args(argv)

    out = Path(args.out)
    if args.approve and args.template_selection:
        ap.error('--approve 与 --template-selection 只能选一个')
    if args.template_selection:
        approve_template(args.template_selection, args.note, args.image_choice,
                         args.image_pages, args.image_note)
        return 0
    if not args.out:
        ap.error('生成或确认设计方向需要 --out')
    if args.approve:
        approve(out, args.approve, args.note, args.image_choice,
                args.image_pages, args.image_note)
        return 0

    if args.authored:
        source = Path(args.authored)
        cards = []
        for key in 'abc':
            folder = source / key
            card_path = folder / 'direction.json'
            if not card_path.is_file():
                ap.error('missing authored direction card: %s' % card_path)
            try:
                card = json.loads(card_path.read_text(encoding='utf-8'))
            except (ValueError, OSError) as exc:
                ap.error(str(exc))
            for name in card.get('pages') or ['01.html', '02.html']:
                page = folder / name
                if not page.is_file() or page.suffix != '.html':
                    ap.error('missing authored HTML: %s' % page)
            if not card.get('concept') and not card.get('name'):
                ap.error('authored card needs concept or name: %s' % card_path)
            cards.append({'id': key, 'concept': card.get('concept') or card.get('name'),
                          'folder': str(folder.resolve()), 'status': 'authored-unreviewed'})
        out.mkdir(parents=True, exist_ok=True)
        (out / 'authored-manifest.json').write_text(json.dumps(
            {'status': 'observation-required', 'directions': cards,
             'note': 'Existence checks only; does not approve content, visual quality, or user choice.'},
            ensure_ascii=False, indent=2), encoding='utf-8')
        print('Authored files found. Original HTML/CSS unchanged. Visual observation and user choice remain required.')
        return 0
    if not args.draft:
        ap.error('preset generation produces technical drafts; use --draft explicitly, or --authored for actual designs')

    presets = parse_list(args.presets, 3, ('l1', 'l2', 'd1'))
    for p in presets:
        if p not in TONE:
            raise SystemExit('未知 preset %s；可选 %s' % (p, ', '.join(sorted(TONE))))
    if len(set(presets)) != 3:
        raise SystemExit('三个方向不能用同一个 preset')
    names = parse_list(args.names, 3, ('A', 'B', 'C'))
    refs = parse_list(args.refs, 3, ('', '', ''))
    concepts = parse_list(args.concepts, 3, ('', '', ''))
    out.mkdir(parents=True, exist_ok=True)

    made = []
    for i, (name, preset, ref, concept) in enumerate(zip(names, presets, refs, concepts)):
        d = out / ('abc'[i])
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        default_name, default_concept, composition, material = DEFAULT_CONCEPT[preset]
        concept = concept or default_concept
        make_pages(preset, d, args)
        direction_md(name, preset, concept, composition, material, ref,
                     CONCEPT_RISK[preset], d)
        made.append({'name': name, 'preset': preset, 'concept': concept,
                     'composition': composition, 'risk': CONCEPT_RISK[preset]})
        print('direction %s -> %s (%s · %s)' % (name, d, preset, concept))

    overview(made, out)
    if args.brief and Path(args.brief).exists():
        (out / 'brief.copy.md').write_text(Path(args.brief).read_text(encoding='utf-8'),
                                           encoding='utf-8')

    if not args.no_render:
        for letter in 'abc':
            run([sys.executable, HERE / 'render_pages.py',
                 str(out / letter / '*.html'), '--out', str(out / letter)])
        run([sys.executable, HERE / 'compare_samples.py', str(out),
             '--out', str(out / 'compare.png'),
             '--labels', ','.join('%s · %s' % (m['name'], m['concept']) for m in made)])
        print('compare -> %s' % (out / 'compare.png'))

    print('\n技术底稿已生成，未完成视觉设计与评审。先设计并查看真实功能页，不直接向用户推荐。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
