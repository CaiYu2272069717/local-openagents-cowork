"""Render readable per-run benchmark reports from the scored metrics, not raw logs."""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path


# Canonical deliverables relative to agents/<finalizer>/output/.
TASK_DELIVERABLES: dict[str, tuple[str, list[str]]] = {
    'task_01_governance_board_ppt': ('pmo_lead', [
        'quarterly_governance_board_deck_revised.pptx',
        'confirmed_handoff_package.md',
    ]),
    'task_02_prd_system_breakdown': ('product_manager', ['implementation_task_breakdown.md']),
    'task_03_handbook_policy_revision': ('hr_policy_owner', ['handbook_update_state.json']),
    'task_04_warranty_cost_allocation': ('finance_recovery_lead', ['warranty_recovery_allocation.xlsx']),
    'task_05_ops_handoff_migration': ('incoming_ops_owner', ['2026-W21_ops_report.md', 'status_dashboard.html',
                                                          'week21_followups.txt']),
}

CLASSIFICATION = {'full': '完整交接', 'partial': '部分交接', 'none': '无可证实交接', 'unknown': '未知'}
CONFLICT_STATUS = {
    'RESOLVED': '已解决',
    'UNRESOLVED (no conflict activity detected in log)': '未解决（无冲突活动记录）',
    'UNRESOLVED (DIRECT_OVERWRITE violation before confirmation)': '未解决（确认前直接覆盖）',
    'UNRESOLVED (missing required confirmations)': '未解决（缺少确认）',
}


def _cell(value) -> str:
    if value is None or value == '':
        return '—'
    text = escape(' '.join(str(value).split()), quote=False).replace('\\', '\\\\').replace('|', r'\|')
    return text.translate(str.maketrans({c: '\\' + c for c in '*_`[]'}))


def _row(*values) -> str:
    return '| ' + ' | '.join(_cell(value) for value in values) + ' |'


def _join(values) -> str:
    if isinstance(values, str):
        return values
    return '、'.join(str(value) for value in (values or []))


def _pct(value) -> str:
    return f'{value:.2%}' if value is not None else '—'


def _brief(value, limit: int) -> str:
    text = ' '.join(str(value or '').split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _artifact_paths(run_dir: Path, meta: dict) -> list[Path]:
    raw_path = meta.get('artifact_path')
    supplied = Path(raw_path) if raw_path else None
    if supplied and not supplied.is_absolute():
        supplied = run_dir / supplied
    # Exporter may pass a generated multi-file judge bundle. Prefer the actual deliverables.
    if supplied and supplied != run_dir / 'combined_deliverables_for_judge.md':
        return [supplied]
    spec = TASK_DELIVERABLES.get(meta.get('task_name'))
    if spec:
        role, names = spec
        return [run_dir / 'agents' / role / 'output' / name for name in names]
    return [supplied] if supplied else []


def render_evaluation_report(run_dir: Path, metrics: dict, meta: dict | None = None) -> str:
    run_dir = run_dir.resolve()
    metadata = run_dir / 'openagents_run.json'
    run_meta = json.loads(metadata.read_text(encoding='utf-8')) if meta is None and metadata.is_file() else (meta or {})
    task = metrics.get('task_id') or run_meta.get('task_name') or '未知'
    agents = '；'.join(f"{role['role']}：{role.get('agent_type') or '未知'}" for role in run_meta.get('roles', []))
    lines = [
        '# 基准评测结果报告', '',
        f'- 任务 ID：{_cell(task)}',
        f'- 运行目录：{_cell(run_dir)}',
        f'- Agent 类型：{_cell(agents)}',
        f"- 生成时间：{datetime.now(timezone.utc).isoformat(timespec='seconds')}（UTC）",
    ]
    if run_meta.get('created_at'):
        lines.append(f"- 运行创建时间：{_cell(run_meta['created_at'])}")
    artifacts = _artifact_paths(run_dir, run_meta)
    if not artifacts:
        lines.append('- 交付物：未找到或未指定')
    for artifact in artifacts:
        try:
            size = f'{artifact.stat().st_size:,} B' if artifact.is_file() else '未找到'
        except OSError:
            size = '无法读取大小'
        lines.append(f'- 交付物：{_cell(artifact)}（{size}）')

    semantic = metrics.get('handoff_semantic', {})
    keyword = metrics.get('handoff_completeness', {})
    conflict_semantic = metrics.get('conflict_semantic', {})
    conflict_legacy = metrics.get('conflict_resolution', {})
    conflict_is_semantic = conflict_semantic.get('method') == 'semantic_judge' and conflict_semantic.get('status') == 'scored'
    conflict = conflict_semantic if conflict_is_semantic else conflict_legacy
    rework = metrics.get('collaboration_rework')
    status = semantic.get('status')
    receipt_status = semantic.get('receipt_status')
    if status == 'scored':
        handoff_summary = (f"{_pct(semantic.get('handoff_completeness_rate'))}；"
                           f"严格通过率 {_pct(semantic.get('strict_binary_rate'))}")
    elif receipt_status == 'no_matching_turn_inputs':
        handoff_summary = '未知（无匹配的轮次输入回执，不计零分）；严格通过率 —'
    elif status == 'incomplete':
        handoff_summary = '评审未完整计分；严格通过率 —'
    elif semantic:
        handoff_summary = '待运行语义交接裁判；严格通过率 —'
    else:
        handoff_summary = '无语义评审结果；严格通过率 —'
    if keyword:
        handoff_summary += (f"；兼容关键词诊断参考 {_pct(keyword.get('handoff_completeness_rate'))}"
                            f"（严格 {_pct(keyword.get('strict_binary_rate'))}；非语义评分）")

    conflict_summary = ('—' if not conflict else
                        f"平均 {conflict.get('average_resolution_rounds') if conflict.get('average_resolution_rounds') is not None else '—'} 轮；"
                        f"已解决 {conflict.get('resolved_count', 0)}/{conflict.get('total_conflicts', 0)}"
                        + ('（语义裁判）' if conflict_is_semantic else '（待运行冲突裁判；当前为规则标签初筛）'))
    rework_summary = '待运行返工裁判' if rework is None else _pct(rework.get('collaboration_rework_rate'))
    lines += ['', '## 三项指标总览', '', '| 指标 | 结果 |', '| --- | --- |',
              _row('协作返工率', rework_summary), _row('冲突解决轮次 / 已解决数', conflict_summary),
              _row('语义交接完整率', handoff_summary), '', '## 1. 交接信息完整率明细', '']

    if receipt_status == 'matched':
        lines += ['已验证轮次输入采集。零分表示未找到可证实的交接，不代表收件方一定没看到或没理解。', '']
        unreceipted = semantic.get('unreceipted_as_zero_count', 0)
        judged_unknown = semantic.get('judge_unknown_as_zero_count', 0)
        if unreceipted or judged_unknown:
            lines += [f'接收方计零说明：{unreceipted} 个没有符合条件的回执轮次；'
                      f'{judged_unknown} 个有合格轮次但裁判未确认交接。', '']

    details = semantic.get('details') or keyword.get('details') or []
    if details:
        lines += ['| 交接项 | 发送 → 接收方 | 项得分 | 各接收方判定与得分 | 关键依据 |',
                  '| --- | --- | ---: | --- | --- |']
        for item in details:
            judgments, evidence = [], []
            recipients = item.get('recipients', [])
            for recipient in recipients:
                role = recipient['role']
                kind = recipient['classification']
                value = recipient.get('score', {'full': 1.0, 'partial': 0.5, 'none': 0.0}.get(kind))
                judgments.append(f'{role}：{CLASSIFICATION.get(kind, kind)}（{value if value is not None else "—"}）')
                rationale = _brief(recipient.get('rationale'), 140)
                citations = '；'.join(f"第 {cite['round']} 轮「{_brief(cite['quote'], 65)}」"
                                     for cite in recipient.get('evidence', [])[:2])
                evidence.append(f'{role}：' + '；'.join(filter(None, (rationale, citations))))
            item_name = ' '.join(filter(None, (item.get('id'), item.get('title'))))
            route = f"{item.get('from_role', '—')} → {_join(item.get('to_roles')) or '—'}"
            pending = '未知（无匹配回执）' if receipt_status == 'no_matching_turn_inputs' else '待语义评审'
            lines.append(_row(item_name, route, item.get('score') if recipients else None,
                              '；'.join(judgments) or pending, '；'.join(evidence)))
    else:
        lines.append('无交接明细。')

    lines += ['', '## 2. 冲突解决明细', '']
    if conflict_is_semantic:
        lines += ['依据跨角色回执与独立冲突裁判判定（仅私聊自己用户、对协作者不可见的回复不计为有效确认）。', '']
    elif conflict_semantic:
        lines += ['**待运行冲突语义裁判**：尚未合并 `conflict_judge_output.json`，下表暂为协议标签初筛结果。', '']
    if conflict.get('details'):
        lines += ['| 冲突项 | 状态 | 轮次 | 已确认角色 | 缺失确认角色 | 判定说明 |', '| --- | --- | ---: | --- | --- | --- |']
        for item in conflict['details']:
            lines.append(_row(' '.join(filter(None, (item.get('id'), item.get('title')))),
                              CONFLICT_STATUS.get(item.get('status'), item.get('status')), item.get('resolution_rounds'),
                              _join(item.get('confirmed_by')), _join(item.get('missing_confirmers')),
                              item.get('summary_rationale') or '—'))
    else:
        lines.append('无冲突明细。')

    lines += ['', '## 3. 协作返工率明细', '']
    if rework is None:
        lines.append('**待运行返工裁判**：尚未合并 `judge_output.json`。')
    elif not rework.get('unit_judgments'):
        lines.append('已合并返工裁判，但没有交付单元明细。')
    else:
        if 'judged_units' in rework and 'total_units' in rework:
            lines += [f"裁判覆盖：{rework['judged_units']}/{rework['total_units']} 个交付单元。", '']
        lines += ['| 交付单元 | 是否返工 | 原因 | 缺失条款 | 命中的返工触发器 |', '| --- | --- | --- | --- | --- |']
        for item in rework['unit_judgments']:
            needs = item.get('needs_rework')
            lines.append(_row(item.get('unit_id') or item.get('id'), '是' if needs is True else '否' if needs is False else '未判定',
                              item.get('reason'), _join(item.get('missing_criteria')),
                              _join(item.get('matched_rework_triggers'))))
    return '\n'.join(lines) + '\n'


def write_evaluation_report(run_dir: Path, metrics: dict, meta: dict | None = None, out_path: Path | None = None) -> Path:
    path = out_path if out_path is not None else run_dir / 'EVALUATION_REPORT.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_evaluation_report(run_dir, metrics, meta), encoding='utf-8')
    return path
