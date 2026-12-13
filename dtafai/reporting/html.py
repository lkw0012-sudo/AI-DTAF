"""reporting / html responsibilities for the local DTAFAI workflow."""
from __future__ import annotations
from dtafai.config import FEASIBILITY_SUMMARY, FEASIBILITY_RESULT

from pathlib import Path
from typing import Dict, List, Optional, Any
import html
import os
import re
import shutil
import subprocess
from dtafai.config import FINAL_REPORT_FILENAME
from dtafai.pipeline.dtv import get_current_4r_target_level_for_dtv
from dtafai.pipeline.fourr_planning import extract_fourr_action_rows, fourr_level_rank
from dtafai.utils.evidence import coerce_preferred_text, normalize_ws
from dtafai.utils.files import read_json, read_text, write_text

def extract_html_body_content(doc: str) -> str:
    m = re.search(r"<body[^>]*>(.*)</body>", str(doc or ""), flags=re.I | re.S)
    return m.group(1).strip() if m else str(doc or "")


def md_inline(text: str) -> str:
    s = html.escape(str(text or ""))
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    return s


def md_table_to_html(lines: List[str]) -> str:
    rows: List[List[str]] = []
    for line in lines:
        line = line.strip()
        if not line.startswith('|'):
            continue
        rows.append([md_inline(x.strip()) for x in line.strip('|').split('|')])
    if not rows:
        return ''
    headers = rows[0]
    body = rows[1:]
    if len(rows) >= 2:
        sep = ''.join(rows[1]).replace(' ', '')
        if sep and set(sep) <= {'-', ':'}:
            body = rows[2:]
    out = ['<div class="table-wrap"><table>', '<thead><tr>']
    out.extend(f'<th>{h}</th>' for h in headers)
    out.extend(['</tr></thead>', '<tbody>'])
    for row in body:
        out.append('<tr>' + ''.join(f'<td>{c}</td>' for c in row) + '</tr>')
    out.extend(['</tbody></table></div>'])
    return '\n'.join(out)


def markdown_to_html_simple(md: str) -> str:
    lines = str(md or '').splitlines()
    out: List[str] = []
    para: List[str] = []
    ul_open = False
    ol_open = False
    code_open = False
    code_lines: List[str] = []
    i = 0

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append(f"<p>{md_inline(' '.join(x.strip() for x in para))}</p>")
            para = []

    def close_lists() -> None:
        nonlocal ul_open, ol_open
        if ul_open:
            out.append('</ul>')
            ul_open = False
        if ol_open:
            out.append('</ol>')
            ol_open = False

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith('```'):
            flush_para(); close_lists()
            if code_open:
                out.append('<pre><code>' + html.escape('\n'.join(code_lines)) + '</code></pre>')
                code_lines = []
                code_open = False
            else:
                code_open = True
            i += 1
            continue
        if code_open:
            code_lines.append(line)
            i += 1
            continue
        if stripped.startswith('|'):
            flush_para(); close_lists()
            table_lines: List[str] = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                table_lines.append(lines[i])
                i += 1
            out.append(md_table_to_html(table_lines))
            continue
        if not stripped:
            flush_para(); close_lists(); i += 1; continue
        m = re.match(r'^(#{1,6})\s+(.*)$', stripped)
        if m:
            flush_para(); close_lists()
            level = len(m.group(1))
            out.append(f'<h{level}>{md_inline(m.group(2))}</h{level}>')
            i += 1
            continue
        if re.match(r'^[-*]\s+', stripped):
            flush_para()
            if ol_open:
                out.append('</ol>'); ol_open = False
            if not ul_open:
                out.append('<ul>'); ul_open = True
            item = re.sub(r'^[-*]\s+', '', stripped)
            out.append(f'<li>{md_inline(item)}</li>')
            i += 1
            continue
        if re.match(r'^\d+\.\s+', stripped):
            flush_para()
            if ul_open:
                out.append('</ul>'); ul_open = False
            if not ol_open:
                out.append('<ol>'); ol_open = True
            item = re.sub(r'^\d+\.\s+', '', stripped)
            out.append(f'<li>{md_inline(item)}</li>')
            i += 1
            continue
        if stripped in {'---', '***'}:
            flush_para(); close_lists(); out.append('<hr/>'); i += 1; continue
        para.append(stripped)
        i += 1
    flush_para(); close_lists()
    if code_open:
        out.append('<pre><code>' + html.escape('\n'.join(code_lines)) + '</code></pre>')
    return '\n'.join(out)


def load_json_if_exists(path: Optional[Path]) -> Dict[str, Any]:
    if path is None or not path.exists():
        return {}
    try:
        data = read_json(path)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def supporting_file_rows(outdir: Path, dtaf_outdir: Optional[Path], fourr_outdir: Optional[Path], fours_outdir: Optional[Path], dtv_outdir: Optional[Path]) -> List[tuple[str, str]]:
    rows: List[tuple[str, str]] = []
    base_files = [
        ('Step 0 use-case suitability', 'step0_use_case_suitability.md'),
        ('Step 1 business requirements', 'step1_business_requirements.md'),
        ('Step 2 capability selector', 'step2_capability_selector.md'),
        ('Step 3 capability deep dives', 'step3_capability_deep_dives.md'),
        ('Capability priorities', 'priorities.json'),
        ('Deterministic CPT table', 'step4_cpt_table.html'),
        ('Run log', 'run_log.jsonl'),
    ]
    for label, rel in base_files:
        if (outdir / rel).exists():
            rows.append((label, rel))
    def add_optional(label: str, path: Optional[Path]) -> None:
        if path is None or not path.exists():
            return
        try:
            rel = path.relative_to(outdir).as_posix()
        except Exception:
            rel = path.name
        rows.append((label, rel))
    if fourr_outdir is not None:
        add_optional('4R assessment summary', fourr_outdir / '4r_assessment_summary.md')
        add_optional('4R assessment result', fourr_outdir / '4r_assessment_result.json')
    if fours_outdir is not None:
        add_optional('4S assessment summary', fours_outdir / '4s_assessment_summary.md')
        add_optional('4S assessment result', fours_outdir / '4s_assessment_result.json')
    if dtv_outdir is not None:
        add_optional('DTV assessment summary', dtv_outdir / 'dtv_assessment_summary.md')
        add_optional('DTV assessment result', dtv_outdir / 'dtv_assessment_result.json')
    return rows


def build_overview_cards_html(fourr_result: Dict[str, Any], fours_result: Dict[str, Any], dtv_result: Dict[str, Any], dtaf_data: Dict[str, Any]) -> str:
    cards: List[str] = []
    if fourr_result:
        cards.append(
            '<div class="card">'
            '<h3>4R Build Target</h3>'
            f'<p><strong>Recommended target:</strong> {html.escape(str(fourr_result.get("recommended_target_level", "")))} {html.escape(str(fourr_result.get("recommended_target_name", "")))}</p>'
            f'<p><strong>Current evidence baseline:</strong> {html.escape(str(fourr_result.get("current_supported_target_level", "")))} {html.escape(str(fourr_result.get("current_supported_target_name", "")))}</p>'
            f'<p><strong>Near-term next:</strong> {html.escape(str(fourr_result.get("near_term_next_target_level", "")))} {html.escape(str(fourr_result.get("near_term_next_target_name", "")))}</p>'
            f'<p>{html.escape(str(fourr_result.get("planning_summary", "")))}</p>'
            '</div>'
        )
    if fours_result:
        cards.append(
            '<div class="card">'
            '<h3>4S Simulation Guidance</h3>'
            f'<p><strong>4S classification:</strong> {html.escape(str(fours_result.get("recommended_4s_level", "")))} {html.escape(str(fours_result.get("recommended_4s_name", "")))}</p>'
            '<p><strong>Requirement mapping:</strong> See the 4R-to-4S simulation mapping section below.</p>'
            f'<p>{html.escape(str(fours_result.get("reason", "")))}</p>'
            '</div>'
        )
    if dtv_result:
        cards.append(
            '<div class="card">'
            '<h3>DTV Trust Guidance</h3>'
            f'<p>{html.escape(str(dtv_result.get("section2_dtv_role_for_this_use_case", "")))}</p>'
            '</div>'
        )
    return '<div class="card-grid">' + '\n'.join(cards) + '</div>' if cards else ''


def report_clean_markdown_text(text: Any) -> str:
    s = normalize_ws(coerce_preferred_text(text))
    if not s:
        return ""
    s = re.sub(r"^#+\s*", "", s)
    s = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    return s.strip(" :-*")


def report_first_sentence(text: Any, max_chars: int = 260) -> str:
    s = report_clean_markdown_text(text)
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars].rstrip()
    last = max(cut.rfind(". "), cut.rfind("; "), cut.rfind(", "))
    if last > 80:
        return cut[:last + 1].rstrip()
    return cut.rstrip(" ,;:.") + "..."


def report_dedupe_items(items: List[Any], limit: int = 4) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in items:
        text = report_clean_markdown_text(item)
        if not text:
            continue
        key = re.sub(r"\W+", " ", text.lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def report_list_html(items: List[Any], limit: int = 4, empty: str = "Not specified in this run.") -> str:
    clean = report_dedupe_items(items, limit=limit)
    if not clean:
        return f'<p class="small">{html.escape(empty)}</p>'
    return '<ul class="compact-list">' + ''.join(f'<li>{md_inline(x)}</li>' for x in clean) + '</ul>'


def report_source_link(outdir: Path, rel: str, label: str) -> str:
    path = outdir / rel
    link_rel = rel
    if not path.exists():
        matches = sorted(outdir.rglob(Path(rel).name)) if outdir.exists() else []
        if matches:
            path = matches[0]
            try:
                link_rel = path.relative_to(outdir).as_posix()
            except Exception:
                link_rel = path.name
    return f'<a href="{html.escape(link_rel)}">{html.escape(label)}</a>' if path.exists() else ''


def report_action_category_rank(text: str) -> int:
    low = text.lower()
    if any(k in low for k in ["scope", "purpose", "boundary", "stakeholder", "decision"]):
        return 0
    if any(k in low for k in ["data", "source", "variable", "schema", "field", "timestamp", "quality", "record"]):
        return 1
    if any(k in low for k in ["integration", "interface", "api", "stream", "sync", "connection"]):
        return 2
    if any(k in low for k in ["model", "representation", "mapping", "state", "entity"]):
        return 3
    if any(k in low for k in ["replication", "compare", "calibration", "deviation", "simulation"]):
        return 4
    if any(k in low for k in ["predict", "forecast", "what-if", "scenario"]):
        return 5
    if any(k in low for k in ["recommend", "optim", "control", "objective", "autonomous", "prescrib"]):
        return 6
    if any(k in low for k in ["verify", "validate", "test", "evidence", "acceptance"]):
        return 7
    return 8


def report_order_action_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    indexed = []
    for idx, row in enumerate(rows):
        title = normalize_ws(row.get("action_item", ""))
        what = normalize_ws(row.get("what_to_do", ""))
        indexed.append((fourr_level_rank(row.get("fourr_level", "")), report_action_category_rank(f"{title} {what}"), idx, row))
    return [row for _, _, _, row in sorted(indexed, key=lambda x: (x[0], x[1], x[2]))]


def build_tailored_action_items_html(fourr_result: Dict[str, Any], outdir: Path, max_rows: int = 12) -> str:
    if not fourr_result:
        return ''
    target_level = str(fourr_result.get("recommended_target_level") or get_current_4r_target_level_for_dtv(fourr_result)).strip()
    rows = report_order_action_rows(extract_fourr_action_rows(fourr_result, max_level=target_level))
    if not rows:
        return ''
    rows = rows[:max_rows]
    source = report_source_link(outdir, '4r_assessment_summary.md', 'full 4R assessment')
    source_note = f' Source: {source}.' if source else ''
    body = []
    body.append('<div class="table-wrap"><table class="report-table"><thead><tr><th>#</th><th>4R Level</th><th>Action Item</th><th>System Requirement</th><th>Use-Case Example</th><th>Evidence or Success Check</th></tr></thead><tbody>')
    for i, row in enumerate(rows, 1):
        requirement = report_first_sentence(row.get("what_to_do", ""), 320)
        example = report_first_sentence(row.get("use_case_specific_example", ""), 240)
        evidence_bits = [
            report_first_sentence(row.get("expected_output_or_evidence", ""), 240),
            report_first_sentence(row.get("dependencies_or_gaps", ""), 200),
        ]
        evidence = " ".join(x for x in evidence_bits if x).strip()
        body.append(
            '<tr>'
            f'<td>{i}</td>'
            f'<td>{html.escape(str(row.get("fourr_level", "")))}</td>'
            f'<td>{md_inline(report_first_sentence(row.get("action_item", ""), 220))}</td>'
            f'<td>{md_inline(requirement or "Define the system work package and owner for this action item.")}</td>'
            f'<td>{md_inline(example or "Apply this action to the assets, states, data streams, and decisions in the stated use case.")}</td>'
            f'<td>{md_inline(evidence or "Create a reviewable artifact and acceptance check for this action item.")}</td>'
            '</tr>'
        )
    body.append('</tbody></table></div>')
    return (
        '<section id="action-plan" class="section top-section">'
        '<h2>Tailored 4R Action Items</h2>'
        f'<p class="small">Priority build actions are shown first and ordered from system definition through data, integration, modeling, and evidence work.{source_note}</p>'
        + ''.join(body) +
        '</section>'
    )


def step3_bucket_from_label(label: str) -> str:
    low = report_clean_markdown_text(label).lower()
    if "specific requirement" in low or low in {"requirements", "requirement", "requirements for this use case"}:
        return "system_requirements"
    if "success criteria" in low or "success criterion" in low:
        return "use_case_success_criteria"
    if "recommended technology" in low or "technology approach" in low or low in {"technology", "technologies"}:
        return "technology_examples"
    if "potential challenge" in low or low in {"challenges", "implementation challenges"}:
        return "implementation_challenges"
    return ""


def step3_is_capability_heading(title: str) -> bool:
    low = report_clean_markdown_text(title).lower()
    if not low:
        return False
    generic = [
        "step 3", "part 1", "part 2", "capability deep dive", "capability deep dives",
        "critical capabilities", "trustworthiness capabilities", "complete analysis",
    ]
    return not any(low.startswith(x) or low == x for x in generic)


def extract_step3_requirement_rows(step3_md: str, max_rows: int = 10) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    bucket = ""

    def ensure_current() -> Dict[str, Any]:
        nonlocal current
        if current is None:
            current = {
                "capability": "General Digital Twin Requirements",
                "system_requirements": [],
                "use_case_success_criteria": [],
                "technology_examples": [],
                "implementation_challenges": [],
            }
            rows.append(current)
        return current

    def add_item(target_bucket: str, text: str) -> None:
        if not target_bucket:
            return
        clean = report_clean_markdown_text(text)
        if not clean:
            return
        row = ensure_current()
        row[target_bucket].append(clean)

    for raw in str(step3_md or "").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("```"):
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            title = report_clean_markdown_text(heading.group(2))
            maybe_bucket = step3_bucket_from_label(title)
            if maybe_bucket:
                bucket = maybe_bucket
            elif step3_is_capability_heading(title):
                current = {
                    "capability": title,
                    "system_requirements": [],
                    "use_case_success_criteria": [],
                    "technology_examples": [],
                    "implementation_challenges": [],
                }
                rows.append(current)
                bucket = ""
            continue

        label_match = re.match(r"^(?:[-*]\s*)?(?:\*\*)?([^:*]+?)(?:\*\*)?\s*[:\-]\s*(.*)$", stripped)
        if label_match:
            maybe_bucket = step3_bucket_from_label(label_match.group(1))
            if maybe_bucket:
                bucket = maybe_bucket
                add_item(bucket, label_match.group(2))
                continue

        bullet = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", stripped)
        if bullet and bucket:
            add_item(bucket, bullet.group(1))
            continue
        if bucket and len(stripped) > 20:
            add_item(bucket, stripped)

    filtered = []
    for row in rows:
        if any(row.get(key) for key in ["system_requirements", "use_case_success_criteria", "technology_examples", "implementation_challenges"]):
            filtered.append(row)
        if len(filtered) >= max_rows:
            break
    return filtered


def build_step3_requirements_html(step3_md: str, outdir: Path) -> str:
    rows = extract_step3_requirement_rows(step3_md)
    if not rows:
        return ''
    source = report_source_link(outdir, 'step3_capability_deep_dives.md', 'full Step 3 deep dive')
    source_note = f' Source: {source}.' if source else ''
    body = ['<div class="table-wrap"><table class="report-table"><thead><tr><th>System or Capability</th><th>System Requirements</th><th>Use-Case Success Criteria</th><th>Technology Examples</th></tr></thead><tbody>']
    for row in rows:
        body.append(
            '<tr>'
            f'<td>{md_inline(report_first_sentence(row.get("capability", ""), 180))}</td>'
            f'<td>{report_list_html(row.get("system_requirements", []), limit=3)}</td>'
            f'<td>{report_list_html(row.get("use_case_success_criteria", []), limit=3)}</td>'
            f'<td>{report_list_html(row.get("technology_examples", []), limit=3, empty="No technology examples were pulled from Step 3.")}</td>'
            '</tr>'
        )
    body.append('</tbody></table></div>')
    return (
        '<section id="requirements" class="section">'
        '<h2>System Requirements and Use-Case Success Criteria</h2>'
        f'<p class="small">Key Step 3 details are promoted into the main page. Technology entries are treated as examples for implementation planning, not mandated tools.{source_note}</p>'
        + ''.join(body) +
        '</section>'
    )


def build_dtv_requirements_html(dtv_result: Dict[str, Any], outdir: Path, max_rows: int = 8) -> str:
    rows = dtv_result.get("dtv_development_and_vv_table", []) if isinstance(dtv_result, dict) else []
    rows = [row for row in rows if isinstance(row, dict)]
    if not rows:
        return ''
    source = report_source_link(outdir, 'dtv_assessment_summary.md', 'full DTV guidance')
    source_note = f' Source: {source}.' if source else ''
    body = ['<div class="table-wrap"><table class="report-table"><thead><tr><th>Related 4R Action</th><th>DTV Requirement</th><th>Evidence to Collect</th><th>Use-Case Acceptance Criteria</th></tr></thead><tbody>']
    for row in rows[:max_rows]:
        verify = report_first_sentence(row.get("what_should_be_verified", ""), 260)
        validate = report_first_sentence(row.get("what_should_be_validated", ""), 260)
        requirement_bits = []
        if verify:
            requirement_bits.append(f"Verify: {verify}")
        if validate:
            requirement_bits.append(f"Validate: {validate}")
        body.append(
            '<tr>'
            f'<td>{md_inline(report_first_sentence(row.get("existing_4r_action_item", ""), 220))}</td>'
            f'<td>{report_list_html(requirement_bits, limit=2)}</td>'
            f'<td>{md_inline(report_first_sentence(row.get("evidence_to_collect", ""), 320) or "Collect verification and validation evidence for this row.")}</td>'
            f'<td>{md_inline(report_first_sentence(row.get("suggested_acceptance_criteria", ""), 280) or "Define a measurable acceptance threshold for the use case.")}</td>'
            '</tr>'
        )
    body.append('</tbody></table></div>')
    return (
        '<section id="dtv-requirements" class="section">'
        '<h2>DTV Verification and Validation Requirements</h2>'
        f'<p class="small">DTV guidance is pulled into the main report as concrete checks, evidence, and use-case acceptance criteria.{source_note}</p>'
        + ''.join(body) +
        '</section>'
    )


def simulation_requirement_for_target(target_level: str) -> str:
    target = str(target_level or "").strip().upper()
    mapping = {
        "R1": "S1 Modeling: define the system structure, boundaries, variables, relationships, and data representation before claiming analytical replication.",
        "R2": "S1 Modeling plus S2 Analyzing: represent the system and compare virtual behavior against recorded or live real-system behavior with documented deviations.",
        "R3": "S1 through S3: add prediction or what-if scenario capability only after modeling and analytical comparison are trustworthy.",
        "R4": "S1 through S4: add prescriptive or action-selecting simulation only after modeling, analysis, and prediction are trusted and bounded.",
    }
    return mapping.get(target, "Map the simulation level to the active 4R target and keep higher-level simulation as future work until the evidence supports it.")


def build_simulation_mapping_html(fourr_result: Dict[str, Any], fours_result: Dict[str, Any], outdir: Path) -> str:
    if not fourr_result and not fours_result:
        return ''
    target_level = str(fourr_result.get("recommended_target_level") or get_current_4r_target_level_for_dtv(fourr_result)).strip().upper()
    rec_4s = str(fours_result.get("recommended_4s_level", "")).strip()
    rec_4s_name = str(fours_result.get("recommended_4s_name", "")).strip()
    source = report_source_link(outdir, '4s_assessment_summary.md', 'full 4S assessment')
    source_note = f' Source: {source}.' if source else ''
    mapping_rows = [
        ("R1", simulation_requirement_for_target("R1")),
        ("R2", simulation_requirement_for_target("R2")),
        ("R3", simulation_requirement_for_target("R3")),
        ("R4", simulation_requirement_for_target("R4")),
    ]
    body = ['<div class="table-wrap"><table class="report-table"><thead><tr><th>4R Target</th><th>Simulation Requirement Mapping</th></tr></thead><tbody>']
    for level, text in mapping_rows:
        cls = ' class="active-row"' if target_level == level else ''
        body.append(f'<tr{cls}><td>{html.escape(level)}</td><td>{md_inline(text)}</td></tr>')
    body.append('</tbody></table></div>')
    current = simulation_requirement_for_target(target_level)
    rec_label = f"{rec_4s} ({rec_4s_name})".strip() if rec_4s or rec_4s_name else "Not generated"
    reason = report_first_sentence(fours_result.get("current_feasible_simulation_target_vs_future_simulation_vision") or fours_result.get("reason", ""), 360)
    return (
        '<section id="simulation-mapping" class="section">'
        '<h2>Simulation Requirement Mapping</h2>'
        f'<p class="small">Active 4R target: <strong>{html.escape(target_level or "Not generated")}</strong>. Current 4S output: <strong>{html.escape(rec_label)}</strong>.{source_note}</p>'
        f'<p>{md_inline(current)}</p>'
        + (f'<p class="small">{md_inline(reason)}</p>' if reason else '') +
        ''.join(body) +
        '</section>'
    )


def build_report_links_html(outdir: Path, support_rows: List[tuple[str, str]]) -> str:
    anchors = [
        ('#action-plan', 'Tailored 4R actions'),
        ('#requirements', 'Requirements'),
        ('#dtv-requirements', 'DTV V&V'),
        ('#simulation-mapping', 'Simulation mapping'),
        ('#feasibility', 'Capability feasibility'),
        ('#cpt-profile', 'CPT table'),
        ('#supporting-files', 'Supporting files'),
    ]
    anchor_html = ''.join(f'<a href="{href}">{html.escape(label)}</a>' for href, label in anchors)
    preferred = {
        'step1_business_requirements.md': 'Step 1 requirements',
        'step3_capability_deep_dives.md': 'Step 3 deep dive',
        '4r_assessment_summary.md': '4R summary',
        '4s_assessment_summary.md': '4S summary',
        'dtv_assessment_summary.md': 'DTV summary',
        FEASIBILITY_SUMMARY: 'Feasibility summary',
    }
    file_links = []
    seen = set()
    for _, rel in support_rows:
        name = Path(rel).name
        if name in preferred and rel not in seen and (outdir / rel).exists():
            file_links.append(f'<a href="{html.escape(rel)}">{html.escape(preferred[name])}</a>')
            seen.add(rel)
    files_html = ' '.join(file_links)
    if files_html:
        files_html = f'<span class="link-label">Source detail:</span> {files_html}'
    return (
        '<section class="section link-panel">'
        '<h2>Report Links</h2>'
        f'<div class="link-row"><span class="link-label">Jump to:</span> {anchor_html}</div>'
        + (f'<div class="link-row">{files_html}</div>' if files_html else '') +
        '</section>'
    )


def find_headless_browser() -> Optional[str]:
    candidates: List[str] = []
    for name in ["msedge", "microsoft-edge", "chrome", "google-chrome", "chromium", "chromium-browser"]:
        found = shutil.which(name)
        if found:
            candidates.append(found)

    windows_candidates = [
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for raw in windows_candidates:
        if Path(raw).exists():
            candidates.append(raw)

    return candidates[0] if candidates else None


def try_render_html_to_png(html_path: Path, png_path: Path) -> bool:
    if not html_path.exists():
        return False

    browser = find_headless_browser()
    if not browser:
        return False

    html_uri = html_path.resolve().as_uri()
    command_variants = [
        [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files", "--force-device-scale-factor=1.2", "--window-size=2400,1800", f"--screenshot={str(png_path)}", html_uri],
        [browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files", "--force-device-scale-factor=1.2", "--window-size=2400,1800", f"--screenshot={str(png_path)}", html_uri],
    ]
    for cmd in command_variants:
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            if png_path.exists() and png_path.stat().st_size > 0:
                return True
        except Exception:
            continue
    return False


def build_cpt_visual_html(outdir: Path, step4_path: Path, render_preview: bool = True) -> str:
    if not step4_path.exists():
        return '<p>Step 4 capability table was not generated.</p>'

    preview_path = outdir / 'step4_cpt_preview.png'
    preview_generated = preview_path.exists() and preview_path.stat().st_size > 0
    if not preview_generated and render_preview:
        preview_generated = try_render_html_to_png(step4_path, preview_path)

    if preview_generated:
        return (
            '<div class="cpt-visual">'
            f'<img src="{html.escape(preview_path.name)}" alt="Capability Periodic Table preview generated from the original Step 4 HTML" />'
            '</div>'
            '<p class="small">This preview is generated from the original Step 4 HTML so the periodic table keeps its intended visual style. '
            f'Open <a href="{html.escape(step4_path.name)}">{html.escape(step4_path.name)}</a> if you want the original standalone version.</p>'
        )

    return (
        '<div class="cpt-frame-wrap">'
        f'<iframe class="cpt-frame" src="{html.escape(step4_path.name)}" title="Capability Periodic Table"></iframe>'
        '</div>'
        '<p class="small">A browser screenshot could not be created automatically on this machine, so the original Step 4 HTML is embedded directly to preserve its formatting. '
        f'Open <a href="{html.escape(step4_path.name)}">{html.escape(step4_path.name)}</a> if you prefer the standalone file.</p>'
    )


def generate_final_html_report(*, outdir: Path, sector: str, problem_statement: str, dtaf_outdir: Optional[Path], fourr_outdir: Optional[Path], fours_outdir: Optional[Path], dtv_outdir: Optional[Path], render_cpt_preview: bool = True) -> Path:
    feasibility_html = '<section id="feasibility" class="section"><h2>Capability Feasibility Assessment</h2><p>Assessment skipped or unavailable.</p></section>'
    if dtaf_outdir and (dtaf_outdir / FEASIBILITY_SUMMARY).exists():
        summary = read_text(dtaf_outdir / FEASIBILITY_SUMMARY)
        relative = os.path.relpath(dtaf_outdir, outdir).replace('\\', '/')
        for filename in (FEASIBILITY_RESULT, 'dema_source_records.json'):
            summary = summary.replace(f']({filename})', f']({relative}/{filename})')
        feasibility_html = '<section id="feasibility" class="section">' + markdown_to_html_simple(summary) + '</section>'
    step4_path = outdir / 'step4_cpt_table.html'
    cpt_visual_html = build_cpt_visual_html(outdir, step4_path, render_cpt_preview)

    step3 = read_text(outdir / 'step3_capability_deep_dives.md') if (outdir / 'step3_capability_deep_dives.md').exists() else ''

    fourr_json = load_json_if_exists(fourr_outdir / '4r_assessment_result.json' if fourr_outdir else None)
    fours_json = load_json_if_exists(fours_outdir / '4s_assessment_result.json' if fours_outdir else None)
    dtv_json = load_json_if_exists(dtv_outdir / 'dtv_assessment_result.json' if dtv_outdir else None)

    overview_cards = build_overview_cards_html(fourr_json, fours_json, dtv_json, {})
    support_rows = supporting_file_rows(outdir, dtaf_outdir, fourr_outdir, fours_outdir, dtv_outdir)
    if dtaf_outdir:
        for filename in (FEASIBILITY_SUMMARY, FEASIBILITY_RESULT, 'dema_source_records.json'):
            if (dtaf_outdir / filename).exists():
                support_rows.append((filename, os.path.relpath(dtaf_outdir / filename, outdir).replace('\\', '/')))
    preview_rel = 'step4_cpt_preview.png'
    if (outdir / preview_rel).exists():
        support_rows.append(('Step 4 CPT preview image', preview_rel))

    support_html = '<div class="table-wrap"><table class="report-table"><thead><tr><th>Supporting File</th><th>Path</th></tr></thead><tbody>' + ''.join(f'<tr><td>{html.escape(label)}</td><td><a href="{html.escape(path)}">{html.escape(path)}</a></td></tr>' for label, path in support_rows) + '</tbody></table></div>'

    report_links_html = build_report_links_html(outdir, support_rows)
    action_items_html = build_tailored_action_items_html(fourr_json, outdir)
    step3_requirements_html = build_step3_requirements_html(step3, outdir)
    dtv_requirements_html = build_dtv_requirements_html(dtv_json, outdir)
    simulation_mapping_html = build_simulation_mapping_html(fourr_json, fours_json, outdir)
    curated_sections = ''.join([
        action_items_html,
        step3_requirements_html,
        dtv_requirements_html,
        simulation_mapping_html,
    ])
    if not curated_sections:
        curated_sections = (
            '<section class="section">'
            '<h2>Core Build Guidance</h2>'
            '<p>No 4R, Step 3, 4S, or DTV summary data was available to promote into the final report.</p>'
            '</section>'
        )

    page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Digital Twin Build Guide</title>
<style>
:root{{color-scheme:light}}
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;background:#f8fafc;color:#0f172a;margin:0}}
.container{{max-width:1240px;margin:0 auto;padding:24px}}
.hero{{background:#ffffff;border:1px solid #e2e8f0;border-radius:18px;padding:24px;margin-bottom:20px;box-shadow:0 4px 14px rgba(15,23,42,.05)}}
h1{{margin:0 0 10px;font-size:32px}}
h2{{margin:0 0 12px;font-size:24px}}
h3{{margin:0 0 10px;font-size:18px}}
p,li{{line-height:1.58}}
ul{{margin-top:8px}}
.card-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;margin:16px 0 0}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:18px;box-shadow:0 2px 8px rgba(15,23,42,.04)}}
.section{{background:#fff;border:1px solid #e2e8f0;border-radius:18px;padding:22px;margin:18px 0;box-shadow:0 2px 8px rgba(15,23,42,.04)}}
.note{{background:#eff6ff;border-left:4px solid #2563eb;padding:12px 14px;border-radius:8px}}
.table-wrap{{overflow:auto}}
table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{border:1px solid #cbd5e1;padding:8px 10px;vertical-align:top}}
th{{background:#f1f5f9;text-align:left}}
code{{background:#f1f5f9;padding:2px 5px;border-radius:4px;overflow-wrap:anywhere}}
pre{{background:#0f172a;color:#e2e8f0;padding:14px;border-radius:12px;overflow:auto}}
details{{margin:12px 0;border:1px solid #e2e8f0;border-radius:12px;padding:12px 14px;background:#fcfdff}}
summary{{cursor:pointer;font-weight:700}}
.small{{color:#475569;font-size:14px}}
a{{color:#2563eb;text-decoration:none}}
a:hover{{text-decoration:underline}}
.cpt-shell{{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:16px}}
.cpt-visual{{text-align:center;background:#fff}}
.cpt-visual img{{max-width:100%;height:auto;border:1px solid #e2e8f0;border-radius:12px;box-shadow:0 2px 8px rgba(15,23,42,.05)}}
.cpt-frame-wrap{{border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;background:#fff}}
.cpt-frame{{display:block;width:100%;height:980px;border:0;background:#fff}}
.key-points{{margin:0;padding-left:20px}}
.compact-list{{margin:0;padding-left:18px}}
.compact-list li{{margin:0 0 6px}}
.report-table td p.small{{margin:0}}
.active-row td{{background:#f8fbff;border-color:#93c5fd}}
.link-panel{{padding:18px 22px}}
.link-row{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:6px 0}}
.link-row a{{display:inline-block;background:#eff6ff;border:1px solid #bfdbfe;border-radius:999px;padding:5px 10px;font-size:14px}}
.link-label{{font-weight:700;color:#334155}}
.top-section{{border-color:#bfdbfe}}
@media print{{
  body{{background:#fff}}
  .container{{max-width:none;padding:12mm}}
  .section,.hero,.card{{box-shadow:none}}
  details{{break-inside:avoid-page}}
  .section{{break-inside:avoid-page}}
  .cpt-frame{{height:720px}}
  a{{color:#0f172a;text-decoration:none}}
}}
</style>
</head>
<body>
<div class="container">
<section class="hero">
<h1>Digital Twin Build Guide</h1>
<p class="small">Primary output generated by the DTAF workflow: DTC capability profile, tailored 4R build plan, 4S simulation requirement mapping, and DTV trust guidance. Use this page as the main deliverable for planning the digital twin. The other generated files serve as supporting artifacts and traceability records.</p>
<div class="note"><strong>Sector:</strong> {html.escape(sector)}<br/><strong>Problem statement:</strong> {html.escape(problem_statement)}</div>
{overview_cards if overview_cards else ''}
</section>

{report_links_html}

<section class="section">
<h2>How to Use This Guide</h2>
<ul class="key-points">
<li>Start with the tailored 4R action items; they are the primary build path for the current report.</li>
<li>Use the requirements and success-criteria table to connect Step 3 capability detail to system-level work.</li>
<li>Use the DTV and simulation mapping sections to confirm what must be checked, evidenced, and kept inside the current 4R boundary.</li>
<li>Use the report links when you need the full supporting artifacts instead of expanding every generated output here.</li>
</ul>
</section>

{curated_sections}

{feasibility_html}

<section id="cpt-profile" class="section">
<h2>DTC Capability Profile (Step 4 CPT Table)</h2>
<p class="small">This section preserves the original Step 4 visual as closely as possible. When available, the script generates an image preview from the standalone Step 4 HTML so the periodic table keeps its intended appearance.</p>
<div class="cpt-shell">{cpt_visual_html}</div>
</section>

<section id="supporting-files" class="section">
<h2>Supporting Files</h2>
<p class="small">Use these files for feasibility evidence, source traceability, and detailed 4R, Step 3, 4S, and DTV guidance.</p>
{support_html}
</section>
</div>
</body>
</html>'''
    final_path = outdir / FINAL_REPORT_FILENAME
    write_text(final_path, page)
    return final_path
