"""Render a result from versioned recommendation rules loaded at startup."""

from pathlib import Path
from string import Formatter
from typing import Annotated, Iterator, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Signal = Literal[
    'not_yet', 'not_observed', 'regression_reported', 'regression_uncertain', 'caregiver_concern',
]
RuleSignal = Signal | Literal['professional_selected']
Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Version = Annotated[Text, StringConstraints(pattern=r'^vi-VN-recommendation-v[1-9][0-9]*$')]
MinimumCount = Annotated[int, Field(strict=True, ge=1)]
COUNT_FIELDS = {'not_yet_count', 'not_observed_count'}


class MinimumCounts(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    not_yet: MinimumCount
    not_observed: MinimumCount


class TextRule(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    text: Text
    all_of: tuple[RuleSignal, ...] = ()
    any_of: tuple[RuleSignal, ...] = ()

    def matches(self, signals: set[RuleSignal]) -> bool:
        return signals.issuperset(self.all_of) and (not self.any_of or not signals.isdisjoint(self.any_of))


class RecommendationConfig(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    version: Version
    title: Text
    minimum_counts: MinimumCounts
    show_when: tuple[Signal, ...] = Field(min_length=1)
    single_count: Text
    findings_separator: Annotated[str, StringConstraints(strict=True, min_length=1)]
    reasons: tuple[TextRule, ...]
    findings: tuple[TextRule, ...]
    findings_intro: tuple[TextRule, ...] = Field(min_length=1)
    professional_advice: tuple[TextRule, ...]
    observation_advice: tuple[TextRule, ...]
    preparation_title: Text
    preparation: tuple[TextRule, ...]

    @model_validator(mode='after')
    def validate_rules(self):
        exclusive_groups = {'findings_intro', 'professional_advice', 'observation_advice'}
        for group in ('reasons', 'findings', 'findings_intro', 'professional_advice', 'observation_advice', 'preparation'):
            rules = getattr(self, group)
            allowed_fields = COUNT_FIELDS | {'findings'} if group == 'findings_intro' else COUNT_FIELDS
            for index, rule in enumerate(rules):
                if group in exclusive_groups and index < len(rules) - 1 and not (rule.all_of or rule.any_of):
                    raise ValueError(f'{group}[{index}] must put the unconditional rule last')
                if group != 'observation_advice' and 'professional_selected' in (*rule.all_of, *rule.any_of):
                    raise ValueError(f'{group}[{index}] cannot use professional_selected')
                for _, field, format_spec, conversion in Formatter().parse(rule.text):
                    if field is not None and (field not in allowed_fields or format_spec or conversion):
                        raise ValueError(f'{group}[{index}] has an unsupported placeholder: {field!r}')
        fallback = self.findings_intro[-1]
        if fallback.all_of or fallback.any_of:
            raise ValueError('findings_intro must end with an unconditional rule')
        return self


def _load_config(path: Path) -> RecommendationConfig:
    return RecommendationConfig.model_validate(yaml.safe_load(path.read_text(encoding='utf-8')))


CONFIG_PATH = Path(__file__).resolve().parents[3] / 'data' / 'assessment' / 'recommendation.vi-VN.yaml'
_CONFIG = _load_config(CONFIG_PATH)
VERSION = _CONFIG.version


def _matching_text(rules: tuple[TextRule, ...], signals: set[RuleSignal]) -> Iterator[str]:
    return (rule.text for rule in rules if rule.matches(signals))


def _first_match(rules: tuple[TextRule, ...], signals: set[RuleSignal], values: dict[str, str]) -> str | None:
    text = next(_matching_text(rules, signals), None)
    return text.format_map(values) if text is not None else None


def build_recommendation(*, not_yet, not_observed, regression, concern):
    config = _CONFIG
    signals: set[RuleSignal] = {
        signal for signal, active in (
            ('not_yet', not_yet >= config.minimum_counts.not_yet),
            ('not_observed', not_observed >= config.minimum_counts.not_observed),
            ('regression_reported', regression == 'yes'),
            ('regression_uncertain', regression == 'unsure'),
            ('caregiver_concern', concern == 'yes'),
        ) if active
    }
    if signals.isdisjoint(config.show_when):
        return None

    values = {
        'not_yet_count': config.single_count if not_yet == 1 else str(not_yet),
        'not_observed_count': config.single_count if not_observed == 1 else str(not_observed),
    }
    reasons = [text.format_map(values) for text in _matching_text(config.reasons, signals)]
    findings = [text.format_map(values) for text in _matching_text(config.findings, signals)]
    if findings:
        intro = next(_matching_text(config.findings_intro, signals))
        reasons.append(intro.format_map({**values, 'findings': config.findings_separator.join(findings)}))

    professional = _first_match(config.professional_advice, signals, values)
    if professional is not None:
        signals.add('professional_selected')
    observation = _first_match(config.observation_advice, signals, values)
    preparation = (
        list(dict.fromkeys(text.format_map(values) for text in _matching_text(config.preparation, signals)))
        if professional is not None else []
    )

    return {
        'version': config.version,
        'title': config.title,
        'reasons': reasons,
        'professional_advice': professional,
        'observation_advice': observation,
        'preparation_title': config.preparation_title if preparation else None,
        'preparation': preparation,
    }
