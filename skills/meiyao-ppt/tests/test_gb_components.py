#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression suite for candidate GB001 components (gb_components.py).

Verifies:
  1. Zero silent truncation (9 cards, 6 layers, >max modules, >5 workflow, >3 kpis, >max right_cards -> unfit)
  2. Zero fabricated business facts (no fake pillars, no fake compliance/7x24 text, no fake English tags/badges)
  3. End-to-end Raw Spec -> HTML -> Final PPTX content fidelity across 6 real-rendered edge-case slides:
     - 3-layer full-width no-image no-KPI architecture
     - 5-layer full-width no-image architecture
     - 5-card no-English mixed short/long text no-workflow capability matrix
     - 7-card capability matrix
     - Product showcase with non-standard aspect-ratio screenshots (21:9 wide + 3:4 portrait, no KPI)
     - Product showcase 1-screen lightweight hairline right column (before/after shadow comparison)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import gb_components as gb


def _make_aspect_png(dest: Path, w: int, h: int, bg: str, accent: str, label: str):
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new('RGB', (w, h), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([16, 16, w - 16, h - 16], outline=accent, width=4)
    # Draw clean interior grid blocks to clearly show zero cropping/distortion
    d.rectangle([40, 48, w - 40, 96], fill=accent)
    cols = 3 if w >= h else 1
    bw = (w - 80 - (cols - 1) * 20) // cols
    for i in range(cols):
        x0 = 40 + i * (bw + 20)
        d.rounded_rectangle([x0, 120, x0 + bw, h - 48], radius=10, fill='#16253D', outline='#334155', width=2)
    img.save(dest)


class TestGBComponentsContracts(unittest.TestCase):
    def test_no_silent_truncation_returns_unfit_and_raises(self):
        # 9 cards -> unfit (must request split-slide, never drop card 9)
        spec_9 = {'cards': [{'name': f'能力{i}', 'desc': f'说明{i}'} for i in range(1, 10)]}
        v9 = gb.validate_spec('gb-capability-matrix', spec_9)
        self.assertFalse(v9['fit'])
        self.assertEqual(v9['status'], 'unfit')
        self.assertEqual(v9['issues'][0]['suggested_action'], 'split-slide')
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(gb.ComponentCapacityError):
                gb.render_capability_matrix(spec_9, Path(td), gb.resolve_theme('energy-blue', 'dark'))

        # 6 workflow steps -> unfit
        v_wf = gb.validate_spec('gb-capability-matrix', {
            'cards': [{'name': 'A', 'desc': 'desc'}],
            'workflow': ['1', '2', '3', '4', '5', '6'],
        })
        self.assertFalse(v_wf['fit'])

        # 6 layers -> unfit
        v_l6 = gb.validate_spec('gb-system-architecture', {
            'layers': [{'name': f'L{i}', 'modules': ['a']} for i in range(6)],
        })
        self.assertFalse(v_l6['fit'])

        # 7 modules in full-width architecture -> unfit
        v_m7 = gb.validate_spec('gb-system-architecture', {
            'layers': [{'name': 'L1', 'modules': ['m'] * 7}, {'name': 'L2', 'modules': ['m']}],
        })
        self.assertFalse(v_m7['fit'])

        # 4 kpis -> unfit
        v_k4 = gb.validate_spec('gb-system-architecture', {
            'layers': [{'name': 'L1'}, {'name': 'L2'}],
            'kpis': [('1', 'a'), ('2', 'b'), ('3', 'c'), ('4', 'd')],
        })
        self.assertFalse(v_k4['fit'])

        # 4 right_cards in 1-screen showcase -> unfit
        v_rc4 = gb.validate_spec('gb-product-showcase', {
            'main_screen': {'file': 'x.png'},
            'right_cards': [{'name': f'R{i}', 'desc': 'd'} for i in range(4)],
        })
        self.assertFalse(v_rc4['fit'])

        # highlights passed with 0 screens -> unfit (must NOT silently drop highlights!)
        v_hl = gb.validate_spec('gb-system-architecture', {
            'layers': [{'name': 'L1'}, {'name': 'L2'}],
            'highlights': [{'name': 'H1', 'desc': 'D1'}],
        })
        self.assertFalse(v_hl['fit'])

        # Overlong metric on narrow 8-card -> unfit (must NOT silently ignore or collide!)
        v_m_long = gb.validate_spec('gb-capability-matrix', {
            'cards': [
                {'name': f'能力{i}', 'desc': f'说明{i}', 'metric': '超长无法在窄卡单行完整展示的量化指标文案' if i == 1 else '99%'}
                for i in range(1, 9)
            ],
        })
        self.assertFalse(v_m_long['fit'])
        self.assertEqual(v_m_long['issues'][0]['field'], 'cards[1].metric')

        # Verified status & registry check
        self.assertEqual(gb.STATUS, 'verified')
        self.assertEqual(set(gb.VERIFIED_COMPONENTS), {
            'gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase',
        })

    def test_zero_fabricated_business_facts(self):
        with tempfile.TemporaryDirectory() as td:
            media = Path(td) / 'media'
            theme = gb.resolve_theme('eco-green', 'light')

            # 0-screen, 0-pillar architecture must NEVER inject default compliance/ops claims
            arch_html = gb.render_system_architecture({
                'title_hl': '极简三层架构',
                'layers': [
                    {'tier': 'L1', 'name': '应用层', 'modules': ['门户', '报表']},
                    {'tier': 'L2', 'name': '服务层', 'modules': ['规则引擎', '任务调度']},
                    {'tier': 'L3', 'name': '数据层', 'modules': ['关系库', '对象存储']},
                ],
            }, media, theme)
            for fabricated in ('等保三级', '国产密码', '7×24', '容灾', '支撑体系与运行保障', '企业方案', 'ENTERPRISE'):
                self.assertNotIn(fabricated, arch_html, f'Found fabricated text: {fabricated}')

            # Capability matrix without English tags / brand / workflow must NOT invent CAPABILITY 01
            cap_html = gb.render_capability_matrix({
                'title_hl': '五项核心功能',
                'cards': [{'name': f'功能{i}', 'desc': f'真实业务说明{i}'} for i in range(1, 6)],
            }, media, theme)
            for fabricated in ('CAPABILITY 01', 'ENTERPRISE', '企业方案'):
                self.assertNotIn(fabricated, cap_html, f'Found fabricated text: {fabricated}')

            # Product showcase without badges / KPIs must NOT invent 核心能力 01 / 核心价值
            show_html = gb.render_product_showcase({
                'title_hl': '实机界面展示',
                'main_screen': {'file': 'dummy.png', 'caption': '主视图'},
                'right_cards': [{'name': '要点一', 'desc': '说明一'}],
            }, media, theme)
            for fabricated in ('核心能力 01', '核心价值', 'ENTERPRISE', '企业方案'):
                self.assertNotIn(fabricated, show_html, f'Found fabricated text: {fabricated}')


class TestGBComponentsRealPPTXEdgeCases(unittest.TestCase):
    def test_six_edge_case_slides_end_to_end_fidelity_and_real_render(self):
        out_env = os.environ.get('GB_EDGE_OUT', '')
        tmp_ctx = None
        if out_env:
            root = Path(out_env)
            root.mkdir(parents=True, exist_ok=True)
        else:
            tmp_ctx = tempfile.TemporaryDirectory()
            root = Path(tmp_ctx.name) / 'gb_edge'
            root.mkdir(parents=True, exist_ok=True)

        try:
            slides = root / 'slides'
            media = slides / 'media'
            slides.mkdir(parents=True, exist_ok=True)
            media.mkdir(parents=True, exist_ok=True)

            # Generate non-standard aspect ratio screenshots (21:9 ultrawide + 3:4 portrait + 16:9 standard)
            _make_aspect_png(media / 'wide_21x9.png', 1260, 540, '#0B172A', '#38BDF8', '21:9')
            _make_aspect_png(media / 'tall_3x4.png', 480, 640, '#121826', '#F97316', '3:4')
            _make_aspect_png(media / 'std_16x9.png', 1280, 720, '#0B172A', '#C8161D', '16:9')

            cases = [
                # 1. 3-layer full-width no-image no-KPI architecture (eco-green light)
                ('gb-system-architecture', gb.resolve_theme('eco-green', 'light'), {
                    'chapter': '01 / 轻量全宽架构（3层 · 无图 · 无KPI）',
                    'title_hl': '三层极简',
                    'title_rest': '碳能数据架构',
                    'left_title': '零嵌套全宽分层视图',
                    'left_sub': '无外部截图与纵柱时自动切换为轻量全宽色带',
                    'layers': [
                        {'tier': 'L1', 'name': '业务应用层', 'role': '直接支撑园区碳盘查与节能调度', 'icon': 'dashboard',
                         'modules': ['碳足迹账本', '光储充协同', '需量削峰', '能效诊断', '绿证核销', '合规报表']},
                        {'tier': 'L2', 'name': '数据中台层', 'role': '多能时序汇聚与统一指标口径治理', 'icon': 'database',
                         'modules': ['多能表计接入', '时序数据湖', '碳排因子库', '预测算法引擎', '告警规则中心']},
                        {'tier': 'L3', 'name': '感知终端层', 'role': '覆盖电水气热全量现场计量装置', 'icon': 'smart-grid',
                         'modules': ['智能电表', '光伏逆变器', '储能BMS', '冷机群控柜', '边缘采集网关']},
                    ],
                    'bottom_note': '注：本页无截图、无纵柱、无 KPI，严禁程序自动补充任何未提供的安全/运维文案。',
                }),
                # 2. 5-layer full-width no-image architecture with KPI bar (tech-slate dark)
                ('gb-system-architecture', gb.resolve_theme('tech-slate', 'dark'), {
                    'chapter': '02 / 深度分层架构（5层 · 全宽 · 含KPI）',
                    'title_hl': '五层全栈',
                    'title_rest': '工业数智平台架构',
                    'left_title': '五层纵深解耦体系',
                    'left_sub': '端-边-管-云-用全链路覆盖',
                    'layers': [
                        {'tier': 'L1', 'name': '决策应用层', 'role': '集团运营驾驶舱与经营分析', 'icon': 'analytics',
                         'modules': ['集团经营看板', '订单交付追踪', '产能协同分析', '成本精益核算']},
                        {'tier': 'L2', 'name': '生产业务层', 'role': '覆盖计划、制造、质量与物流', 'icon': 'dashboard',
                         'modules': ['APS排产', 'MES执行', 'QMS质检', 'WMS仓储', 'EAM设备运维']},
                        {'tier': 'L3', 'name': '数据智能层', 'role': '工业物模型与工艺优化模型', 'icon': 'cpu',
                         'modules': ['统一物模型', '亿级时序库', '工艺寻优模型', '视觉缺陷检测']},
                        {'tier': 'L4', 'name': '协议接入层', 'role': '多厂商工业总线统一纳管', 'icon': 'server',
                         'modules': ['OPC UA', 'Modbus TCP', 'CNC采集', '边缘计算网关', '断网续传']},
                        {'tier': 'L5', 'name': '产线装备层', 'role': '车间核心生产与检测装备', 'icon': 'factory',
                         'modules': ['加工中心', '工业机器人', 'AGV小车', '视觉相机', '环境传感']},
                    ],
                    'kpis': [('5 层', '全栈解耦演进'), ('50+', '工业协议兼容'), ('< 50ms', '边端采集延迟')],
                }),
                # 3. 5-card capability matrix: NO English sub-labels, NO workflow, mixed short/long text (gov-red light)
                ('gb-capability-matrix', gb.resolve_theme('gov-red', 'light'), {
                    'chapter': '03 / 能力矩阵边界（5卡 · 无英文 · 无流程 · 长短文混排）',
                    'title_hl': '五大核心',
                    'title_rest': '政务协同能力',
                    'cards': [
                        {'name': '一网统览', 'icon': 'smart-grid', 'metric': '100%覆盖', 'desc': '一张底图实时汇聚全区重点设施与事件态势。'},
                        {'name': '智能派单', 'icon': 'lightning', 'metric': '< 3分钟',
                         'desc': '基于网格责任矩阵与实时位置自动匹配最近处置力量，支持超时自动升级督办，并同步回传现场音视频留痕，大幅压缩跨部门流转耗时。'},
                        {'name': '风险预判', 'icon': 'analytics', 'metric': '提前48h', 'desc': '结合历史台账与气象数据提前识别高风险点位并推送预警。'},
                        {'name': '移动协同', 'icon': 'monitor', 'metric': '全员在线', 'desc': '一线人员通过移动端实时签收工单并回传核查照片。'},
                        {'name': '复盘考核', 'icon': 'shield', 'metric': '月度闭环',
                         'desc': '自动沉淀事件响应时长、按期办结率与群众满意度多维指标，按月生成部门协同效能评估报告，支撑持续优化治理流程。'},
                    ],
                }),
                # 4. 7-card capability matrix (energy-blue dark, with workflow)
                ('gb-capability-matrix', gb.resolve_theme('energy-blue', 'dark'), {
                    'chapter': '04 / 能力矩阵边界（7卡 · 4+3自适应 · 含流程）',
                    'title_hl': '七大核心',
                    'title_rest': '电力调度能力',
                    'cards': [
                        {'name': '全域遥测', 'en': 'TELEMETRY', 'icon': 'smart-grid', 'metric': '<150ms', 'desc': '百万测点秒级汇聚与断网续传。'},
                        {'name': '风电预测', 'en': 'WIND FORECAST', 'icon': 'wind-turbine', 'metric': '94.6%', 'desc': '超短期风电功率预测准确率 94.6%。'},
                        {'name': '光伏群控', 'en': 'SOLAR CTRL', 'icon': 'solar-panel', 'metric': '1.2%弃光', 'desc': '分布式逆变器毫秒级柔性调节。'},
                        {'name': '储能调频', 'en': 'STORAGE AGC', 'icon': 'battery', 'metric': '+18.5%', 'desc': '毫秒级一次调频与峰谷套利优化。'},
                        {'name': '双光谱巡检', 'en': 'THERMAL AI', 'icon': 'monitor', 'metric': '4.2倍效', 'desc': '套管热点自动识别与工单派发。'},
                        {'name': '故障自愈', 'en': 'SELF-HEAL', 'icon': 'lightning', 'metric': '<28秒', 'desc': '配网异常 28 秒内自动转供复电。'},
                        {'name': '碳排核算', 'en': 'CARBON LEDGER', 'icon': 'leaf', 'metric': '28万吨', 'desc': '实时追踪绿电消纳与减排账本。'},
                    ],
                    'workflow': ['01 采集', '02 预测', '03 协同调度', '04 自愈闭环', '05 碳账核算'],
                    'workflow_highlight': 2,
                }),
                # 5. Product showcase with 21:9 ultrawide + 3:4 portrait screenshots, NO KPI, NO badges
                ('gb-product-showcase', gb.resolve_theme('gov-red', 'light'), {
                    'chapter': '05 / 异形比例截图验证（21:9超宽 + 3:4竖屏 · 无KPI · 无胶囊）',
                    'title_hl': '多端实景',
                    'title_rest': '与移动端现场核查',
                    'left_title': '超宽指挥大屏视图',
                    'left_sub': '21:9 比例完整展示不裁切',
                    'main_screen': {'file': 'wide_21x9.png', 'caption': '21:9 超宽指挥视图 · object-fit:contain 完整保留'},
                    'left_callouts': [
                        {'icon': 'smart-grid', 'name': '无裁切完整呈现', 'desc': '宽屏界面按原始比例等比落入暗色画框，左右边缘指标零丢失。'},
                        {'icon': 'analytics', 'name': '清晰度自动保真', 'desc': '避免强制拉伸导致文字变形或关键告警列表被切掉。'},
                    ],
                    'right_title': '移动端竖屏视图',
                    'side_screen': {'file': 'tall_3x4.png', 'caption': '3:4 竖屏巡检端 · 零畸变'},
                    'right_cards': [
                        {'icon': 'monitor', 'name': '竖屏界面自然居中', 'desc': '移动端竖图自动居中完整展示，不压扁不裁剪。'},
                        {'icon': 'shield', 'name': '无 KPI 时自动释放空间', 'desc': '未传 KPI 横幅时下方解读区自动舒展，不留空块。'},
                    ],
                }),
                # 6. Product showcase 1-screen lightweight hairline right stack (direct before/after shadow comparison!)
                ('gb-product-showcase', gb.resolve_theme('gov-red', 'light'), {
                    'chapter': '06 / 轻量化去重影验证（单主图 · 无嵌套细线栏 · 浅色舞台）',
                    'title_hl': '一图统管',
                    'title_rest': '与轻量无框解读栏',
                    'left_badge': '核心能力 01',
                    'left_title': '全域指挥驾驶舱',
                    'left_sub': '一张底图统筹全网态势与应急闭环',
                    'main_screen': {'file': 'std_16x9.png', 'caption': '16:9 标准系统界面 · 去重影实测', 'tags': '一屏统览 · 四级穿透'},
                    'left_callouts': [
                        {'icon': 'smart-grid', 'name': '跨部门要素同图汇聚', 'desc': '打破条块数据壁垒，将重点设施与应急队伍统一落图调度。'},
                        {'icon': 'analytics', 'name': '四级穿透直达一线', 'desc': '宏观指标一键下钻至具体点位实景与责任人。'},
                    ],
                    'right_badge': '实战成效',
                    'right_title': '三大核心价值',
                    'right_cards': [
                        {'icon': 'lightning', 'name': '异常秒级发现与自动派单', 'desc': 'AI 自动研判重点事件并匹配最近网格力量，消除人工盯屏漏报。'},
                        {'icon': 'shield', 'name': '全过程留痕与责任可追溯', 'desc': '从预警受理、现场核查到复盘归档全流程数字化闭环。'},
                        {'icon': 'database', 'name': '利旧兼容既有政务专网', 'desc': '标准接口无缝对接既有视频专网与政务中台，快速上线投运。'},
                    ],
                    'kpis': [('14 地市', '全省统一纳管'), ('3 分钟', '平均响应闭环'), ('99.9%', '系统稳定运行')],
                }),
            ]

            for idx, (comp, theme, spec) in enumerate(cases, 1):
                fn = gb.COMPONENT_RENDERERS[comp]
                html_doc = fn(spec, media, theme, page_no=idx, total=len(cases))
                (slides / f'{idx:02d}.html').write_text(html_doc, encoding='utf-8')

            htmls = sorted(str(p) for p in slides.glob('*.html'))
            p_lint = subprocess.run([sys.executable, str(SCRIPTS / 'lint_pages.py'), *htmls, '--out', str(root / 'lint')],
                                    capture_output=True, text=True)
            self.assertEqual(p_lint.returncode, 0, f'lint failed:\n{p_lint.stdout}\n{p_lint.stderr}')

            p_qa = subprocess.run([sys.executable, str(SCRIPTS / 'visual_qa.py'), *htmls,
                                   '--out', str(root / 'visual'), '--json', str(root / 'visual' / 'report.json'),
                                   '--fail-on', 'hard'], capture_output=True, text=True)
            self.assertEqual(p_qa.returncode, 0, f'visual_qa hard failed:\n{p_qa.stdout}\n{p_qa.stderr}')

            pptx_out = root / 'gb_edge_cases.pptx'
            p_bld = subprocess.run([sys.executable, str(SCRIPTS / 'build_deck.py'),
                                    '--src', str(slides), '--out', str(pptx_out), '--verify-text'],
                                   capture_output=True, text=True)
            self.assertEqual(p_bld.returncode, 0, f'build_deck failed:\n{p_bld.stdout}\n{p_bld.stderr}')

            # Verify Raw Spec -> HTML -> Final PPTX content fidelity on ALL 6 slides!
            for idx, (comp, _theme, spec) in enumerate(cases, 1):
                fid = gb.verify_content_fidelity(comp, spec, slides / f'{idx:02d}.html', pptx_out, slide_index=idx - 1)
                self.assertTrue(fid['ok'], f'Slide {idx:02d} fidelity mismatch: {fid}')

            # Real LibreOffice render
            p_ren = subprocess.run([sys.executable, str(SCRIPTS / 'real_render.py'),
                                    str(pptx_out), '--out', str(root / 'real')],
                                   capture_output=True, text=True)
            self.assertEqual(p_ren.returncode, 0, f'real_render failed:\n{p_ren.stdout}\n{p_ren.stderr}')
            for idx in range(1, len(cases) + 1):
                self.assertTrue((root / 'real' / 'pages' / f'p{idx}.png').is_file())
        finally:
            if tmp_ctx is not None:
                tmp_ctx.cleanup()

    def test_verified_components_pipeline_integration_and_8card_metrics(self):
        """Mixed deck (standard cover + 3 verified GB components including 8 narrow-card metrics) via plan_lite -> render_plan -> build_deck -> verify-pptx."""
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'mixed_gb_deck'
            (deck / 'plan').mkdir(parents=True)
            (deck / 'ingest').mkdir(parents=True)
            _make_aspect_png(deck / 'ingest' / 'screen_main.png', 1600, 900, '#102E56', '#38BDF8', 'MAIN')

            outline = {
                'title': '混合路线与 8 卡指标集成验证',
                'skin': 'l2',
                'tone': 'light',
                'theme': 'energy-blue',
                'stage': 'light',
                'brand': 'GRIDAI',
                'brand_sub': '电力数智',
                'meta': '混合路线集成验证',
                'pages': [
                    {
                        'title': '混合路线与企业级组件协同验证',
                        'layout': 'cover',
                        'lead': '标准版式与 verified GB 组件并行共存',
                    },
                    {
                        'title': '四层全解耦技术架构',
                        'layout': 'gb-system-architecture',
                        'chapter': '01 / 技术架构',
                        'title_hl': '四层全解耦',
                        'title_rest': '企业级技术架构',
                        'layers': [
                            {'name': '应用层', 'modules': ['态势监控', '工单闭环']},
                            {'name': '智能层', 'modules': ['负荷预测', '视觉识别']},
                            {'name': '数据层', 'modules': ['时序湖仓', '图谱引擎']},
                            {'name': '采集层', 'modules': ['协议适配', '边缘网关']},
                        ],
                    },
                    {
                        'title': '八大核心能力与指标',
                        'layout': 'gb-capability-matrix',
                        'chapter': '02 / 8卡窄卡片指标全保留',
                        'title_hl': '八大核心',
                        'title_rest': '业务能力与量化指标',
                        'cards': [
                            {'name': '全域遥测', 'icon': 'smart-grid', 'metric': '<150ms', 'desc': '百万测点秒级汇聚。'},
                            {'name': '风电预测', 'icon': 'wind-turbine', 'metric': '94.6%', 'desc': '超短期功率精准预测。'},
                            {'name': '光伏群控', 'icon': 'solar-panel', 'metric': '1.2%弃光', 'desc': '逆变器毫秒柔性调节。'},
                            {'name': '储能调频', 'icon': 'battery', 'metric': '+18.5%', 'desc': '峰谷套利与一次调频。'},
                            {'name': '红外巡检', 'icon': 'monitor', 'metric': '4.2倍效', 'desc': '套管热点自动识别。'},
                            {'name': '故障自愈', 'icon': 'lightning', 'metric': '<28秒', 'desc': '配网异常自动转供。'},
                            {'name': '碳排核算', 'icon': 'leaf', 'metric': '28万吨', 'desc': '实时绿电减排账本。'},
                            {'name': '安全防护', 'icon': 'shield', 'metric': '99.99%', 'desc': '零信任边界持续监测。'},
                        ],
                    },
                    {
                        'title': '全域指挥实景界面',
                        'layout': 'gb-product-showcase',
                        'chapter': '03 / 产品实景',
                        'title_hl': '全域指挥',
                        'title_rest': '实时监控驾驶舱',
                        'left_title': '主监控大屏',
                        'main_screen': {'file': 'ingest/screen_main.png', 'caption': '主界面实景'},
                        'right_title': '核心价值',
                        'right_cards': [
                            {'icon': 'lightning', 'name': '秒级发现异常', 'desc': 'AI 自动研判重点事件并自动派单。'},
                            {'icon': 'shield', 'name': '全流程可追溯', 'desc': '预警核查复盘全链路留痕。'},
                        ],
                        'kpis': [('14 地市', '统一纳管'), ('3 分钟', '平均闭环')],
                    },
                ],
            }
            (deck / 'plan' / 'outline.json').write_text(
                json.dumps(outline, ensure_ascii=False, indent=2), encoding='utf-8'
            )

            p1 = subprocess.run([sys.executable, str(SCRIPTS / 'plan_lite.py'), '--deck', str(deck)],
                                capture_output=True, text=True)
            self.assertEqual(p1.returncode, 0, f'plan_lite failed:\n{p1.stdout}\n{p1.stderr}')

            slides_dir = deck / 'slides'
            p2 = subprocess.run([sys.executable, str(SCRIPTS / 'render_plan.py'),
                                 str(deck / 'plan' / 'plan.json'), '--out', str(slides_dir)],
                                capture_output=True, text=True)
            self.assertEqual(p2.returncode, 0, f'render_plan failed:\n{p2.stdout}\n{p2.stderr}')

            htmls = sorted(str(p) for p in slides_dir.glob('*.html'))
            self.assertEqual(len(htmls), 4)
            p_lint = subprocess.run([sys.executable, str(SCRIPTS / 'lint_pages.py'), *htmls,
                                     '--out', str(deck / 'build' / 'lint')],
                                    capture_output=True, text=True)
            self.assertEqual(p_lint.returncode, 0, f'lint failed:\n{p_lint.stdout}\n{p_lint.stderr}')

            out_pptx = deck / 'mixed.pptx'
            p3 = subprocess.run([sys.executable, str(SCRIPTS / 'build_deck.py'),
                                 '--src', str(slides_dir), '--out', str(out_pptx), '--verify-text'],
                                capture_output=True, text=True)
            self.assertEqual(p3.returncode, 0, f'build_deck failed:\n{p3.stdout}\n{p3.stderr}')

            p4 = subprocess.run([sys.executable, str(SCRIPTS / 'plan_lite.py'),
                                 '--deck', str(deck), '--verify-pptx', str(out_pptx)],
                                capture_output=True, text=True)
            self.assertEqual(p4.returncode, 0, f'verify-pptx failed:\n{p4.stdout}\n{p4.stderr}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
