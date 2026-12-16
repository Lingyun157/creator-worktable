"""Skill 注册表与渐进式披露（FR-05）。

渐进式披露：启动时只解析 frontmatter 元数据（name / summary / domain / risk /
triggers / tools），约百级 token；只有意图命中后才加载正文步骤。
自动选择：基于触发词与摘要的加权打分，返回选中 Skill 与依据；用户可手动覆盖。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.errors import not_found, validation_error

logger = logging.getLogger(__name__)

SKILLS_DIR = Path(__file__).parent / "skills"
_FM = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass(frozen=True)
class SkillMeta:
    """Skill 元数据：常驻内存，成本低。"""

    file: str
    name: str
    summary: str
    domain: str
    risk: str
    triggers: tuple[str, ...]
    tools: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "name": self.name,
            "summary": self.summary,
            "domain": self.domain,
            "risk": self.risk,
            "triggers": list(self.triggers),
            "tools": list(self.tools),
        }


@dataclass
class SkillFull:
    meta: SkillMeta
    body: str
    estimated_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {**self.meta.to_dict(), "body": self.body, "estimated_tokens": self.estimated_tokens}


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    m = _FM.match(text)
    if not m:
        return {}, text
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        meta[k.strip()] = v.strip()
    return meta, text[m.end():].strip()


class SkillService:
    def __init__(self, skills_dir: str | Path | None = None) -> None:
        self.dir = Path(skills_dir) if skills_dir else SKILLS_DIR
        self._cache: dict[str, SkillMeta] | None = None

    # ------------------------------------------------------------------
    # 元数据（渐进式披露第一层）
    # ------------------------------------------------------------------

    def _load_meta(self) -> dict[str, SkillMeta]:
        if self._cache is not None:
            return self._cache
        result: dict[str, SkillMeta] = {}
        if not self.dir.exists():
            self._cache = result
            return result
        for f in sorted(self.dir.glob("*.md")):
            text = f.read_text(encoding="utf-8")
            fm, _ = _parse_frontmatter(text)
            if not fm.get("name"):
                logger.warning("Skill 缺少 name 元数据，已跳过：%s", f.name)
                continue
            result[fm["name"]] = SkillMeta(
                file=f.name,
                name=fm["name"],
                summary=fm.get("summary", ""),
                domain=fm.get("domain", "general"),
                risk=fm.get("risk", "low"),
                triggers=tuple(t for t in fm.get("triggers", "").split() if t),
                tools=tuple(t for t in fm.get("tools", "").split() if t),
            )
        self._cache = result
        return result

    def list_metadata(self) -> list[dict[str, Any]]:
        return [m.to_dict() for m in self._load_meta().values()]

    def get_full(self, name: str) -> dict[str, Any]:
        metas = self._load_meta()
        meta = metas.get(name)
        if meta is None:
            raise not_found(f"Skill 不存在：{name}")
        text = (self.dir / meta.file).read_text(encoding="utf-8")
        _, body = _parse_frontmatter(text)
        # 粗估 token：中文按 1.5 token/字，英文按 0.25 token/字符
        cjk = len(re.findall(r"[\u4e00-\u9fff]", body))
        other = len(body) - cjk
        return SkillFull(
            meta=meta, body=body, estimated_tokens=int(cjk * 1.5 + other * 0.25)
        ).to_dict()

    # ------------------------------------------------------------------
    # 自动选择
    # ------------------------------------------------------------------

    def select(self, intent: str, *, manual_skill: str | None = None) -> dict[str, Any]:
        """自动选择最匹配的 Skill；手动指定时跳过打分并记录覆盖行为。"""
        metas = self._load_meta()
        if not metas:
            raise not_found("Skill 注册表为空")
        if manual_skill:
            if manual_skill not in metas:
                raise validation_error(f"手动指定的 Skill 不存在：{manual_skill}")
            return {
                "selected": manual_skill,
                "mode": "manual",
                "source": "user",
                "scores": {},
                "reasons": ["用户手动指定，跳过自动选择"],
            }
        text = (intent or "").lower()
        scores: dict[str, float] = {}
        reasons: dict[str, list[str]] = {}
        for name, meta in metas.items():
            score = 0.0
            hits: list[str] = []
            for trig in meta.triggers:
                if trig.lower() in text:
                    score += 2.0
                    hits.append(f"触发词:{trig}")
            for word in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z]{3,}", text):
                if word and word in meta.summary.lower():
                    score += 0.5
                    hits.append(f"摘要命中:{word}")
            scores[name] = round(score, 2)
            reasons[name] = hits[:6]
        best = max(scores, key=lambda k: scores[k])
        if scores[best] <= 0:
            # 无命中时不强行选，返回第一个通用 Skill 并说明
            generic = next((n for n, m in metas.items() if m.domain == "general"), best)
            return {
                "selected": generic,
                "mode": "auto-fallback",
                "source": "registry",
                "scores": scores,
                "reasons": ["未命中任何触发词，回落到通用 Skill"],
            }
        return {
            "selected": best,
            "mode": "auto",
            "source": "registry",
            "scores": scores,
            "reasons": reasons[best],
        }

    def invalidate(self) -> None:
        self._cache = None
