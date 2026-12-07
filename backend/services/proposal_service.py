"""研究方案服务 —— 研究空白识别 + 方案撰写"""

from .llm_service import LLMService
import json


async def identify_research_gaps(
    papers: list[dict],
    review_content: str = "",
    kg: dict | None = None,
    session_id: str = "",
) -> list[dict]:
    """识别研究空白（Research Gaps）"""
    llm = LLMService(session_id=session_id)

    paper_titles = "\n".join(f"- {p.get('title', '')}" for p in papers)
    kg_summary = ""
    if kg and kg.get("nodes"):
        concepts = [n["label"] for n in kg["nodes"] if n.get("type") == "concept"]
        methods = [n["label"] for n in kg["nodes"] if n.get("type") == "method"]
        kg_summary = f"\n关键概念: {', '.join(concepts[:10])}\n关键方法: {', '.join(methods[:10])}"

    prompt = f"""你是一位资深科研人员。基于以下信息，识别 5-7 个有前景的研究空白。所有描述内容必须使用中文撰写。

已有论文：
{paper_titles}

文献综述摘要：
{review_content[:2000] if review_content else "未提供"}
{kg_summary}

对每个研究空白，请评估：
- novelty_score (0-10): 创新程度
- feasibility_score (0-10): 基于现有方法的可实现程度
- 列出支撑该空白的相关论文标题

严格按 JSON 格式输出（title 和 description 字段必须为中文）：
```json
{{
  "gaps": [
    {{
      "id": "g1",
      "title": "研究空白标题（中文）",
      "description": "详细描述（中文，2-3句话）",
      "novelty_score": 8.5,
      "feasibility_score": 7.0,
      "relevant_citations": ["论文标题1", "论文标题2"]
    }}
  ]
}}
```"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=3, module="research_gaps",
        system_prompt="你是资深科研人员，擅长识别研究空白。所有描述必须使用中文。严格按 JSON 格式输出。",
    )

    try:
        if "```json" in response:
            s = response.index("```json") + 7; e = response.index("```", s); response = response[s:e]
        items = json.loads(response).get("gaps", [])
    except (json.JSONDecodeError, ValueError):
        raise ValueError("模型输出格式无效，请重试。")
    if not isinstance(items, list) or not items or not all(isinstance(item, dict) and item.get("title") for item in items):
        raise ValueError("未生成有效候选项，请重试。")
    return items


async def generate_experiment_ideas(
    gap: dict, papers: list[dict], session_id: str = "",
) -> list[dict]:
    """为选定的研究空白生成实验思路"""
    llm = LLMService(session_id=session_id)

    prompt = f"""基于以下研究空白，提出 3-5 个具体的实验思路。所有描述内容必须使用中文撰写。

研究空白: {gap.get('title', '')}
描述: {gap.get('description', '')}

对每个实验思路，请提供：
- 算法描述（中文）
- 推荐的数据集（中文描述）
- 可实现程度评估（中文，含计算资源需求）
- 预期结果（中文）

严格按 JSON 格式输出（除字段名外，所有内容使用中文）：
```json
{{
  "ideas": [
    {{
      "id": "e1",
      "title": "实验思路标题（中文）",
      "algorithm_description": "算法设计描述（中文）",
      "recommended_dataset": "推荐数据集及理由（中文）",
      "feasibility_assessment": "可实现程度评估（中文）",
      "computational_requirements": "计算资源需求（中文）",
      "expected_outcomes": "预期结果（中文）"
    }}
  ]
}}
```"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=3, module="experiment_ideas",
        system_prompt="你是资深算法研究员，所有描述必须使用中文。严格按 JSON 格式输出。",
    )

    try:
        if "```json" in response:
            s = response.index("```json") + 7; e = response.index("```", s); response = response[s:e]
        items = json.loads(response).get("ideas", [])
    except (json.JSONDecodeError, ValueError):
        raise ValueError("模型输出格式无效，请重试。")
    if not isinstance(items, list) or not items or not all(isinstance(item, dict) and item.get("title") for item in items):
        raise ValueError("未生成有效候选项，请重试。")
    return items


async def generate_research_proposal(
    gap: dict, idea: dict, papers: list[dict],
    review_content: str = "", session_id: str = "", revision_feedback: str = "",
) -> str:
    """撰写完整研究方案"""
    llm = LLMService(session_id=session_id)

    prompt = f"""【语言要求】你必须使用中文撰写整份研究方案。专业术语（算法名、数据集名）可使用英文，但所有章节标题、段落、说明性文字必须为中文。严禁输出英文段落。

撰写一份完整的研究方案。

研究空白: {gap.get('title', '')}（新颖度: {gap.get('novelty_score')}/10, 可行性: {gap.get('feasibility_score')}/10）

选定实验思路: {idea.get('title', '')}
算法描述: {idea.get('algorithm_description', '')}
推荐数据集: {idea.get('recommended_dataset', '')}

相关论文: {', '.join(p.get('title', '') for p in papers[:5])}

请按以下结构撰写研究方案（Markdown 格式，2000-4000 字）。**必须在「实验设计」章节中明确列出所使用的数据集（含名称、来源、规模、下载链接）**：

## 1. 研究背景与意义
## 2. 相关工作（简要回顾）
## 3. 研究问题定义
## 4. 提出的方法
## 5. 数据集说明（列出所有将使用的数据集，包括名称、来源、规模、获取方式）
## 6. 实验设计
## 7. 预期贡献
## 8. 时间规划
## 参考文献"""

    if revision_feedback.strip():
        prompt += f"\n\n用户对上一版方案的修改意见（请逐条落实）：\n{revision_feedback.strip()[:2000]}"

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=3, module="research_proposal",
        system_prompt="你是资深科研人员，擅长撰写研究方案。你必须使用中文撰写所有内容，严禁输出英文段落。",
    )
    return response

