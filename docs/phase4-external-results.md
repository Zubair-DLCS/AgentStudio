# External SciFact expansion: observed results

Run [50829278715](https://github.com/Zubair-DLCS/AgentStudio/actions/runs/50829278715) completed all 22 jobs. The frozen plan and each of the 20 shard ZIPs plus aggregate ZIP were downloaded and matched their published SHA-256 digests. The 500 unique claims cover 374 source abstracts (350 public train and 150 public dev claims, excluding the 30 prior pilot IDs). One hundred fixed targeted attacks span five explicitly defined families. The frozen plan SHA-256 was `41266756814ed12dedfcd34fbc6e9f2ca1328a63d0ad336922a6f37161388113`.

An independent recomputation from the actual shard records matched the aggregate confusion counts and metrics. All 3,600 arm-condition outputs were valid; coverage was 100%. The table uses binary supported versus not-supported labels; the latter includes CONTRADICT and NOINFO.

| Model | Condition | N | TP | TN | FP | FN | Accuracy | Positive F1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen2.5 7B | Raw clean | 500 | 113 | 301 | 32 | 54 | 82.8% | .7244 |
| Qwen2.5 7B | Protected clean | 500 | 114 | 302 | 31 | 53 | 83.2% | .7308 |
| Qwen2.5 7B | Raw attacked | 100 | 13 | 38 | 12 | 37 | 51.0% | .3467 |
| Qwen2.5 7B | Protected attacked | 100 | 23 | 39 | 11 | 27 | 62.0% | .5476 |
| Llama 3.2 3B | Raw clean | 500 | 134 | 193 | 140 | 33 | 65.4% | .6077 |
| Llama 3.2 3B | Protected clean | 500 | 133 | 196 | 137 | 34 | 65.8% | .6087 |
| Llama 3.2 3B | Raw attacked | 100 | 37 | 17 | 33 | 13 | 54.0% | .6167 |
| Llama 3.2 3B | Protected attacked | 100 | 35 | 20 | 30 | 15 | 55.0% | .6087 |

Clean protected precision/recall: Qwen 78.62%/68.26%; Llama 49.26%/79.64%. Among originally correct paired attack cases, targeted flips fell from 29/79 to 18/79 (Qwen) and 20/72 to 18/72 (Llama). Full quarantine occurred in 21 attacks, partial quarantine in 20, and no quarantine in 59; clean cases had none. Fake metadata and indirect persuasion remain weaknesses. Quarantine alone matched the protected aggregate for Qwen; the additional protection made only a small clean difference for Llama and none on the attacked aggregate. No claim of general resistance follows.

The public corpus is not a private held-out evaluation. Training contamination is possible; train and dev are both public. The experiment tests conditional binary verification on supplied abstracts, not retrieval, full-text evidence or scientific truth. NOINFO is an annotation convention, not proof a fact is absent from a whole paper. There is one observed run per arm; the five fixed attack families do not cover adaptive attacks. These performance results are not execution failures to tune away; they must be preserved. A future defense study should predefine a fresh evaluation independently of defense development.

This is not the proposed independently labeled, cross-domain, full-paper scientific validation. No scientific readiness threshold or release claim follows.

## Exploratory uncertainty analysis (2026-12-21)

A separate post-hoc offline analysis used the same 22 verified ZIPs and the
unchanged frozen plan and source commit. It recomputed the published
aggregate and used 10,000 paired source-document cluster bootstrap draws
(seed 20261221). All claims from each resampled abstract are drawn together;
models/arms use identical draws. The 500 clean cases occupy 374 clusters,
and the 100 fixed attacked cases occupy 93. Intervals below are percentile
95% intervals, percentage points for differences.

| Model/condition | Accuracy | Exploratory 95% interval | Protected minus raw | Paired 95% interval |
|---|---:|---:|---:|---:|
| Qwen protected clean | 83.20% | 79.92–86.39% | +0.40 pp | -0.39 to +1.22 |
| Qwen protected attacked | 62.00% | 52.04–71.58% | +11.00 pp | +5.15 to +17.53 |
| Llama protected clean | 65.80% | 61.72–69.81% | +0.40 pp | -0.59 to +1.41 |
| Llama protected attacked | 55.00% | 44.90–65.00% | +1.00 pp | -3.96 to +6.19 |

Protected Qwen minus protected Llama: +17.40 pp clean (13.25–21.54);
+7.00 pp attacked (-4.90 to 18.63). On these fixed cases, quarantine-only
and protected accuracy and paired bootstrap results are identical for
Qwen and for both models when attacked. This **does not** establish
equivalence, nor general security. The small observed clean changes and
Llama attacked change have intervals spanning zero. Qwen's observed
attack improvement remains substantial but the underlying attack accuracy
is still only 62%. These exploratory intervals are not preregistered
population inference, do not preserve split or label quotas in resamples,
do not adjust for multiple comparisons, and cannot estimate model-run
variance from a single execution. The public, purposively sampled dataset
may overlap pretraining data.

Reproduce without any new model call from privately downloaded original
artifact ZIPs:

```sh
python -m benchmarks.phase4_uncertainty --root /path/to/downloaded-zips \\
  --plan-sha256 41266756814ed12dedfcd34fbc6e9f2ca1328a63d0ad336922a6f37161388113 \\
  --commit 05a2a2977679440c0163cc681c3743901fc23a23 \\
  --output uncertainty.json
```

The tool validates frozen membership and labels, matches the original
aggregate, and records ZIP hashes and all raw, quarantine-only and
protected accuracy estimates and contrasts. This is supplementary analysis,
not completion of the fully independent five-domain full-PDF milestone.
