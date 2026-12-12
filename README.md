# -canadian-term10-ifrs17-model
Overview: Built an IFRS 17 General Measurement Model (GMM) cash flow projection engine for a 1,000-policy synthetic Canadian Term 10 block using CIA 97-04 mortality rates.
Model Validation: Built an independent single-policy Excel audit model (-$1,032.00 BEL) and verified exact reconciliation ($0.00 drift) against the Python engine.
Key Findings (Include your real numbers!):
Cohort Splitting: Identified 302 onerous policies ($434k Day-1 loss) alongside 698 profitable policies ($463k CSM), illustrating IFRS 17's prohibition on offsetting onerous losses against profitable cohorts.
Key Sensitivities: +15% mortality deterioration wipes out 72% of portfolio CSM ($463k → $131k) and doubles onerous policy count (302 → 611); -100 bps yield shift increases Day-1 losses by 23% ($434k → $535k) due to longer-duration late-term claims.
