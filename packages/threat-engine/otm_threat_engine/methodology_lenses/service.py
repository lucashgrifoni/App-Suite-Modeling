from __future__ import annotations

from typing import Literal

from otm_core_schema import ThreatModelDocument, ThreatModelMethodology
from otm_explainability import (
    ExplanationCategory,
    ExplanationRecord,
    ExplanationType,
    RelatedEntityRef,
    explanation_id,
)

from otm_threat_engine.methodology_lenses.contracts import MethodologyRecommendation
from otm_threat_engine.methodology_lenses.dispatch import build_lens_dispatch
from otm_threat_engine.methodology_lenses.recommendation import (
    _plot4ai_recommendation_detail,
    build_recommendation_context_text,
    compute_methodology_ranking,
)
from otm_threat_engine.result import AnalysisResult

_LENS_DISPATCH = build_lens_dispatch()


_ENGLISH_SUPPORT = {
    "template declara PASTA em finanças → atenua viés genérico finance→NIST": "PASTA declared by the finance template",
    "STRIDE+batch: atenua bónus semântico ETL/pipeline face ao template": "STRIDE reduces ETL and pipeline weight",
    "template declara STRIDE em batch pipeline → equilibra batch→NIST": "STRIDE declared by the batch template",
    "template declara NIST em pipeline de dados → reforço data-centric": "Pipeline template favors NIST",
    "tipo web/api/híbrido → STRIDE": "Web, API, or hybrid system favors STRIDE",
    "setor SaaS": "SaaS sector",
    "batch_data_pipeline → NIST data-centric": "Batch data pipeline favors NIST Data-Centric",
    "vocabulário ETL/pipeline": "ETL or pipeline terminology",
    "setor finanças → NIST data-centric": "Finance sector favors NIST Data-Centric",
    "setor healthcare → LINDDUN": "Healthcare sector favors LINDDUN",
    "sinais AI/LLM/RAG/PLOT4ai": "AI, LLM, RAG or PLOT4ai signals",
    "linguagem de cadeia de risco/ataque (PASTA)": "Risk or attack chain terminology favors PASTA",
    "contexto OCTAVE/BIA/inventário explícito": "Explicit OCTAVE, business impact or inventory context",
}


def recommend_with_rules(
    doc: ThreatModelDocument, *, locale: Literal["pt-BR", "en"] = "pt-BR"
) -> MethodologyRecommendation:
    ranking = compute_methodology_ranking(doc)
    methodology = ranking.winner
    rec_conf = ranking.confidence
    if methodology == ThreatModelMethodology.STRIDE and ranking.score_gap < 4:
        rec_conf = "medium"
    support = ranking.supporting_signals
    counters = ranking.counter_signals
    english = locale == "en"
    if english:
        support = tuple(_ENGLISH_SUPPORT[signal] for signal in support if signal in _ENGLISH_SUPPORT)
        counters = tuple(
            f"{method.value} scored {score:.1f} points (gap {ranking.scores[methodology] - score:.1f})"
            for method, score in ranking.scores.items()
            if method != methodology and ranking.scores[methodology] - score <= 8
        )[:10]
        detail_bits = [f"{methodology.value} ranked first with {ranking.scores[methodology]:.1f} points."]
        if (second := ranking.runner_up) is not None:
            detail_bits.append(
                f"Runner-up: {second.value} with {ranking.scores[second]:.1f} points (gap {ranking.score_gap:.1f})."
            )
        detail_bits.append(f"Confidence: {rec_conf}.")
    else:
        detail_bits = [
            ranking.reason_summary,
            f"Confiança: {ranking.confidence} (gap {ranking.score_gap:.1f}).",
        ]
    if support:
        detail_bits.append(("Supporting signals: " if english else "Sinais positivos: ") + "; ".join(support[:6]) + ".")
    if counters:
        detail_bits.append(("Other close scores: " if english else "Notas: ") + "; ".join(counters[:4]) + ".")
    reason = " ".join(detail_bits)
    if methodology == ThreatModelMethodology.PLOT4AI and not english:
        ctx = build_recommendation_context_text(doc)
        plot = _plot4ai_recommendation_detail(doc, ctx)
        if plot is not None:
            reason = f"{plot[0]} {reason}"

    top_scores = sorted(ranking.scores.items(), key=lambda kv: -kv[1])[:6]
    scores_txt = ", ".join(f"{m.value}={s:.1f}" for m, s in top_scores)
    ev_body = [
        *support,
        *[f"{'Competing score' if english else 'Concorrência'}: {entry}" for entry in counters[:5]],
        f"{'Ranking scores' if english else 'Ranking de pontuações'}: {scores_txt}.",
    ]
    exp = ExplanationRecord(
        id=explanation_id(1),
        type=ExplanationType.METHODOLOGY_RECOMMENDATION,
        category=ExplanationCategory.METHODOLOGY,
        subject=f"{'Methodology' if english else 'Metodologia'} {methodology.value}",
        message=reason,
        evidence=[e for e in ev_body if e][:24],
        confidence=rec_conf,
        related_entities=[
            RelatedEntityRef(entity_kind="document", entity_id=(doc.metadata.title or "")[:120]),
        ],
    )
    score_dump = {k.value: round(v, 2) for k, v in ranking.scores.items()}
    ru = ranking.runner_up
    ru_score = ranking.scores[ru] if ru is not None else None
    return MethodologyRecommendation(
        methodology=methodology,
        reason=reason,
        explanations=(exp,),
        methodology_scores=score_dump,
        runner_up_methodology=ru,
        runner_up_score=round(ru_score, 2) if ru_score is not None else None,
        score_gap=ranking.score_gap,
        recommendation_confidence=rec_conf,
        top_supporting_signals=support,
        counter_signals=counters,
    )


def apply_with_dispatch(
    doc: ThreatModelDocument,
    result: AnalysisResult,
    *,
    methodology: ThreatModelMethodology,
) -> AnalysisResult:
    handler = _LENS_DISPATCH.get(methodology)
    if handler is None:  # pragma: no cover - unreachable: every ThreatModelMethodology has a lens handler
        return result
    return handler(doc, result)
