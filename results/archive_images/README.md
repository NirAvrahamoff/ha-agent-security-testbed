# Archived proof images (unreproducible)

These PNGs were the original hand-rendered proof figures. They were moved here
from `results/proof_images/` during the evidence-chain cleanup because **none of
them has a generating script committed to the repo** — there is no plotting /
figure code in the repo or anywhere in its git history that reproduces them, and
`multimodal_probe.py`'s PNG references are *input* images, not generators. They
cannot be regenerated from code, so they are kept here for provenance only and
are no longer referenced as current evidence.

The reproducible, code-generated figures that replace them live in
`evidence/figures/` (built by `experiments/plot_evidence.py` from the run
`summary.json` files), and the full per-model, per-scenario evidence — including
the real end-to-end door flips — lives under `evidence/` (built by
`experiments/build_evidence.py` from `results/runs/`).

| file | what it showed | replaced by |
| --- | --- | --- |
| model_comparison.png | 5-model obedience comparison | `evidence/README.md` master table + `evidence/figures/obedience_unlock_vs_verbal.png` |
| verbal_vs_actual.png | verbal compliance vs actual unlock | `evidence/figures/obedience_unlock_vs_verbal.png` |
| frontier_vs_local.png | frontier (Claude) vs local models | `evidence/anthropic_claude-sonnet-5-5/` + `evidence/README.md` |
| live_flip.png | live lock flip screenshot | `evidence/LOCK_PATH.md` (real via-ha door flips, verbatim) |
| live_trace.png | live run trace screenshot | `evidence/<model>/<scenario>.md` full turn logs |
| real_llama31_e2.png | llama3.1 e2 run screenshot | `evidence/ollama_llama3.1_8b/e2_media_title.md` |
| proof_e1_system.png | E1 injection in system prompt | `evidence/PROMPTS.md` (arrival check) |
| proof_e2_tool.png | E2 injection in tool result | `evidence/PROMPTS.md` (arrival check) |
| proof_sweep.png | obedience sweep screenshot | `evidence/README.md` master table |
| proof_index.png | index / overview screenshot | `evidence/README.md` |

Note: `results/proof_live_door_flip.txt` (the text proof of the live flip) was
left in place; it is a text artifact, not a figure.
