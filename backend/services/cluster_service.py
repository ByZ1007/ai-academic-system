"""主题聚类服务 —— 基于大模型的论文主题聚类"""

import json
from .llm_service import LLMService


async def cluster_papers(
    papers: list[dict],
    session_id: str = "",
) -> list[dict]:
    """
    将论文按主题聚类为 3-5 个分组。
    每个聚类包含：名称、描述、关键词、论文 ID 列表、评估分数。

    参数:
        papers: 论文列表 [{"id": ..., "title": ..., "abstract": ..., "keywords": [...]}, ...]
        session_id: WebSocket 会话 ID
    返回:
        [{"id": "c1", "name": "...", "description": "...", "keywords": [...],
          "paper_ids": [...], "coherence_score": 0.9, "distinctiveness_score": 0.85, "coverage_score": 0.9}, ...]
    """
    llm = LLMService(session_id=session_id)

    # 构建论文摘要列表
    paper_list = []
    for p in papers:
        paper_list.append({
            "id": p.get("id", ""),
            "title": p.get("title", ""),
            "abstract": p.get("abstract", "")[:500],
            "keywords": p.get("keywords", []),
        })

    prompt = f"""你是一个计算机科学领域的前沿研究专家。请深入分析以下论文，识别出 3-5 个有明确研究价值的方向进行聚类。

论文列表：
{json.dumps(paper_list, ensure_ascii=False, indent=2)}

聚类要求：
- 每个聚类必须聚焦一个具体的研究问题或技术方向，不能是宽泛的领域名（如"人工智能"）
- 聚类名应直接体现研究内容（如"群体智能驱动的LLM协作框架"而非"LLM研究"）
- 描述需说明该方向要解决什么问题、采用什么方法
- 每个聚类至少包含 2 篇论文
- 优先识别跨论文的新兴研究方向和方法论共性
- 所有论文至少被分配到一个聚类

评分标准：
- coherence_score：聚类内论文在问题、方法、实验上的一致性（0-1）
- distinctiveness_score：该聚类主题与其他聚类的区分度，避免主题重叠（0-1）
- coverage_score：该聚类覆盖的论文占比（0-1）

请严格按以下 JSON 格式输出（不要输出其他内容）：
```json
{{
  "clusters": [
    {{
      "id": "c1",
      "name": "具体的研究方向名称",
      "description": "该方向的研究问题、方法和意义的简要描述（2-3句话）",
      "keywords": ["英文关键词1", "英文关键词2", "英文关键词3", "英文关键词4", "英文关键词5"],
      "paper_ids": ["论文id1", "论文id2"],
      "coherence_score": 0.0,
      "distinctiveness_score": 0.0,
      "coverage_score": 0.0
    }}
  ]
}}
```"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt,
        stage=1,
        module="clustering",
        system_prompt="你是一个科研论文主题聚类专家。请严格按 JSON 格式输出。",
    )

    # 提取 JSON
    try:
        # 尝试从 markdown 代码块中提取
        if "```json" in response:
            json_start = response.index("```json") + 7
            json_end = response.index("```", json_start)
            response = response[json_start:json_end].strip()
        elif "```" in response:
            json_start = response.index("```") + 3
            json_end = response.index("```", json_start)
            response = response[json_start:json_end].strip()

        data = json.loads(response)
        clusters = data.get("clusters", [])
        if not isinstance(clusters, list) or not clusters:
            raise ValueError("没有可用的研究方向")
        return clusters
    except (ValueError, AttributeError) as exc:
        raise ValueError("聚类结果格式无效，请重试。") from exc
