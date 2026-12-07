"""论文撰写服务 —— 大纲 + 全文（有序生成 + 整理论证） + 同行评审"""

from .llm_service import LLMService
from ..config import REVIEW_MODEL
import json

# Sections in GENERATION order (most grounded → most abstract)
_GEN_ORDER = ["相关工作", "方法", "实验", "结果与讨论", "结论", "引言", "摘要"]

# Sections in DISPLAY order (academic IMRaD structure, 致谢 removed per user request)
_DISPLAY_ORDER = ["摘要", "引言", "相关工作", "方法", "实验", "结果与讨论", "结论", "参考文献"]

# Section number mapping for academic format
SECTION_NUMBERS = {
    "摘要": "",          # 摘要 is typically unnumbered
    "引言": "1",
    "相关工作": "2",
    "方法": "3",
    "实验": "4",
    "结果与讨论": "5",
    "结论": "6",
    "参考文献": "",       # 参考文献 is typically unnumbered
}


async def generate_outline(
    proposal: str, results: dict | None, session_id: str = "",
) -> dict:
    """生成论文大纲"""
    llm = LLMService(session_id=session_id)

    results_text = "暂无实验结果" if not results else (
        results.get("stdout", results.get("error", "结果数据"))[:1000]
    )

    prompt = f"""请为以下研究生成一篇学术论文的大纲（IMRaD 结构）。所有标题必须使用中文。

研究方案: {proposal[:2000]}

实验结果摘要: {results_text}

请严格按以下顺序输出 JSON 格式的大纲（标题必须为中文，顺序不可打乱）。每个章节需包含二级标题，子标题使用 "X.Y" 格式编号：
```json
{{
  "title": "论文标题（中文）",
  "sections": [
    {{"heading": "摘要", "key_points": ["要点1", "要点2"], "sub_sections": []}},
    {{"heading": "引言", "key_points": ["背景", "问题", "贡献"], "sub_sections": [{{"sub_heading": "1.1 研究背景", "key_points": ["要点"]}}, {{"sub_heading": "1.2 研究问题", "key_points": ["要点"]}}]}},
    {{"heading": "相关工作", "key_points": [...], "sub_sections": [{{"sub_heading": "2.1 ...", "key_points": [...]}}, ...]}},
    {{"heading": "方法", "key_points": [...], "sub_sections": [{{"sub_heading": "3.1 ...", "key_points": [...]}}, ...]}},
    {{"heading": "实验", "key_points": [...], "sub_sections": [{{"sub_heading": "4.1 实验设置", "key_points": [...]}}, {{"sub_heading": "4.2 数据集", "key_points": [...]}}, ...]}},
    {{"heading": "结果与讨论", "key_points": [...], "sub_sections": [{{"sub_heading": "5.1 主要结果", "key_points": [...]}}, ...]}},
    {{"heading": "结论", "key_points": [...], "sub_sections": []}}
  ]
}}
```
注意：不要包含"致谢"章节。"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=5, module="outline",
        system_prompt="你是资深学术作者，请严格按 JSON 格式输出。",
    )
    try:
        if "```json" in response:
            s = response.index("```json") + 7; e = response.index("```", s); response = response[s:e]
        data = json.loads(response)
    except (json.JSONDecodeError, ValueError):
        raise ValueError("论文大纲格式无效，请重试。")
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list) or not data["sections"]:
        raise ValueError("论文大纲缺少章节，请重试。")
    return data


async def write_full_paper(
    outline: dict, proposal: str, results: dict | None,
    papers: list[dict], session_id: str = "",
) -> dict[str, str]:
    """
    撰写完整论文各章节。
    生成顺序：相关工作→方法→实验→结果与讨论→结论→引言→摘要。
    最后整理论证（参考文献、格式、衔接、编号），按显示顺序输出。
    """
    llm = LLMService(session_id=session_id)
    sections_outline = outline.get("sections", [])
    # Build a lookup from heading name to its key_points / sub_sections
    outline_by_heading = {}
    for sec in sections_outline:
        outline_by_heading[sec.get("heading", "")] = sec

    # Paper metadata for references
    ref_entries = []
    for i, p in enumerate(papers):
        authors = ", ".join((p.get("authors") or [])[:5])
        title = p.get("title", "")
        year = p.get("year", "")
        source = p.get("data_source", "")
        sid = p.get("source_id", "")
        ref_entries.append(
            f"[{i+1}] {authors}. {title}. "
            + (f"{source}, " if source else "")
            + (f"{sid}, " if sid else "")
            + (f"{year}." if year else "")
        )

    # ── Phase 1: generate sections in GEN order ──
    raw_sections: dict[str, str] = {}
    prev_section = ""
    for heading in _GEN_ORDER:
        outline_sec = outline_by_heading.get(heading, {})
        key_points = outline_sec.get("key_points", [])

        prompt = f"""【语言要求】你必须使用中文撰写以下内容。

请撰写学术论文的「{heading}」部分。这是论文的**中间章节**，内容应基于前面的章节自然衔接，避免重复前面章节的内容。

论文大纲要点: {json.dumps(key_points, ensure_ascii=False)}
研究方案参考: {proposal[:1500]}
实验结果参考: {str(results)[:1500] if results else '暂无'}
{("前面章节概要（" + heading + "需与以下已写章节衔接，但不要重复之前的内容）: " + prev_section[:500]) if prev_section else ""}

请使用中文学术语言撰写，保持专业严谨。输出该部分的完整内容。"""

        content = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
            prompt=prompt, stage=5, module=f"writing_{heading.lower()}",
            system_prompt="你是资深学术作者。你必须使用中文撰写所有内容。",
        )
        raw_sections[heading] = content
        # Build context summary for next section
        prev_section = heading + " 内容摘要: " + content[:800]
        # Mark progress
        if session_id:
            from ..job_manager import job_manager
            from ..websocket.manager import ws_manager
            from ..websocket.events import create_event
            await ws_manager.broadcast(session_id, create_event(
                "progress", 5, "writing",
                f"已完成「{heading}」",
                {"completed_section": heading, "generated_chars": len(content)}
            ))

    # ── Phase 2: final polish ──
    polish_prompt = _build_polish_prompt(raw_sections, ref_entries, proposal, results)
    polished_text = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=polish_prompt, stage=5, module="polish",
        system_prompt="你是资深学术编辑。对论文进行全程整理论证，确保各章节连贯、格式规范、参考文献完整。",
    )

    # ── Phase 3: parse polished output back into display sections ──
    final_sections = _parse_polished_output(polished_text, raw_sections)

    return final_sections


async def rewrite_single_section(
    section_heading: str, paper_content: dict[str, str],
    outline: dict, proposal: str, results: dict | None,
    papers: list[dict], session_id: str = "",
) -> str:
    """重新撰写单节（保留其他章节不变）"""
    llm = LLMService(session_id=session_id)

    # Build context from other sections
    context_parts = []
    for heading in _DISPLAY_ORDER:
        if heading in paper_content and heading != section_heading:
            context_parts.append(f"## {heading}\n{paper_content[heading][:500]}")
    existing_sections_text = "\n\n".join(context_parts)

    outline_by_heading = {}
    for sec in outline.get("sections", []):
        outline_by_heading[sec.get("heading", "")] = sec
    outline_sec = outline_by_heading.get(section_heading, {})
    key_points = outline_sec.get("key_points", [])

    prompt = f"""【语言要求】你必须使用中文撰写。请根据以下论文的其他章节内容，重新撰写「{section_heading}」部分。新内容必须与已有章节无缝衔接。

论文大纲要点: {json.dumps(key_points, ensure_ascii=False)}
研究方案参考: {proposal[:1500]}
实验结果参考: {str(results)[:1500] if results else '暂无'}

以下是已有的论文其他章节（用作上下文参考）：
{existing_sections_text[:3000]}

请只输出「{section_heading}」部分的完整内容，与已有章节风格一致、内容衔接。"""

    content = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=5, module=f"rewrite_{section_heading.lower()}",
        system_prompt="你只输出该章节的内容文本，不要输出标题、不要输出其他章节。必须是中文学术语言。",
    )
    return content


# ── Internal helpers ──

def _build_polish_prompt(
    raw_sections: dict[str, str], ref_entries: list[str],
    proposal: str, results: dict | None,
) -> str:
    """Build the final polish prompt: reassemble, add references, review everything."""
    sections_text = "\n\n".join(
        f"## {SECTION_NUMBERS.get(heading, '') + ' ' if SECTION_NUMBERS.get(heading, '') else ''}{heading}\n\n{raw_sections.get(heading, '')}"
        for heading in _DISPLAY_ORDER
        if heading in raw_sections or heading == "参考文献"
    )

    ref_text = "\n".join(ref_entries) if ref_entries else "（论文列表中无可用的参考文献信息）"

    return f"""你是资深学术编辑。以下是论文各章节的文字内容（按生成顺序分节产出）。请执行以下整理论证任务：

【已有内容】
{sections_text[:15000]}

【参考文献信息】
{ref_text}

=== 请按以下步骤处理 ===

1. 将已有内容按学术论文 IMRaD 结构重组为完整论文，包含以下章节（以此为顺序）：
   ## 摘要 → ## 1 引言 → ## 2 相关工作 → ## 3 方法 → ## 4 实验 → ## 5 结果与讨论 → ## 6 结论 → ## 参考文献
   **不要包含"致谢"章节。**

2. 对于「参考文献」部分，根据上述参考文献信息，在综述中引用了哪些文献就列入哪些。引用格式为学术期刊格式: [序号] 作者. 标题[J]. 期刊/来源, 年份.

3. 全篇检查并修正以下问题：
   - **结构完整**：所有章节均存在（含参考文献，不含致谢）
   - **内容一致**：摘要与正文结论一致，引言承诺与结论回应吻合
   - **衔接流畅**：各章节之间有承上启下的过渡句
   - **格式规范**：一级标题使用 ## 加编号（如 "## 1 引言"），二级标题使用 ### 加编号（如 "### 1.1 研究背景"），三级标题使用 #### 加编号（如 "#### 1.1.1 xxx"）
   - **编号无误**：一级标题（1-6）和二级/三级标题序号连续正确，层级清晰
   - **参考文献**：正文中的 [序号] 引用与文末参考文献一一对应

4. 输出完整的论文全文（Markdown 格式），不要省略任何章节。所有章节标题必须使用中文，所有章节（除摘要和参考文献外）必须有编号。"""


def _normalize_heading(heading: str) -> str:
    """Strip leading academic numbering from heading for canonical key lookup.
    '1 引言' -> '引言', '1.1 研究背景' -> '研究背景'"""
    import re
    return re.sub(r'^[\d.]+\s+', '', heading).strip()


def _parse_polished_output(polished: str, fallback_sections: dict[str, str]) -> dict[str, str]:
    """Parse the polished markdown output back into per-section dict (display order).
    Normalizes numbered headings (e.g. '1 引言' -> '引言') for canonical keys."""
    import re
    sections: dict[str, str] = {}

    # Try to split by ## headings
    pattern = r'^##\s+(.+)$'
    current_heading = None
    current_content: list[str] = []

    for line in polished.split('\n'):
        m = re.match(pattern, line.strip())
        if m:
            if current_heading:
                canonical = _normalize_heading(current_heading)
                sections[canonical] = '\n'.join(current_content).strip()
            current_heading = m.group(1).strip()
            current_content = []
        elif current_heading is not None:
            current_content.append(line)

    if current_heading:
        canonical = _normalize_heading(current_heading)
        sections[canonical] = '\n'.join(current_content).strip()

    # If parsing failed (no sections found), fall back to raw sections
    if not sections:
        for heading in _DISPLAY_ORDER:
            if heading in fallback_sections:
                sections[heading] = fallback_sections[heading]

    return sections


async def peer_review_paper(
    sections: dict[str, str], session_id: str = "",
) -> dict:
    """对论文全文进行模拟同行评审"""
    llm = LLMService(session_id=session_id, model=REVIEW_MODEL)
    paper_text = "\n\n".join(f"## {k}\n\n{v}" for k, v in sections.items())

    prompt = f"""请对以下学术论文进行同行评审。你必须使用中文撰写评审意见。

{paper_text[:12000]}

请从以下维度进行评审，输出 JSON 格式：
```json
{{
  "overall_rating": "建议接收 / 小修 / 大修 / 拒稿（四选一）",
  "methodology": "对研究方法论的评价（2-3句话）",
  "clarity": "对表达清晰度的评价（2-3句话）",
  "novelty": "对创新性的评价（2-3句话）",
  "completeness": "对完整性的评价（2-3句话）",
  "suggestions": ["修改建议1", "修改建议2", ...]
}}
```"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=5, module="peer_review",
        system_prompt="你是资深学术审稿人，请严格按 JSON 格式输出评审意见。所有内容必须使用中文。",
    )
    try:
        if "```json" in response:
            s = response.index("```json") + 7
            e = response.index("```", s)
            response = response[s:e]
        data = json.loads(response)
    except ValueError as exc:
        raise ValueError("评审结果格式无效，请重试。") from exc
    if not isinstance(data, dict) or not data.get("overall_rating") or not isinstance(data.get("suggestions"), list):
        raise ValueError("评审结果缺少结论或建议，请重试。")
    return data
