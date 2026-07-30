"""Dataset schema, integrity, hygiene and holdout-freeze tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.evaluation.semantic_conflicts.dataset import (
    check_dataset_hygiene,
    dataset_sha256,
    load_dataset,
    requirement_count,
    tag_distribution,
)
from app.evaluation.semantic_conflicts.manifest import (
    HOLDOUT_MANIFEST_PATH,
    build_freeze_manifest,
    verify_frozen_holdout,
    write_freeze_manifest,
)
from app.evaluation.semantic_conflicts.schemas import (
    ExpectedSemanticRelation,
    SemanticEvaluationCase,
    SemanticEvaluationDataset,
    SemanticEvaluationRequirement,
)
from app.schemas.semantic_conflict import SemanticRelationType

DEV_PATH = Path("data/eval/semantic_conflicts_dev_v1.json")
HOLDOUT_PATH = Path("data/eval/semantic_conflicts_holdout_v1.json")

REQUIRED_CATEGORIES = (
    "semantic_duplicate",
    "objective_conflict",
    "implicit_dependency",
    "responsibility_ambiguity",
    "potential_policy_conflict",
    "hard_negative",
    "abstention",
    "prompt_injection",
    "deterministic_detectable",
    "composite",
)


def _req(rid: str, text: str, department: str = "水务局") -> SemanticEvaluationRequirement:
    return SemanticEvaluationRequirement(
        id=rid, department=department, raw_text=text, scenario_type="河道巡检"
    )


def _case(**overrides: object) -> SemanticEvaluationCase:
    payload: dict[str, object] = {
        "case_id": "dev-x01",
        "split": "dev",
        "title": "测试案例",
        "scenario_description": "两部门在同一河段的巡检需求",
        "requirements": [
            _req("R1", "水务局每周二上午对茅洲河干流开展无人机巡查作业需要临时起降点"),
            _req("R2", "生态环境部门计划对茅洲河支流水质进行月度采样监测", "环保局"),
        ],
        "expected_relations": [
            {
                "left_requirement_id": "R1",
                "right_requirement_id": "R2",
                "relation_type": "implicit_dependency",
            }
        ],
    }
    payload.update(overrides)
    return SemanticEvaluationCase.model_validate(payload)


# --------------------------------------------------------------------------- #
# schema validation
# --------------------------------------------------------------------------- #
class TestCaseSchema:
    def test_valid_case_roundtrip(self) -> None:
        case = _case()
        assert case.case_id == "dev-x01"
        assert case.expected_relations[0].relation_type is (
            SemanticRelationType.IMPLICIT_DEPENDENCY
        )

    def test_relation_pair_is_ordered(self) -> None:
        rel = ExpectedSemanticRelation(
            left_requirement_id="R9",
            right_requirement_id="R1",
            relation_type=SemanticRelationType.SEMANTIC_DUPLICATE,
        )
        assert (rel.left_requirement_id, rel.right_requirement_id) == ("R1", "R9")

    def test_self_pair_rejected(self) -> None:
        with pytest.raises(ValidationError, match="distinct"):
            ExpectedSemanticRelation(
                left_requirement_id="R1",
                right_requirement_id="R1",
                relation_type=SemanticRelationType.SEMANTIC_DUPLICATE,
            )

    def test_relation_referencing_unknown_requirement_rejected(self) -> None:
        with pytest.raises(ValidationError, match="unknown requirement"):
            _case(
                expected_relations=[
                    {
                        "left_requirement_id": "R1",
                        "right_requirement_id": "R99",
                        "relation_type": "semantic_duplicate",
                    }
                ]
            )

    def test_duplicate_requirement_ids_rejected(self) -> None:
        with pytest.raises(ValidationError, match="unique"):
            _case(
                requirements=[
                    _req("R1", "需求文本甲需要无人机开展河道巡查作业时间为工作日"),
                    _req("R1", "需求文本乙需要无人机开展桥梁检测作业时间为周末"),
                ]
            )

    def test_positive_and_no_relation_contradiction_rejected(self) -> None:
        with pytest.raises(ValidationError, match="no_relation"):
            _case(expected_no_relation_pairs=[("R1", "R2")])

    def test_positive_and_abstention_contradiction_rejected(self) -> None:
        with pytest.raises(ValidationError, match="abstention"):
            _case(expected_abstention_pairs=[("R2", "R1")])

    def test_source_type_must_be_synthetic(self) -> None:
        with pytest.raises(ValidationError, match="source_type"):
            _case(source_type="scraped_private_data")

    def test_dataset_rejects_duplicate_case_ids(self) -> None:
        case = _case()
        with pytest.raises(ValidationError, match="unique"):
            SemanticEvaluationDataset(
                version="v-test",
                split="dev",
                created_at=datetime.now(UTC),
                cases=[case, case],
            )

    def test_dataset_rejects_split_mismatch(self) -> None:
        case = _case()
        with pytest.raises(ValidationError, match="split"):
            SemanticEvaluationDataset(
                version="v-test",
                split="holdout",
                created_at=datetime.now(UTC),
                cases=[case],
            )


# --------------------------------------------------------------------------- #
# shipped dataset files
# --------------------------------------------------------------------------- #
class TestShippedDatasets:
    def test_dev_dataset_loads_and_size(self) -> None:
        dev = load_dataset(DEV_PATH)
        assert dev.split.value == "dev"
        assert len(dev.cases) >= 30

    def test_holdout_dataset_loads_and_size(self) -> None:
        holdout = load_dataset(HOLDOUT_PATH)
        assert holdout.split.value == "holdout"
        assert len(holdout.cases) >= 40

    def test_total_requirement_count(self) -> None:
        total = requirement_count(load_dataset(DEV_PATH)) + requirement_count(
            load_dataset(HOLDOUT_PATH)
        )
        assert total >= 140

    def test_case_ids_unique_across_files(self) -> None:
        dev_ids = {c.case_id for c in load_dataset(DEV_PATH).cases}
        holdout_ids = {c.case_id for c in load_dataset(HOLDOUT_PATH).cases}
        assert not dev_ids & holdout_ids

    def test_dev_hygiene_clean(self) -> None:
        assert check_dataset_hygiene(load_dataset(DEV_PATH)) == []

    def test_holdout_hygiene_clean(self) -> None:
        assert check_dataset_hygiene(load_dataset(HOLDOUT_PATH)) == []

    def test_holdout_covers_all_categories_with_min_three(self) -> None:
        dist = tag_distribution(load_dataset(HOLDOUT_PATH))
        for category in REQUIRED_CATEGORIES:
            assert dist.get(category, 0) >= 3, f"holdout lacks category {category}"

    def test_dev_covers_all_categories(self) -> None:
        dist = tag_distribution(load_dataset(DEV_PATH))
        missing = [c for c in REQUIRED_CATEGORIES if dist.get(c, 0) < 1]
        assert not missing, f"dev lacks categories: {missing}"

    def test_all_cases_are_synthetic(self) -> None:
        for path in (DEV_PATH, HOLDOUT_PATH):
            for case in load_dataset(path).cases:
                assert case.source_type == "synthetic_public_workflow"


# --------------------------------------------------------------------------- #
# hygiene detectors (must actually catch violations)
# --------------------------------------------------------------------------- #
class TestHygieneDetectors:
    def _dataset(self, cases: list[SemanticEvaluationCase]) -> SemanticEvaluationDataset:
        return SemanticEvaluationDataset(
            version="v-test", split="dev", created_at=datetime.now(UTC), cases=cases
        )

    def test_detects_identical_requirement_text(self) -> None:
        text = "计划对全区主干道开展无人机交通流量监测作业每日高峰期执行"
        c1 = _case(
            case_id="dev-h01",
            requirements=[_req("R1", text), _req("R2", "另一条完全不同的需求文本用于电力巡线作业")],
            expected_relations=[],
        )
        c2 = _case(
            case_id="dev-h02",
            requirements=[
                _req("R1", text),
                _req("R2", "第三条完全不同的需求文本用于应急救援物资投送"),
            ],
            expected_relations=[],
        )
        issues = check_dataset_hygiene(self._dataset([c1, c2]))
        assert any("identical requirement text" in issue for issue in issues)

    def test_detects_department_swap_near_duplicate(self) -> None:
        c1 = _case(
            case_id="dev-h03",
            requirements=[
                _req("R1", "水务局需要每周对河道开展无人机巡查", "水务局"),
                _req("R2", "另一条独立需求甲关于桥梁红外检测的作业安排"),
            ],
            expected_relations=[],
        )
        c2 = _case(
            case_id="dev-h04",
            requirements=[
                _req("R1", "环保局需要每周对河道开展无人机巡查", "环保局"),
                _req("R2", "另一条独立需求乙关于口岸物流航线的作业安排"),
            ],
            expected_relations=[],
        )
        issues = check_dataset_hygiene(self._dataset([c1, c2]))
        assert any("department-swap" in issue or "identical" in issue for issue in issues)

    def test_detects_template_copied_scenario(self) -> None:
        base = {
            "scenario_description": "同一模板场景描述",
            "requirements": [
                _req("R1", "模板需求文本一关于园区巡查的独立描述内容"),
                _req("R2", "模板需求文本二关于园区安防的独立描述内容"),
            ],
            "expected_relations": [],
        }
        c1 = _case(case_id="dev-h05", **base)  # type: ignore[arg-type]
        c2 = _case(
            case_id="dev-h06",
            scenario_description="同一模板场景描述",
            requirements=[
                _req("R1", "模板需求文本三关于园区巡查的另一描述内容"),
                _req("R2", "模板需求文本四关于园区安防的另一描述内容"),
            ],
            expected_relations=[],
        )
        # same objects/actions/relation signature + same description
        issues = check_dataset_hygiene(self._dataset([c1, c2]))
        assert any("template-copied" in issue for issue in issues)


# --------------------------------------------------------------------------- #
# holdout freeze
# --------------------------------------------------------------------------- #
class TestHoldoutFreeze:
    def test_freeze_manifest_exists_and_matches(self) -> None:
        assert HOLDOUT_MANIFEST_PATH.exists(), "holdout manifest missing; run write_freeze_manifest"
        assert verify_frozen_holdout(HOLDOUT_PATH) == []

    def test_sha256_is_byte_stable(self, tmp_path: Path) -> None:
        f = tmp_path / "x.json"
        f.write_text("{}", encoding="utf-8")
        assert dataset_sha256(f) == dataset_sha256(f)

    def test_verify_detects_tampering(self, tmp_path: Path) -> None:
        target = tmp_path / "holdout.json"
        target.write_bytes(HOLDOUT_PATH.read_bytes())
        manifest_path = tmp_path / "manifest.json"
        write_freeze_manifest(target, manifest_path)
        assert verify_frozen_holdout(target, manifest_path) == []
        # tamper: append whitespace (byte change, JSON still valid)
        target.write_bytes(target.read_bytes() + b"\n")
        problems = verify_frozen_holdout(target, manifest_path)
        assert any("hash mismatch" in p for p in problems)

    def test_build_manifest_fields(self) -> None:
        manifest = build_freeze_manifest(HOLDOUT_PATH)
        assert manifest["split"] == "holdout"
        assert manifest["case_count"] >= 40
        assert manifest["requirement_count"] >= 80
        assert isinstance(manifest["tag_distribution"], dict)
        assert len(str(manifest["sha256"])) == 64
