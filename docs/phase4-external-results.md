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
