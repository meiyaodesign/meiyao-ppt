#!/usr/bin/env python3
"""Schema contract fuzz tests: catch str/dict/list/None type-mismatch crashes across plan_lite, workflow_state, render_plan, and check_numbers."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import plan_lite
import render_plan
import workflow_state


class TestSchemaContractFuzz(unittest.TestCase):
    def test_outline_md_with_notes_and_all_fields_renders_cleanly(self):
        md = """
skin: l5
brand: FuzzBrand
meta: 2026 测试

## 1. 封面标题
relation: cover
lead: 含竖线 | 与冒号：测试副标题
notes: 封面口播备注（字符串形态）

## 2. 目录
relation: agenda
notes: 目录页口播备注
- 01 背景与痛点
- 02 核心能力

## 3. 核心能力
relation: parallel
icons: smart_grid, monitor, shield
notes: 能力页字符串备注
- 能力一：支持多协议接入，延迟 < 100ms
- 能力二：全链路监控告警 | 自动派单
- 能力三：安全合规与审计

## 4. 四层架构
relation: hierarchy
notes: 架构页字符串备注
- 应用层：大屏、后台、移动端
- 支撑层：地图、视频、消息
- 数据层：时序库、关系库
- 感知层：终端、网关

## 5. 四步闭环
relation: sequence
notes: 闭环页字符串备注
- 下发：选择场景与任务
- 监控：实时刷新运行状态
- 追踪：轨迹与告警联动
- 复盘：评分统计与报告

## 6. 致谢
relation: closing
notes: 收尾备注
"""
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'fuzz_md'
            deck.mkdir()
            (deck / 'outline.md').write_text(md, encoding='utf-8')
            plan = plan_lite.normalize_deck(deck, deck / 'outline.md')
            snap = workflow_state.snapshot(plan)
            self.assertEqual(len(snap['pages']), 6)
            out_dir = deck / 'slides'
            rp = subprocess.run(
                [sys.executable, str(SCRIPTS / 'render_plan.py'), str(deck / 'plan' / 'plan.json'), '--out', str(out_dir)],
                capture_output=True, text=True,
            )
            self.assertEqual(rp.returncode, 0, rp.stdout + rp.stderr)
            self.assertEqual(len(list(out_dir.glob('*.html'))), 6)

    def test_mixed_type_plan_json_fuzz(self):
        """Feed mixed str/list/dict/None variants into plan_lite -> workflow_state -> render_plan -> check_numbers."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'fuzz_json'
            media_dir = deck / 'ingest' / 'media'
            media_dir.mkdir(parents=True)
            Image.new('RGB', (640, 400), '#0E6B5E').save(media_dir / 'shot.png')

            outline = {
                'skin': 'l5',
                'brand': 'FuzzCo',
                'pages': [
                    {
                        'no': 1, 'relation': 'cover', 'title': '混合类型模糊测试',
                        'lead': ['列表导语第一行', '列表导语第二行'],
                        'notes': None,
                    },
                    {
                        'no': 2, 'relation': 'parallel', 'title': '字符串 items 与 notes',
                        'lead': None,
                        'notes': '字符串备注内容',
                        'icons': 'monitor, shield, database',
                        'items': ['要点一：2026 年增长 35%', '要点二：延迟低于 120ms', '要点三：覆盖 5 座基地'],
                    },
                    {
                        'no': 3, 'relation': 'showcase', 'title': '字符串 images 列表',
                        'lead': '大屏展示导语',
                        'notes': {'script': '字典形态备注', 'dropped': ['额外口播'], 'trace': ['PRD#3']},
                        'images': ['ingest/media/shot.png'],
                        'items': [{'text': '亮点一：实时可视'}, {'text': '亮点二：自动告警'}],
                    },
                    {
                        'no': 4, 'layout': 'bullets', 'title': '列表形态 notes 与空 items',
                        'lead': '纯导语兜底测试',
                        'notes': ['列表备注A', '列表备注B'],
                        'items': None,
                    },
                    {
                        'no': 5, 'relation': 'statement', 'title': '大数字指标页',
                        'stat': '99.8%',
                        'lead': '全年在线可用率',
                        'notes': '',
                        'items': ['主网可用率 99.8%', '平均响应 120ms'],
                    },
                ],
            }
            (deck / 'outline.json').write_text(json.dumps(outline, ensure_ascii=False), encoding='utf-8')
            plan = plan_lite.normalize_deck(deck, deck / 'outline.json')
            snap = workflow_state.snapshot(plan)
            self.assertEqual(len(snap['pages']), 5)

            out_dir = deck / 'slides'
            rp = subprocess.run(
                [sys.executable, str(SCRIPTS / 'render_plan.py'), str(deck / 'plan' / 'plan.json'),
                 '--out', str(out_dir), '--media', str(media_dir)],
                capture_output=True, text=True,
            )
            self.assertEqual(rp.returncode, 0, rp.stdout + rp.stderr)
            self.assertEqual(len(list(out_dir.glob('*.html'))), 5)

            # Also run check_numbers.py on the fuzzed plan.json
            cn = subprocess.run(
                [sys.executable, str(SCRIPTS / 'check_numbers.py'), str(deck / 'plan' / 'plan.json'),
                 '--out', str(deck / 'build' / 'numbers.md')],
                capture_output=True, text=True,
            )
            self.assertEqual(cn.returncode, 0, cn.stdout + cn.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
