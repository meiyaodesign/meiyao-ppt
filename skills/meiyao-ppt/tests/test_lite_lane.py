#!/usr/bin/env python3
"""Regression & end-to-end tests for P0/P1/P2/P3 (lite lane, deterministic fixes, 10 golden families, hero escape hatch)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import plan_lite
import quality_loop


def _make_sample_dashboard_png(dest: Path):
    """Create a sleek modern 1200x720 mock energy dashboard PNG using Pillow (no network needed)."""
    from PIL import Image, ImageDraw
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new('RGB', (1200, 720), '#111A18')
    draw = ImageDraw.Draw(img)
    # Top sleek header
    draw.rectangle([0, 0, 1200, 56], fill='#172421')
    draw.rounded_rectangle([28, 16, 180, 40], radius=6, fill='#0E5A50')
    draw.rounded_rectangle([1040, 16, 1172, 40], radius=12, fill='#243833')
    # 3 modern KPI cards
    for i, col in enumerate(['#14B8A6', '#E07A4F', '#38BDF8']):
        x0 = 28 + i * 388
        draw.rounded_rectangle([x0, 80, x0 + 368, 212], radius=10, fill='#172421', outline='#263A35', width=2)
        draw.rectangle([x0 + 20, 80, x0 + 120, 84], fill=col)
        draw.rounded_rectangle([x0 + 24, 112, x0 + 164, 146], radius=4, fill=col)
        draw.rounded_rectangle([x0 + 24, 164, x0 + 286, 182], radius=4, fill='#3A524C')
    # Main chart area
    draw.rounded_rectangle([28, 236, 796, 692], radius=10, fill='#172421', outline='#263A35', width=2)
    for gy in range(300, 640, 68):
        draw.line([(56, gy), (768, gy)], fill='#22332F', width=1)
    bars = [150, 210, 275, 240, 320, 365]
    for i, bh in enumerate(bars):
        bx = 84 + i * 112
        col = '#E07A4F' if i == len(bars) - 1 else '#0E7A6D'
        draw.rounded_rectangle([bx, 636 - bh, bx + 66, 636], radius=6, fill=col)
    # Right status panel
    draw.rounded_rectangle([820, 236, 1172, 692], radius=10, fill='#172421', outline='#263A35', width=2)
    for j in range(5):
        ry = 270 + j * 78
        draw.rounded_rectangle([842, ry, 1150, ry + 60], radius=8, fill='#111A18', outline='#243833', width=1)
        draw.ellipse([860, ry + 21, 878, ry + 39], fill='#14B8A6' if j != 1 else '#E07A4F')
        draw.rounded_rectangle([896, ry + 18, 1080, ry + 30], radius=3, fill='#6B857E')
        draw.rounded_rectangle([896, ry + 36, 1020, ry + 44], radius=2, fill='#344A44')
    img.save(dest)


class TestP0DeterministicFixes(unittest.TestCase):
    def test_quality_loop_page_matching_and_fill_bands(self):
        plan = {
            'pages': [
                {'no': 1, 'layout': 'cover', 'title': 'Cover'},
                {'no': 2, 'layout': 'agenda', 'title': 'Agenda'},
                {'no': 7, 'layout': 'cards', 'title': 'Core Cards'},
            ]
        }
        matched = quality_loop._match_plan_page(plan, Path('/tmp/slides/07.html'), 0)
        self.assertIsNotNone(matched)
        self.assertEqual(matched['no'], 7)
        self.assertEqual(matched['layout'], 'cards')

        # Cover with low fill ratio (0.20) must NOT be penalized harshly like content pages
        lo, hi = quality_loop.FILL_BANDS['cover']
        self.assertLessEqual(lo, 0.20)
        self.assertGreaterEqual(hi, 0.70)
        # Content page keeps tighter fill band (default 0.38..0.88)
        clo, chi = quality_loop.FILL_BANDS.get('cards', (0.38, 0.88))
        self.assertGreaterEqual(clo, 0.35)

    def test_visual_qa_detects_text_overflow_hard_error(self):
        with tempfile.TemporaryDirectory() as td:
            slides = Path(td) / 'slides'
            slides.mkdir()
            (slides / '01.html').write_text(
                '<!DOCTYPE html><html><head><meta charset="utf-8"><style>'
                'body{margin:0;background:#fff}.stage{position:relative;width:1600px;height:900px;background:#fff}'
                '.box{position:absolute;left:100px;top:100px;width:300px;height:50px;overflow:hidden;font-size:20px;color:#111}'
                '</style></head><body><div class="stage">'
                '<div class="box">' + ('这是一段故意超出容器高度的溢出测试文字。' * 12) + '</div>'
                '</div></body></html>',
                encoding='utf-8',
            )
            out_dir = Path(td) / 'qa_out'
            out_json = out_dir / 'report.json'
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'visual_qa.py'), str(slides / '01.html'),
                 '--out', str(out_dir), '--json', str(out_json), '--fail-on', 'hard'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(proc.returncode, 0, f'Expected hard failure on text-overflow, got stdout={proc.stdout} stderr={proc.stderr}')
            report = json.loads(out_json.read_text(encoding='utf-8'))
            pages = report if isinstance(report, list) else report.get('pages', [])
            types = [issue.get('type') for p in pages for issue in p.get('issues', [])]
            self.assertIn('text-overflow', types)


class TestP1LiteParsingAndLaneDecoupling(unittest.TestCase):
    def test_sectioned_markdown_with_special_chars_and_no_fake_approvals(self):
        md = """
skin: l2
tone: light
brand: 智汇能源
meta: 2026 Q4

## 1. 新型电力系统数智化底座
relation: cover
mode: hero
lead: 全域感知，分钟级调度，| 零碳闭环

## 2. 汇报目录
relation: agenda
- 01 建设背景与痛点
- 02 核心能力矩阵
- 03 平台实景与成效

## 3. 四大核心能力
relation: parallel
variant: 2x2
icons: smart_grid, wind_turbine, energy_storage, solar_panel
- 全域感知：兼容 50+ 协议，延迟 < 200ms；支持断网续传
- 风电预测：超短期准确率 94.6%，偏差告警 | 自动重算
- 储能协同：毫秒级一次调频，年收益提升 18.5%
- 光伏群控：逆变器毫秒调节，弃光率压降至 1.2%
"""
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'demo'
            deck.mkdir()
            (deck / 'outline.md').write_text(md, encoding='utf-8')
            plan = plan_lite.normalize_deck(deck, deck / 'outline.md')
            self.assertEqual(len(plan['pages']), 3)
            self.assertEqual(plan['pages'][0]['mode'], 'hero')
            self.assertEqual(plan['pages'][2]['layout'], 'gb-capability-matrix')
            self.assertEqual(len(plan['pages'][2]['cards']), 4)
            self.assertEqual(plan['pages'][2]['variant'], '2x2')
            self.assertIn('| 自动重算', plan['pages'][2]['items'][1]['text'])

            # Auto-derived internal files exist
            for rel in ['plan/plan.json', 'plan/normalize-report.md', 'build/capacity-check.json',
                        'design-spec.md', 'style.md', 'tone.txt', 'asset-map.md']:
                self.assertTrue((deck / rel).exists(), f'Missing auto-derived {rel}')

            # MUST NEVER fabricate user approval files!
            for forbidden in ['outline-approval.json', 'image-policy.json', 'representative-approval.json']:
                self.assertFalse((deck / forbidden).exists(), f'Must not fabricate {forbidden}')

    def test_lane_decoupled_from_profile_and_lite_gate_enforces_approvals(self):
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'demo'
            deck.mkdir()
            # Set profile=deep + lane=lite (proving decoupling!)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'workflow_profiles.py'), 'set',
                 '--deck', str(deck), '--profile', 'deep', '--lane', 'lite', '--reason', 'unit-test'],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            wf = json.loads((deck / 'plan' / 'workflow-profile.json').read_text(encoding='utf-8'))
            self.assertEqual(wf['profile'], 'deep')
            self.assertEqual(wf['lane'], 'lite')

            # Lite gate must FAIL when user approvals are missing
            gate_proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'gate.py'), str(deck), '--lane', 'lite'],
                capture_output=True, text=True,
            )
            self.assertNotEqual(gate_proc.returncode, 0)
            self.assertIn('outline-approval.json', gate_proc.stdout + gate_proc.stderr)

    def test_markdown_auto_upgrades_to_verified_gb_components(self):
        md = """
skin: d1
brand: RobotHub
meta: 2026 产品介绍

## 1. 平台总体架构
relation: hierarchy
lead: 四层架构支撑七大场景与多端访问
- 核心业务应用：通用模块、七大场景、大屏端、后台端、移动端
- 应用支撑：电子地图、定位、视频流、消息推送、权限日志
- 数据资源：林业数据仓、资源数据、环境数据、巡护数据
- 基础设施：机器狗、无人机、感知终端、政务云算力

## 2. 七大核心应用场景
relation: parallel
- 森林防灭火：烟火识别、物资运输、水炮及余火监测
- 野生动植物保护：物种识别抓拍、盗猎告警与鸟类声纹分析
- 森林资源本底调查：激光雷达点云采集、三维建模与变化分析
- 资源环境监测：环境因子采集、阈值告警与统计分析
- 日常巡护：自主巡航、隐患识别、语音警告与对讲
- 人员入侵监管：电子围栏、越界识别与事件联动处置
- 病虫害及林下经济监测：病虫害识别预警、健康评估与作物监测

## 3. 一图统览驾驶舱
relation: showcase
image: ingest/media/dashboard.png
- 态势总览：一屏汇聚全域巡护态势与在线终端
- 实时告警：异常烟火与越界事件自动弹窗派单
- 联动处置：远程喊话与任务轨迹闭环回溯

## 4. 显式锁定传统卡片
layout: cards
- 要点一：显式指定 layout: cards 时不强制升级
- 要点二：保留传统版式直出通道
- 要点三：便于向后兼容
"""
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'robothub_check'
            deck.mkdir()
            (deck / 'outline.md').write_text(md, encoding='utf-8')
            plan = plan_lite.normalize_deck(deck, deck / 'outline.md')
            self.assertEqual(plan['theme'], 'energy-blue')
            self.assertEqual(plan['stage'], 'dark')

            p1, p2, p3, p4 = plan['pages']
            self.assertEqual(p1['layout'], 'gb-system-architecture')
            self.assertEqual(len(p1['layers']), 4)
            self.assertEqual(p1['layers'][0]['tier'], 'L4')
            self.assertGreaterEqual(len(p1['layers'][0]['modules']), 4)

            self.assertEqual(p2['layout'], 'gb-capability-matrix')
            self.assertEqual(len(p2['cards']), 7)
            self.assertEqual(p2['cards'][0]['name'], '森林防灭火')

            self.assertEqual(p3['layout'], 'gb-product-showcase')
            self.assertEqual(p3['main_screen']['file'], 'ingest/media/dashboard.png')
            self.assertEqual(len(p3['right_cards']), 3)

            self.assertEqual(p4['layout'], 'cards')


class TestP2P3GoldenTenSlideFixtureEndToEnd(unittest.TestCase):
    def test_ten_slide_golden_deck_full_pipeline_real_render(self):
        fixture_dir = Path(os.environ.get('MEIYAO_BENCHMARK_OUT', '')) if os.environ.get('MEIYAO_BENCHMARK_OUT') else None
        tmp_ctx = None
        if fixture_dir:
            fixture_dir.mkdir(parents=True, exist_ok=True)
            deck = fixture_dir
        else:
            tmp_ctx = tempfile.TemporaryDirectory()
            deck = Path(tmp_ctx.name) / 'golden10'
            deck.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Create a real mock screenshot for feature-split
            _make_sample_dashboard_png(deck / 'ingest' / 'media' / 'dashboard.png')

            # 2. Write a custom Hero cover HTML harmonized with the l2 Editorial Emerald & Ivory palette
            hero_dir = deck / 'hero'
            hero_dir.mkdir(exist_ok=True)
            (hero_dir / '01.html').write_text(
                '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
                '<link rel="stylesheet" href="style.css">'
                '<style>'
                '.hero-bg{position:absolute;left:0;top:0;width:1600px;height:900px;background:#0B2E29;}'
                '.hero-side{position:absolute;right:0;top:0;width:490px;height:900px;background:#0F3D36;border-left:1px solid #1E5A50;}'
                '.hero-top{position:absolute;left:0;top:0;width:1600px;height:5px;background:#C2592B;}'
                '.hero-pill{position:absolute;left:96px;top:156px;font-family:"DDIN",sans-serif;font-size:14px;font-weight:700;letter-spacing:.22em;color:#E08C63;}'
                '.hero-title{position:absolute;left:96px;top:214px;width:920px;font-family:"APHT Black",sans-serif;font-size:66px;line-height:1.18;color:#FAF8F5;}'
                '.hero-bar{position:absolute;left:96px;top:412px;width:96px;height:4px;background:#C2592B;border-radius:2px;}'
                '.hero-sub{position:absolute;left:96px;top:452px;width:820px;font-size:22px;line-height:1.65;color:#B8CEC8;}'
                '.hero-meta{position:absolute;left:96px;bottom:64px;font-size:15px;letter-spacing:.08em;color:#82A39B;}'
                '.hero-stat-lbl{font-family:"DDIN",sans-serif;font-size:12px;font-weight:700;letter-spacing:.18em;color:#82A39B;}'
                '.hero-num{font-family:"DDIN",sans-serif;font-size:74px;font-weight:700;color:#FAF8F5;line-height:1;margin-top:10px;}'
                '.hero-num.warm{color:#E08C63;}'
                '.hero-desc{font-size:16px;color:#B8CEC8;margin-top:10px;}'
                '.hero-div{width:350px;height:1px;background:#1E5A50;margin:44px 0;}'
                '</style></head><body><div class="stage" data-layout="cover" style="background:#0B2E29">'
                '<div class="hero-bg" data-bg></div>'
                '<div class="hero-side"></div>'
                '<div class="hero-top"></div>'
                '<div class="hero-pill">2026 ENERGY DIGITAL PLATFORM</div>'
                '<div class="hero-title">新型电力系统<br>全域数智感知平台</div>'
                '<div class="hero-bar"></div>'
                '<div class="hero-sub">从源网荷储毫秒级感知到 AI 辅助调度决策，构建安全高效的零碳电网底座</div>'
                '<div style="position:absolute;right:70px;top:220px;width:350px">'
                '<div class="hero-stat-lbl">TELEMETRY AVAILABILITY</div>'
                '<div class="hero-num">99.98%</div><div class="hero-desc">主网遥测在线可用率</div>'
                '<div class="hero-div"></div>'
                '<div class="hero-stat-lbl">STORAGE ARBITRAGE LIFT</div>'
                '<div class="hero-num warm">+18.5%</div><div class="hero-desc">储能峰谷套利综合收益提升</div>'
                '</div>'
                '<div class="hero-meta">智汇能源科技 · 年度产品与架构汇报 · 2026</div>'
                '</div></body></html>',
                encoding='utf-8',
            )

            # 3. Shallow JSON covering all 10 Golden Structural Families
            outline = {
                'skin': 'l2',
                'tone': 'light',
                'brand': '智汇能源',
                'meta': '2026 产品方案',
                'pages': [
                    {
                        'no': 1, 'relation': 'cover', 'mode': 'hero',
                        'title': '新型电力系统全域数智感知平台',
                        'lead': '从源网荷储毫秒级感知到 AI 辅助调度决策',
                    },
                    {
                        'no': 2, 'relation': 'agenda',
                        'title': '汇报目录',
                        'items': [
                            '核心能力矩阵：源网荷储全链路数字化覆盖',
                            '平台实景展示：省地县三级全域运行态势',
                            '分层架构与演进：四层解耦与三阶段落地',
                            '量化指标与收益：投运前后多维成效验证',
                        ],
                    },
                    {
                        'no': 3, 'relation': 'parallel', 'variant': '2x2',
                        'title': '四大核心能力构建全域电网感知底座',
                        'lead': '覆盖发电侧预测、电网侧遥测、储能侧调频与负荷侧柔性响应',
                        'icons': ['smart_grid', 'wind_turbine', 'energy_storage', 'solar_panel'],
                        'items': [
                            '全域遥测感知：兼容 50+ 工业规约，边缘采集端到端延迟低于 200ms',
                            '新能源功率预测：融合气象大模型，超短期风电预测准确率达 94.6%',
                            '储能优化调度：毫秒级一次调频响应，峰谷套利综合收益提升 18.5%',
                            '分布式光伏群控：百万级逆变器协同调节，区域弃光率压降至 1.2%',
                        ],
                    },
                    {
                        'no': 4, 'relation': 'showcase', 'variant': 'img-right',
                        'title': '全域态势监控大屏实现一屏统管',
                        'lead': '真实生产系统界面直观呈现省地县三级实时负荷与异常闭环',
                        'images': [{'path': 'ingest/media/dashboard.png', 'alt': '全域监控大屏'}],
                        'icons': ['monitor', 'analytics', 'lightning'],
                        'items': [
                            '全景态势可视：毫秒刷新全网 12 万台终端在线状态与潮流分布',
                            '智能异常预警：AI 自动识别越限与谐波异常并触发工单派发',
                            '闭环联动处置：从告警定位到策略下发全链路平均耗时缩短至 3 分钟',
                        ],
                    },
                    {
                        'no': 5, 'relation': 'sequence',
                        'title': '四阶段平滑演进确保业务零中断上线',
                        'lead': '按 12 周标准交付周期，从试点接入平稳扩展至全省推广',
                        'icons': ['plug', 'database', 'ai_chip', 'shield'],
                        'items': [
                            '第 1-3 周 协议接入：完成变电站与储能场站边缘网关部署与联调',
                            '第 4-6 周 数据治理：打通主网与配网时序数据湖，建立统一物模型',
                            '第 7-9 周 智能调度：上线负荷预测与储能充放电优化策略引擎',
                            '第 10-12 周 全面投运：通过等保三级验收并切换至 7x24 生产值守',
                        ],
                    },
                    {
                        'no': 6, 'relation': 'hierarchy',
                        'title': '四层全解耦技术架构支撑高并发扩展',
                        'lead': '每层独立演进与弹性扩缩容，兼容国产化信创软硬件生态',
                        'icons': ['server', 'database', 'cpu', 'dashboard'],
                        'items': [
                            '业务应用层：态势大屏、精准调度、能效诊断、移动端巡检四大应用',
                            '智能算法层：时序预测模型、强化学习调频策略、设备故障知识图谱',
                            '数据中台层：亿级测点时序数据库、实时流计算与统一资产主数据',
                            '边端感知层：多协议边缘网关、国产安全芯片与毫秒级断网续传引擎',
                        ],
                    },
                    {
                        'no': 7, 'relation': 'table',
                        'title': '三大典型场站试点投运核心指标对比',
                        'lead': '上线 90 天实测数据验证，响应速度与消纳能力均显著达标',
                        'table': {
                            'header': True,
                            'rows': [
                                ['试点场站', '装机容量', '预测准确率', '响应延迟', '年增收益'],
                                ['华东风电基地', '320 MW', '94.8%', '145 ms', '480 万元'],
                                ['西北光储一体站', '180 MW', '95.2%', '112 ms', '360 万元'],
                                ['南方工业微电网', '85 MW', '93.6%', '98 ms', '215 万元'],
                            ],
                        },
                    },
                    {
                        'no': 8, 'relation': 'data',
                        'title': '2023–2026 平台接入容量与消纳率持续跃升',
                        'lead': '伴随新能源装机倍增，系统智能调度使绿电消纳率稳步突破 98%',
                        'items': [
                            '接入规模 4 倍增长：从 1.2 GW 跃升至 5.4 GW，支撑全省主力场站',
                            '绿电消纳率提升 5.6pt：弃风弃光损失每年减少超 1.4 亿千瓦时',
                            '调度自动化率 96%：大幅降低值班调度员人工干预负荷',
                        ],
                        'chart': {
                            'type': 'combo',
                            'categories': ['2023', '2024', '2025', '2026E'],
                            'series': [{'name': '接入容量(GW)', 'values': [1.2, 2.3, 3.8, 5.4]}],
                            'secondary_series': [{'name': '消纳率(%)', 'values': [92.8, 95.1, 97.2, 98.4]}],
                            'unit': 'GW',
                        },
                    },
                    {
                        'no': 9, 'relation': 'statement',
                        'title': '单省年均创造直接经济与减碳双重价值',
                        'lead': '基于 2025 年度已投运 14 个地市真实结算口径核算',
                        'stat': '1.86亿',
                        'items': [
                            '直接经济收益：峰谷套利与考核减免合计 1.86 亿元/年',
                            '碳排放削减：年均多消纳绿电折合减排 CO2 约 28 万吨',
                            '投资回收期：标准省级项目平均 14 个月即可收回软硬件投入',
                        ],
                    },
                    {
                        'no': 10, 'relation': 'closing',
                        'title': '感谢聆听 · 欢迎交流',
                    },
                ],
            }
            (deck / 'outline.json').write_text(json.dumps(outline, ensure_ascii=False, indent=2), encoding='utf-8')

            # Stage 1: init
            p_init = subprocess.run(
                [sys.executable, str(SCRIPTS / 'ds_run.py'), '--deck', str(deck), '--stage', 'init'],
                capture_output=True, text=True,
            )
            self.assertEqual(p_init.returncode, 0, f'init failed: {p_init.stdout}\n{p_init.stderr}')

            # Stage 2: rep (must exit with code 2 to pause for user approval!)
            p_rep = subprocess.run(
                [sys.executable, str(SCRIPTS / 'ds_run.py'), '--deck', str(deck), '--stage', 'rep', '--rep-pages', '1,3,4'],
                capture_output=True, text=True,
            )
            self.assertEqual(p_rep.returncode, 2, f'rep expected code 2, got {p_rep.returncode}: {p_rep.stdout}\n{p_rep.stderr}')
            self.assertTrue((deck / 'build' / 'representative.pptx').exists())

            # Record real user approvals via project_decisions.py (in isolated test fixture)
            for cmd in (
                [sys.executable, str(SCRIPTS / 'project_decisions.py'), 'design-entry',
                 '--deck', str(deck), '--mode', 'custom', '--target', 'l2-energy-platform',
                 '--authority', 'user-choice', '--evidence', 'test fixture: custom l2 design',
                 '--workflow', 'one-version', '--reference-policy', 'none', '--task-type', 'generate'],
                [sys.executable, str(SCRIPTS / 'project_decisions.py'), 'outline',
                 '--deck', str(deck), '--visuals', 'no',
                 '--visuals-evidence', 'test fixture: use existing dashboard screenshot only',
                 '--note', 'test fixture: outline approved'],
                [sys.executable, str(SCRIPTS / 'project_decisions.py'), 'image-policy',
                 '--deck', str(deck), '--generate', 'no',
                 '--note', 'test fixture: no generated images'],
                [sys.executable, str(SCRIPTS / 'project_decisions.py'), 'representative',
                 '--deck', str(deck), '--decision', 'approve',
                 '--sample-decision', 'not-needed', '--layout-checked',
                 '--note', 'test fixture rep approved'],
            ):
                r_dec = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(r_dec.returncode, 0, f'decision cmd failed: {cmd}\n{r_dec.stdout}\n{r_dec.stderr}')

            # Stage 3: full (renders all 10 slides, preserves hero/01.html, runs lint + visual_qa hard + build_deck + verify-pptx + real_render + contact_sheet + lite gate!)
            # On Windows, GDI splits multi-weight OTF families so LibreOffice cannot resolve Alibaba PuHuiTi 3.0; use --safe-font natively.
            full_cmd = [sys.executable, str(SCRIPTS / 'ds_run.py'), '--deck', str(deck), '--stage', 'full']
            if sys.platform == 'win32':
                full_cmd.append('--safe-font')
            p_full = subprocess.run(full_cmd, capture_output=True, text=True)
            self.assertEqual(p_full.returncode, 0, f'full failed ({p_full.returncode}):\nSTDOUT:\n{p_full.stdout}\nSTDERR:\n{p_full.stderr}')
            self.assertTrue((deck / f'{deck.name}.pptx').exists())
            sheets = sorted((deck / 'build' / 'sheets').glob('*.png'))
            self.assertTrue(len(sheets) >= 1, 'Expected 3x3 contact sheet PNGs in build/sheets')
            # Verify hero/01.html was preserved (not overwritten by generic cover)
            html01 = (deck / 'slides' / '01.html').read_text(encoding='utf-8')
            self.assertIn('2026 ENERGY DIGITAL PLATFORM', html01)
            # Verify semantic icons were injected into cards / feature-split / steps / hierarchy
            html03 = (deck / 'slides' / '03.html').read_text(encoding='utf-8')
            self.assertIn('data-icon="1"', html03)
            self.assertIn('智汇能源', html03)
        finally:
            if tmp_ctx is not None:
                tmp_ctx.cleanup()


if __name__ == '__main__':
    unittest.main(verbosity=2)
