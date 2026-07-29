from __future__ import annotations

import argparse
from pathlib import Path

from app.schemas.domain import DataClassification

from .retrieval_benchmark import (
    BenchmarkDocument,
    BenchmarkQuery,
    RetrievalBenchmarkDataset,
)

PUBLIC_DOCUMENTS = (
    (
        "uav-regulation",
        "无人驾驶航空器飞行管理暂行条例（公开摘要）",
        "无人驾驶航空器按照性能指标分类管理，飞行活动应遵守空域、识别信息、"
        "操控人员和运行安全等公开规定。本摘要只用于检索评测，不替代政策正文。",
        "无人驾驶航空器 分类 空域 识别信息",
        "https://xzfg.moj.gov.cn/front/law/detail?LawID=1663&Query=",
    ),
    (
        "ccar-92",
        "民用无人驾驶航空器运行安全管理规则（公开摘要）",
        "CCAR-92对民用无人驾驶航空器运行人、运行合格证、登记、操控员和运行"
        "安全管理提出要求。本摘要只用于检索评测。",
        "CCAR-92 运行合格证 登记 操控员",
        "https://www.caac.gov.cn/PHONE/XXGK_17/XXGK/MHGZ/202401/t20240103_222566.html",
    ),
    (
        "airspace-classification",
        "国家空域基础分类方法（公开摘要）",
        "国家空域基础分类方法将空域划分为A、B、C、D、E、G、W七类，并说明"
        "相应服务和飞行要求。本摘要只用于检索评测。",
        "空域分类 A B C D E G W",
        "https://www.caac.gov.cn/PHONE/XXGK_17/XXGK/TZTG/202312/t20231221_222397.html",
    ),
    (
        "general-aviation-plan",
        "通用航空装备创新应用实施方案（2024—2030年）（公开摘要）",
        "实施方案以应用场景创新为牵引，推进通用航空装备在应急救援、物流配送、"
        "城市空中交通等领域的示范应用。本摘要只用于检索评测。",
        "通用航空装备 应急救援 物流配送 城市空中交通",
        "https://www.miit.gov.cn/zwgk/zcwj/wjfb/tz/art/2024/"
        "art_4ce8d09c15ee4fb1aefc3d5dfbbb6584.html",
    ),
)


TOPICS = (
    ("城市管理部门", "urban_governance_inspection", "违法建设点位", "问题清单"),
    ("城市管理部门", "urban_governance_inspection", "生活垃圾暴露点", "标注影像"),
    ("水务部门", "urban_governance_inspection", "河道漂浮物", "巡查报告"),
    ("应急部门", "emergency_flood_control", "重点堤防", "灾情快报"),
    ("交通部门", "infrastructure_inspection", "跨河桥梁", "缺陷清单"),
    ("住建部门", "infrastructure_inspection", "燃气管线", "标注影像"),
    ("自然资源部门", "emergency_flood_control", "地质灾害隐患点", "现场影像"),
    ("农业农村部门", "urban_governance_inspection", "高标准农田", "长势记录"),
    ("林业部门", "emergency_flood_control", "森林火情风险点", "风险点清单"),
    ("生态环境部门", "urban_governance_inspection", "重点排污口", "巡查报告"),
    ("运维单位", "infrastructure_inspection", "输电线路", "缺陷清单"),
    ("交通部门", "urban_governance_inspection", "低空物流节点", "运行记录"),
    ("应急部门", "emergency_flood_control", "医疗救援转运点", "响应记录"),
)


def build_dataset() -> RetrievalBenchmarkDataset:
    documents: list[BenchmarkDocument] = []
    keywords: dict[str, str] = {}
    for document_id, title, content, keyword, source_url in PUBLIC_DOCUMENTS:
        documents.append(
            BenchmarkDocument(
                document_id=document_id,
                title=title,
                content=content,
                jurisdiction_id="national",
                department_id=None,
                scenario_types=["general"],
                data_classification=DataClassification.PUBLIC,
                source_url=source_url,
            )
        )
        keywords[document_id] = keyword

    jurisdictions = ("A区", "B区", "C区")
    for topic_index, (department, scenario, object_name, output) in enumerate(TOPICS):
        for variant in (1, 2):
            document_id = f"synthetic-{topic_index + 1:02d}-{variant}"
            jurisdiction = jurisdictions[topic_index % len(jurisdictions)]
            title = f"{jurisdiction}{department}{object_name}合成需求样例{variant}"
            content = (
                f"这是明确标记为synthetic的合成材料。{department}在{jurisdiction}围绕"
                f"{object_name}开展辅助巡查，形成{output}，所有疑似结果均须人工复核；"
                f"样例版本{variant}只用于需求工程和检索评测。"
            )
            documents.append(
                BenchmarkDocument(
                    document_id=document_id,
                    title=title,
                    content=content,
                    jurisdiction_id=jurisdiction,
                    department_id=department,
                    scenario_types=[scenario],
                    data_classification=DataClassification.SYNTHETIC,
                )
            )
            keywords[document_id] = f"{department} {object_name} {output} 样例版本{variant}"

    queries: list[BenchmarkQuery] = []
    patterns = (
        "{keyword}有哪些要求？",
        "请检索{keyword}的依据。",
        "开展{keyword}时需要关注什么？",
        "哪个材料说明了{keyword}？",
    )
    for document in documents:
        keyword = keywords[document.document_id]
        for variant, pattern in enumerate(patterns, start=1):
            queries.append(
                BenchmarkQuery(
                    query_id=f"q-{document.document_id}-{variant}",
                    text=pattern.format(keyword=keyword),
                    jurisdiction_id=document.jurisdiction_id,
                    department_id=document.department_id,
                    scenario_type=document.scenario_types[0],
                    relevant_document_ids={document.document_id: 3},
                )
            )
    return RetrievalBenchmarkDataset(
        version="retrieval-benchmark-v2.0.0",
        description=(
            "阶段8共享语料检索消融集：4条官方政策有界摘要、26条合成部门材料、"
            "120条人工规则生成并可复核的标注查询。"
        ),
        documents=documents,
        queries=queries,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the versioned stage-eight benchmark")
    parser.add_argument(
        "--output", type=Path, default=Path("data/eval/retrieval_benchmark_v2.json")
    )
    args = parser.parse_args()
    dataset = build_dataset()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(dataset.model_dump_json(indent=2), encoding="utf-8", newline="\n")
    print(f"documents={len(dataset.documents)} queries={len(dataset.queries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
