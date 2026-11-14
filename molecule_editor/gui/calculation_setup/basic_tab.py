from __future__ import annotations

from molecule_editor.core.calculation_input import JobType

JOB_LABEL_TO_TYPE = {
    "SP": JobType.ENERGY,
    "エネルギー計算": JobType.ENERGY,
    "Opt": JobType.OPTIMIZATION,
    "構造最適化": JobType.OPTIMIZATION,
    "Freq": JobType.FREQUENCY,
    "振動数計算": JobType.FREQUENCY,
    "Opt+Freq": JobType.OPT_FREQ,
    "構造最適化＋振動数計算": JobType.OPT_FREQ,
    "TD": JobType.TD,
    "NMR": JobType.NMR,
    "IRC": JobType.IRC,
    "Scan": JobType.SCAN,
}

JOB_TYPE_TO_LABEL = {value: key for key, value in JOB_LABEL_TO_TYPE.items()}


def job_type_from_label(label: str) -> JobType:
    return JOB_LABEL_TO_TYPE.get(label, JobType.OPTIMIZATION)
