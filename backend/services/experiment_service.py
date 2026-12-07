"""实验服务 —— 代码生成 + 自动修复 + 实验设计文档"""

import json as _json
from pathlib import Path

from .llm_service import LLMService
from ..config import SESSIONS_DIR


async def generate_experiment_plan(
    proposal_content: str, experiment_idea: dict, session_id: str = "",
) -> dict:
    """根据研究方案生成实验计划（含代码）"""
    llm = LLMService(session_id=session_id)

    prompt = f"""根据以下研究方案和实验思路，生成完整的 Python 实验代码。

研究方案摘要: {proposal_content[:2000]}

实验思路: {experiment_idea.get('title', '')}
算法描述: {experiment_idea.get('algorithm_description', '')}
推荐数据集: {experiment_idea.get('recommended_dataset', '')}

请生成完整的 Python 实验代码，必须满足以下要求：

【强制要求 — 代码必须输出可验证的结果】
1. 代码启动后立即 print("===== 实验开始 =====") 和时间戳
2. 每个关键步骤 print 进度（如 "加载数据...", "训练模型...", "评估结果..."）
3. 最终必须 print 所有评估指标（准确率、F1、耗时等具体数值）
4. 代码结束时 print("===== 实验完成 =====")
5. 将结果同时写入 result.json 文件作为备份

【健壮性要求】
- 优先使用 sklearn 内置数据集（make_classification、load_iris、load_digits 等）作为数据来源
- 所有外部依赖使用 try/except ImportError 包装，失败时提供替代方案
- 图表保存为 PNG 文件（使用非交互式 matplotlib backend: 'Agg'）
- 总运行时间控制在 3 分钟内
- 避免使用需要大量内存或 GPU 的模型

【依赖限制】
- 只使用纯 Python 实现的轻量库：numpy, scikit-learn, matplotlib
- 禁止使用 torch, tensorflow, transformers 等深度学习框架
- 如果原算法需要深度学习，请用 sklearn 的 MLPClassifier 或简化版本替代

请用以下格式输出：
```python
# experiment.py
# 依赖: pip install numpy scikit-learn matplotlib
# 数据集: sklearn内置数据集
# 运行: python experiment.py

...完整代码（含 print 输出和 result.json 写入）...
```

代码之后，附上：
```json
{{"dataset": "数据集名称", "dependencies": ["库1", "库2"], "platform": "Python 3.12, CPU", "expected_metrics": ["accuracy", "f1", "time"]}}
```"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=4, module="experiment_plan",
        system_prompt="你是资深算法工程师，请生成可运行的完整 Python 实验代码。代码必须包含丰富的 print 输出，每个步骤都要打印进度。必须使用 sklearn 内置数据集作为数据来源。",
    )

    code = ""
    metadata = {}
    if "```python" in response:
        s = response.index("```python") + 9
        e = response.index("```", s)
        code = response[s:e].strip()
    if "```json" in response:
        s = response.rindex("```json") + 7
        e = response.index("```", s)
        try:
            metadata = _json.loads(response[s:e].strip())
        except Exception:
            pass

    if not code:
        raise ValueError("未提取到实验代码，请重新生成。")
    compile(code, "experiment.py", "exec")
    return {"code": code, "metadata": metadata, "full_response": response}


async def fix_experiment_code(
    original_code: str,
    stderr: str,
    stdout: str = "",
    attempt: int = 1,
    session_id: str = "",
) -> dict:
    """Send failing experiment code + error to LLM and get a corrected version."""
    llm = LLMService(session_id=session_id)

    prompt = f"""以下 Python 实验代码运行失败，请诊断错误并修复代码。

【运行错误（stderr）】
{stderr[:3000]}

【标准输出（stdout）】
{stdout[:1000] if stdout else "（无输出）"}

【当前尝试次数】第 {attempt} 次修复

【原始代码】
```python
{original_code[:5000]}
```

请修复所有错误。常见问题和修复策略：
- 缺少依赖库 → 添加 try/except 导入，提供 pip install 提示
- API 不可用 → 使用本地/内置数据集作为回退方案
- 语法错误 → 修正语法
- 类型错误 → 修正类型
- 数据下载失败 → 使用 sklearn 内置数据集（如 make_classification）作为回退
- 文件路径问题 → 使用相对路径或自动创建目录

请输出修复后的完整代码：
```python
...完整的修复后代码...
```

代码之后附上变更说明：
```json
{{"changes": "简要描述修改内容", "fixed": true}}
```"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=4, module="experiment_fix",
        system_prompt="你是资深调试工程师。请快速定位错误并给出修复后的完整 Python 代码。只输出代码和 JSON。",
    )

    code = ""
    changes = ""
    if "```python" in response:
        s = response.index("```python") + 9
        e = response.index("```", s)
        code = response[s:e].strip()
    else:
        code = original_code

    if "```json" in response:
        s = response.rindex("```json") + 7
        e = response.index("```", s)
        try:
            meta = _json.loads(response[s:e].strip())
            changes = meta.get("changes", "")
        except Exception:
            pass

    return {"code": code, "changes": changes, "attempt": attempt}


async def generate_experiment_design(
    proposal_content: str,
    experiment_idea: dict,
    experiment_plan: dict | None = None,
    session_id: str = "",
) -> dict:
    """根据研究方案和实验思路生成实验设计文档（Markdown），保存到 outputs/ 目录"""
    llm = LLMService(session_id=session_id)

    code_snippet = ""
    if experiment_plan and experiment_plan.get("code"):
        code_snippet = experiment_plan["code"][:3000]

    prompt = f"""请根据以下信息，撰写一份完整的《实验设计文档》（Markdown 格式）。

研究方案摘要:
{proposal_content[:2000]}

实验思路:
- 标题: {experiment_idea.get('title', '')}
- 算法描述: {experiment_idea.get('algorithm_description', '')}
- 推荐数据集: {experiment_idea.get('recommended_dataset', '')}
- 可行性评估: {experiment_idea.get('feasibility_assessment', '')}
- 计算需求: {experiment_idea.get('computational_requirements', '')}
- 预期结果: {experiment_idea.get('expected_outcomes', '')}

{'实验代码参考:' + chr(10) + code_snippet if code_snippet else '(实验代码尚未生成)'}

请撰写一份结构完整的实验设计文档，必须包含以下章节（使用 Markdown 标题 ##）：

## 1. 实验目标
- 研究问题陈述
- 实验假设
- 预期贡献

## 2. 数据集
- 数据集选择与描述
- 数据预处理方案
- 训练/验证/测试集划分策略

## 3. 实验方法
- 算法/模型设计详述
- 基线方法（Baseline）选择
- 评价指标（Metrics）定义与计算公式

## 4. 实验设置
- 软硬件环境
- 超参数配置
- 实验流程与步骤

## 5. 结果分析方案
- 结果呈现方式（图表类型）
- 统计显著性检验方法
- 消融实验设计

## 6. 可实现性评估
- 技术可行性
- 计算资源评估
- 潜在风险与应对策略

要求:
- 内容具体、可操作，避免空泛描述
- 使用学术语言，适合直接用于论文方法章节
- 公式使用 LaTeX 格式 ($...$)
- 表格使用 Markdown 表格格式"""

    response = await llm.generate_full(raise_on_error=True, use_output_constraints=False,
        prompt=prompt, stage=4, module="experiment_design",
        system_prompt="你是资深算法研究员，擅长撰写实验设计文档。请用学术语言撰写结构完整、内容具体的实验设计文档。",
    )

    content = response.strip()

    # Save to outputs directory
    if session_id:
        out_dir = Path(SESSIONS_DIR) / session_id / "outputs"
        out_dir.mkdir(parents=True, exist_ok=True)
        doc_path = out_dir / "experiment_design.md"
        doc_path.write_text(content, encoding="utf-8")
        return {"content": content, "path": str(doc_path)}

    return {"content": content, "path": ""}

