"""智能对话路由 —— 跨阶段共享的对话端点（含智能路由 + LLM 理解）"""

import re
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..database import (
    add_chat_message, clear_chat_history, get_chat_history,
    get_session, update_session,
)
from ..workflow_state import clear_downstream_state as _clear_downstream_state
from ..job_manager import job_manager
from ..services.feedback_context import set_turn_context
from ..services.llm_service import LLMService

router = APIRouter()

# 每轮对话携带的历史条数（user + assistant 各算一条）
CHAT_HISTORY_LIMIT = 20

# ── 模块关键词映射 ───────────────────────────

STAGE_KEYWORDS: dict[int, list[tuple[list[str], str]]] = {
    1: [
        (["上传", "upload", "元数据", "metadata", "矫正", "校验", "验证元数据"], "upload"),
        (["聚类", "cluster", "主题划分", "主题分类", "主题聚类", "重新聚类", "再聚类"], "cluster"),
        (["搜索", "检索", "下载论文", "search", "arxiv", "download", "论文下载", "主题选择", "重新搜索", "再搜索", "重新检索"], "search"),
        (["论文卡片", "选择论文", "最终论文", "论文筛选", "勾选", "筛选论文"], "final_selection"),
    ],
    2: [
        (["知识图谱", "kg", "knowledge graph", "图谱可视化", "图谱"], "kg"),
        (["综述", "文献综述", "review", "literature", "撰写综述", "生成综述", "重新生成综述"], "review"),
    ],
    3: [
        (["研究空白", "gap", "空白识别", "推荐研究", "空白", "研究问题", "创新点", "研究方向"], "gaps"),
        (["实验思路", "实验设计", "算法设计", "ideas", "实验方案", "思路"], "ideas"),
        (["研究方案", "proposal", "方案撰写", "生成方案", "开题", "开题报告", "研究计划", "重新写方案"], "proposal"),
    ],
    4: [
        (["实验计划", "实验代码", "生成代码", "实验方案", "plan", "experiment plan", "代码生成"], "experiment_plan"),
        (["运行实验", "跑实验", "执行代码", "实验结果", "run experiment", "自动纠错", "运行代码", "跑代码", "重新运行"], "experiment_results"),
        (["实验", "代码", "运行", "纠错", "experiment"], "experiment_plan"),
    ],
    5: [
        (["大纲", "outline", "论文大纲", "生成大纲", "重新生成大纲"], "outline"),
        (["撰写", "写作", "全文", "正文", "write", "paper", "生成论文", "论文内容", "论文全文", "论文撰写", "写论文"], "writing"),
        (["评审", "同行评审", "peer review", "审稿", "重新评审", "再审"], "peer_review"),
    ],
}

# 否定/重做信号词（检测用户不满意或想要重做）
_NEGATION_WORDS = [
    "不满意", "不好", "太差", "不行", "不对", "不理想", "有问题",
    "重来", "换一个", "再试", "再生成", "重新生成", "重新做", "重做",
    "重新", "再来", "改写", "重写", "修改", "改一下", "调整",
    "redo", "regenerate", "retry", "重新来过", "推倒重来",
]

# 中文数字映射
_CN_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5}

# 阶段别名（"第一阶段" / "阶段一" / "stage 1" 等的变体）
_STAGE_ALIASES: dict[str, int] = {
    "论文搜索": 1, "搜索下载": 1, "文献检索": 1, "论文检索": 1,
    "论文分析": 2, "文献分析": 2, "文献综述": 2, "论文综述": 2,
    "研究方案": 3, "方案撰写": 3, "开题": 3, "研究设计": 3,
    "实验": 4, "跑实验": 4, "做实验": 4, "代码实验": 4,
    "论文撰写": 5, "写论文": 5, "撰写论文": 5, "写作": 5,
}

# 阶段内模块别名（自然语言 → module key）
_MODULE_ALIASES: dict[str, tuple[int, str]] = {
    "聚类": (1, "cluster"), "主题聚类": (1, "cluster"), "重新聚类": (1, "cluster"),
    "上传": (1, "upload"), "上传论文": (1, "upload"), "元数据": (1, "upload"),
    "搜索": (1, "search"), "搜索论文": (1, "search"), "检索": (1, "search"),
    "下载": (1, "search"), "下载论文": (1, "search"),
    "知识图谱": (2, "kg"), "图谱": (2, "kg"),
    "综述": (2, "review"), "文献综述": (2, "review"), "写综述": (2, "review"),
    "研究空白": (3, "gaps"), "空白": (3, "gaps"), "gap": (3, "gaps"),
    "实验思路": (3, "ideas"), "思路": (3, "ideas"), "实验设计": (3, "ideas"),
    "研究方案": (3, "proposal"), "方案": (3, "proposal"), "开题报告": (3, "proposal"),
    "实验计划": (4, "experiment_plan"), "计划": (4, "experiment_plan"),
    "运行": (4, "experiment_results"), "运行实验": (4, "experiment_results"),
    "实验结果": (4, "experiment_results"), "跑代码": (4, "experiment_results"),
    "大纲": (5, "outline"), "论文大纲": (5, "outline"),
    "写论文": (5, "writing"), "撰写全文": (5, "writing"), "全文": (5, "writing"),
    "评审": (5, "peer_review"), "同行评审": (5, "peer_review"), "审稿": (5, "peer_review"),
}


def _route_message(message: str, current_stage: int, current_module: str = "") -> tuple[int, str]:
    """根据用户消息智能定位目标阶段和模块。

    路由策略（按优先级）：
    1. 明确阶段 + 模块引用（"第3阶段重新生成研究方案"）
    2. 回溯/跳转请求（"回到阶段2"、"跳转到实验阶段"）
    3. 模块别名直接匹配（不需要阶段号，从模块反查阶段）
    4. 关键词加权评分（STAGE_KEYWORDS 匹配）
    5. 否定词 + 上下文推断（"不满意" → 当前阶段+模块）
    6. 兜底：保持当前上下文

    返回 (target_stage, target_module)。
    """
    text = message.strip()
    text_lower = text.lower()

    # ── Strategy 1: 明确阶段引用 ──
    # 匹配: "第3阶段", "阶段三", "stage 2", "第2阶段重新生成方案"
    stage_match = re.search(
        r"(?:第|stage\s*)([1-5一二三四五两])\s*(?:阶段|stage)|"
        r"(?:阶段|stage)\s*([1-5一二三四五两])",
        text_lower
    )
    if stage_match:
        raw = stage_match.group(1) or stage_match.group(2)
        stage = int(raw) if raw.isdigit() else _CN_DIGITS.get(raw, 1)

        # 在该阶段下匹配具体模块
        for keywords, module in STAGE_KEYWORDS.get(stage, []):
            if any(kw in text_lower for kw in keywords):
                return stage, module
        # 无具体模块 → 返回该阶段第一个模块
        first_module = STAGE_KEYWORDS.get(stage, [([""], "general")])[0][1]
        return stage, first_module

    # ── Strategy 2: 回溯/跳转请求 ──
    back_patterns = [
        r"(?:回[到退]|重[做新生]|再[来次]|跳转?[到至]|去往?|前往?|切换[到至]?).*?(?:阶段|stage)\s*([1-5一二三四五两])",
        r"(?:阶段|stage)\s*([1-5一二三四五两]).*?(?:回[到退]|重[做新生]|再[来次])",
    ]
    for pat in back_patterns:
        back_match = re.search(pat, text_lower)
        if back_match:
            raw = back_match.group(1)
            stage = int(raw) if raw.isdigit() else _CN_DIGITS.get(raw, 1)
            first_module = STAGE_KEYWORDS.get(stage, [([""], "general")])[0][1]
            return stage, first_module

    # ── Strategy 3: 阶段别名匹配 ──
    # 用户说"去实验阶段"、"跳到论文分析"
    for alias, stage in _STAGE_ALIASES.items():
        if alias in text:
            # 检查是否有更具体的模块别名
            for mod_alias, (mod_stage, mod_key) in _MODULE_ALIASES.items():
                if mod_alias in text and mod_stage == stage:
                    return stage, mod_key
            first_module = STAGE_KEYWORDS.get(stage, [([""], "general")])[0][1]
            return stage, first_module

    # ── Strategy 4: 模块别名直接匹配（从模块反查阶段） ──
    for alias, (stage, module) in _MODULE_ALIASES.items():
        if alias in text_lower:
            return stage, module

    # ── Strategy 5: 关键词加权评分 ──
    scored: dict[int, float] = {}
    matched_modules: dict[int, str] = {}
    for stage, modules in STAGE_KEYWORDS.items():
        score = 0.0
        for keywords, module in modules:
            kw_matches = sum(1 for kw in keywords if kw in text_lower)
            if kw_matches:
                # 长关键词（≥3 字）精确匹配权重更高
                exact_long = any(len(kw) >= 3 and kw in text_lower for kw in keywords)
                weight = 2.0 if exact_long else (1.0 if kw_matches >= 2 else 0.5)
                score += weight * kw_matches
                if stage not in matched_modules or weight > 1.0:
                    matched_modules[stage] = module
        if score > 0:
            scored[stage] = score

    if scored:
        best_stage = max(scored, key=scored.get)
        best_module = matched_modules.get(best_stage, current_module)
        return best_stage, best_module

    # ── Strategy 6: 否定信号 + 上下文推断 ──
    has_negation = any(nw in text_lower for nw in _NEGATION_WORDS)
    if has_negation:
        # 用户表达了不满但未指定目标，定位到当前阶段和模块
        return current_stage, current_module

    # ── Strategy 7: "帮我" / "请" + 模糊请求 → 保持当前上下文 ──
    if any(kw in text for kw in ["帮我", "请帮", "能不能", "可以", "可否"]):
        return current_stage, current_module

    # ── Strategy 8: 兜底 ──
    return current_stage, current_module


def _summarize_regeneration(stage: int, module: str, result) -> str:
    """把结构化重做结果压成一条助手消息：可回显，也可作为下一轮对话上下文。"""
    if isinstance(result, dict):
        if isinstance(result.get("reply"), str):
            return result["reply"][:500]
        if isinstance(result.get("content"), str):
            return f"已按反馈重新生成阶段{stage}「{module}」：{result['content'][:300]}"
        keys = [k for k in result if k not in ("success", "attempt")]
        return f"已重新生成阶段{stage}「{module}」，产出字段：{', '.join(keys[:8])}"
    if isinstance(result, str):
        return f"已重新生成阶段{stage}「{module}」：{result[:300]}"
    return f"已重新生成阶段{stage}「{module}」。"


@router.post("/message")
async def chat_message(request: dict):
    """发送对话消息，智能路由到目标阶段+模块，触发重新生成。

    请求体：
    - session_id: 会话 ID
    - message: 用户消息（自然语言）
    - stage: 当前所在阶段（前端传入）
    - module: 当前所在模块（前端传入）

    返回：
    - job_id: 异步任务 ID
    - stage: 路由目标阶段
    - module: 路由目标模块
    - routed: 是否发生了路由跳转
    - reset_downstream: 需要清除的下游起始阶段（从该阶段开始清除）
    - message: 人类可读的路由决策信息
    """
    session_id = request.get("session_id", "")
    message = request.get("message", "")
    stage = request.get("stage", 1)
    module = request.get("module", "")

    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    # ── 多轮对话：先落库本轮用户输入，再取最近历史作为上下文 ──
    if message.strip():
        await add_chat_message(session_id, "user", message)
    history = await get_chat_history(session_id, limit=CHAT_HISTORY_LIMIT)
    if not history or history[-1]["role"] != "user":
        history = history + [{"role": "user", "content": message or "请继续", "timestamp": ""}]

    # ── 智能路由 ──
    current_stage = session.get("current_stage", stage)
    target_stage, target_module = _route_message(message, current_stage, module)

    routed = (target_stage != stage) or (target_module != module)

    # CORE FIX: 始终清除目标阶段及下游的数据
    # 之前只在下行跳转时清除（target_stage < current_stage），导致同级重新生成时
    # 前端 store 中下游数据未清除、侧边栏状态不更新。
    need_reset = target_stage <= current_stage
    if need_reset:
        state = session.get("state", {})
        state = _clear_downstream_state(state, target_stage)
        stage_status = session.get("stage_status", {})
        # 将目标阶段及下游所有阶段状态设为 pending（保留键，不删除）
        for s in range(target_stage, 6):
            stage_status[str(s)] = "pending"
        await update_session(
            session_id,
            state=state,
            current_stage=target_stage,
            stage_status=stage_status,
        )
        # 重新加载
        session = await get_session(session_id)
        if not session:
            return JSONResponse({"error": "会话异常"}, status_code=500)

    state = session.get("state", {})

    # 构建模块显示名
    module_label = {
        "upload": "论文上传与元数据矫正", "cluster": "主题聚类",
        "search": "论文检索与下载", "final_selection": "论文筛选",
        "kg": "知识图谱", "review": "文献综述",
        "gaps": "研究空白识别", "ideas": "实验思路推荐",
        "proposal": "研究方案撰写",
        "experiment_plan": "实验计划生成", "experiment_results": "实验运行",
        "outline": "论文大纲", "writing": "论文撰写", "peer_review": "同行评审",
    }.get(target_module, target_module)

    async def _regenerate():
        # 本轮反馈 + 近期历史绑定到任务上下文：JobManager 的 create_task 会复制
        # context，各会话、各任务只会读到自己那一轮的对话，互不串扰。
        # 之后所有 service 的 generate_full/generate 调用都会自动带上用户意见。
        set_turn_context(message, history[:-1])
        llm = LLMService(session_id=session_id)

        # ============ Stage 1 ============
        if target_stage == 1:
            if target_module in ("cluster", "clustering"):
                papers = state.get("final_papers", []) or state.get("uploaded_papers", [])
                from ..services.cluster_service import cluster_papers
                result = await cluster_papers(papers, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["topic_clusters"] = result
                st.pop("selected_topic", None); st.pop("downloaded_papers", None); st.pop("final_papers", None)
                await update_session(session_id, state=st)
                return {"clusters": result}

            elif target_module in ("search", "topic_selection"):
                topic = state.get("selected_topic", {})
                # 使用完整的五源并行搜索
                from ..services.paper_service import (
                    search_arxiv, search_semantic_scholar, search_openalex,
                    search_crossref, search_dblp,
                )
                import asyncio
                keywords = topic.get("keywords", [])[:6]
                name = topic.get("name", "")
                query = f"{name} {' '.join(keywords)}"

                # 五源并行
                results = await asyncio.gather(
                    search_arxiv(query, max_results=20),
                    search_semantic_scholar(query, max_results=20),
                    search_openalex(query, max_results=20),
                    search_crossref(query, max_results=20),
                    search_dblp(query, max_results=20),
                    return_exceptions=True,
                )
                # 处理异常结果
                arxiv_papers = results[0] if not isinstance(results[0], Exception) else []
                ss_papers = results[1] if not isinstance(results[1], Exception) else []
                oa_papers = results[2] if not isinstance(results[2], Exception) else []
                cr_papers = results[3] if not isinstance(results[3], Exception) else []
                dl_papers = results[4] if not isinstance(results[4], Exception) else []

                all_papers = arxiv_papers + ss_papers + oa_papers + cr_papers + dl_papers

                # 去重
                seen = set()
                merged = []
                for p in all_papers:
                    t = (p.get("title", "")).lower().strip()
                    if t and t not in seen:
                        seen.add(t)
                        merged.append(p)

                s = await get_session(session_id); st = s.get("state", {})
                st["downloaded_papers"] = merged
                await update_session(session_id, state=st)
                return {"downloaded_papers": merged, "papers": merged}

            elif target_module in ("upload", "metadata_correction"):
                papers = state.get("uploaded_papers", [])
                from ..services.paper_service import correct_paper_metadata
                corrected = []
                for p in papers:
                    c = await correct_paper_metadata(p, session_id=session_id)
                    corrected.append(c)
                s = await get_session(session_id); st = s.get("state", {})
                st["uploaded_papers"] = corrected
                await update_session(session_id, state=st)
                return {"papers": corrected}

        # ============ Stage 2 ============
        elif target_stage == 2:
            if target_module in ("kg", "knowledge_graph"):
                papers = state.get("final_papers", [])
                from ..services.knowledge_graph import extract_knowledge_graph
                kg = await extract_knowledge_graph(papers, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["knowledge_graph"] = kg
                await update_session(session_id, state=st)
                return kg

            elif target_module in ("review", "literature_review"):
                papers = state.get("final_papers", [])
                from ..services.review_service import generate_literature_review
                content = await generate_literature_review(papers, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {})
                st["literature_review_content"] = content
                await update_session(session_id, state=st)
                return {"content": content}

        # ============ Stage 3 ============
        elif target_stage == 3:
            if target_module in ("gaps", "research_gaps"):
                papers = state.get("final_papers", [])
                review = state.get("literature_review_content", "")
                kg = state.get("knowledge_graph")
                from ..services.proposal_service import identify_research_gaps
                gaps = await identify_research_gaps(papers, review, kg, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["research_gaps"] = gaps
                st.pop("selected_gap", None); st.pop("experiment_ideas", None)
                st.pop("selected_experiment", None); st.pop("research_proposal_content", None)
                await update_session(session_id, state=st)
                return {"gaps": gaps}

            elif target_module in ("ideas", "experiment_ideas"):
                gap = state.get("selected_gap", {})
                papers = state.get("final_papers", [])
                from ..services.proposal_service import generate_experiment_ideas
                ideas = await generate_experiment_ideas(gap, papers, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["experiment_ideas"] = ideas
                st.pop("selected_experiment", None); st.pop("research_proposal_content", None)
                await update_session(session_id, state=st)
                return {"ideas": ideas}

            elif target_module in ("proposal", "research_proposal"):
                gap = state.get("selected_gap", {})
                idea = state.get("selected_experiment", {})
                papers = state.get("final_papers", [])
                review = state.get("literature_review_content", "")
                from ..services.proposal_service import generate_research_proposal
                content = await generate_research_proposal(gap, idea, papers, review, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {})
                st["research_proposal_content"] = content
                await update_session(session_id, state=st)
                return {"content": content}

        # ============ Stage 4 ============
        elif target_stage == 4:
            if target_module in ("experiment", "experiment_plan"):
                proposal = state.get("research_proposal_content", "")
                idea = state.get("selected_experiment", {})
                from ..services.experiment_service import generate_experiment_plan
                plan = await generate_experiment_plan(proposal, idea, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["experiment_plan"] = plan
                st.pop("experiment_results", None)
                await update_session(session_id, state=st)
                return plan

            elif target_module in ("experiment_results",):
                # 重新运行实验：需要已有的实验计划
                plan = state.get("experiment_plan")
                if not plan:
                    # 无计划时先生成计划
                    proposal = state.get("research_proposal_content", "")
                    idea = state.get("selected_experiment", {})
                    from ..services.experiment_service import generate_experiment_plan
                    plan = await generate_experiment_plan(proposal, idea, session_id=session_id)
                    s = await get_session(session_id); st = s.get("state", {}); st["experiment_plan"] = plan
                    await update_session(session_id, state=st)
                # 返回 plan 以便前端触发运行
                return {"experiment_plan": plan, "needs_rerun": True}

        # ============ Stage 5 ============
        elif target_stage == 5:
            if target_module == "outline":
                proposal = state.get("research_proposal_content", "")
                results = state.get("experiment_results")
                from ..services.writing_service import generate_outline
                outline = await generate_outline(proposal, results, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["paper_outline"] = outline
                st.pop("final_paper_content", None); st.pop("peer_review", None)
                await update_session(session_id, state=st)
                return outline

            elif target_module in ("writing", "write_paper"):
                outline = state.get("paper_outline", {})
                proposal = state.get("research_proposal_content", "")
                results = state.get("experiment_results")
                papers = state.get("final_papers", [])
                from ..services.writing_service import write_full_paper
                sections = await write_full_paper(outline, proposal, results, papers, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["final_paper_content"] = sections
                st.pop("peer_review", None)
                await update_session(session_id, state=st)
                return sections

            elif target_module == "peer_review":
                sections = state.get("final_paper_content", {})
                from ..services.writing_service import peer_review_paper
                review = await peer_review_paper(sections, session_id=session_id)
                s = await get_session(session_id); st = s.get("state", {}); st["peer_review"] = review
                await update_session(session_id, state=st)
                return review

        # ── Default: 多轮对话回复（携带持久化历史，而非单条消息） ──
        response_text = ""
        async for chunk in llm.chat(
            history,
            stage=target_stage, module=target_module,
            system_prompt=(
                "你是 AI 科研助手，正在与用户进行多轮科研协作。请结合历史对话理解指代与延续要求，"
                f"当前定位为阶段{target_stage}的「{module_label}」模块；"
                "请针对用户最新一句话给出具体的修改方案或重新生成的内容。"
            ),
        ):
            response_text += chunk
        return {"reply": response_text}

    async def _tracked_regenerate():
        """重做完成后把助手侧结果落库，形成可延续的多轮对话。"""
        try:
            result = await _regenerate()
            await add_chat_message(
                session_id, "assistant",
                _summarize_regeneration(target_stage, target_module, result),
            )
            return result
        except Exception as exc:
            await add_chat_message(session_id, "assistant", f"本轮处理未完成：{exc}")
            raise

    job_id = await job_manager.create_job(_tracked_regenerate)

    # 构建提示信息
    if routed or need_reset:
        if need_reset and target_stage < current_stage:
            hint = f"已定位到阶段{target_stage}「{module_label}」，并清除阶段{target_stage+1}-5 的数据。正在重新生成..."
        elif need_reset:
            hint = f"正在根据您的反馈重新生成阶段{target_stage}「{module_label}」（已同步清除下游数据）..."
        else:
            hint = f"已定位到阶段{target_stage}「{module_label}」，正在重新生成..."
    else:
        hint = f"正在根据您的反馈重新生成「{module_label}」..."

    return {
        "job_id": job_id,
        "message": hint,
        "stage": target_stage,
        "module": target_module,
        "routed": routed,
        "reset_downstream": need_reset,
        "module_label": module_label,
    }


@router.get("/message/{job_id}/status")
async def chat_job_status(job_id: str):
    return job_manager.get_status(job_id)


@router.get("/message/{job_id}/result")
async def chat_job_result(job_id: str):
    r = job_manager.get_result(job_id)
    if r is None:
        return JSONResponse({"error": "未完成"}, status_code=404)
    return r


@router.get("/{session_id}/history")
async def chat_history(session_id: str, limit: int = CHAT_HISTORY_LIMIT):
    """返回持久化的多轮对话历史；刷新页面或切换会话后可据此恢复上下文。"""
    messages = await get_chat_history(session_id, limit=limit)
    return {"session_id": session_id, "count": len(messages), "messages": messages}


@router.delete("/{session_id}/history")
async def reset_chat_history(session_id: str):
    """清空该会话的对话历史（不影响阶段产物）。"""
    return {"success": await clear_chat_history(session_id)}
