# Milestone 2 Sentiment Evaluation

- Inference run (UTC): 2026-12-12T15:46:15.875344+00:00
- Model: openai/gpt-oss-120b
- Candidate messages: 30
- Human label status: validated
- Human reviewer: Shashank Sekhar Jena
- Human review date: 2026-12-13
- Human-reviewed labels: 30/30

## Aggregate metrics

- Scored messages: 30
- Accuracy: 0.9000
- Macro precision: 0.9074
- Macro recall: 0.9167
- Macro F1: 0.9025

| Sentiment | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Positive | 0.8889 | 1.0000 | 0.9412 | 8 |
| Neutral | 1.0000 | 0.7500 | 0.8571 | 12 |
| Negative | 0.8333 | 1.0000 | 0.9091 | 10 |

## Confusion matrix

Rows are human gold labels; columns are model predictions. Label order is Positive, Neutral, Negative.

| Gold \\ Predicted | Positive | Neutral | Negative |
|---|---:|---:|---:|
| Positive | 8 | 0 | 0 |
| Neutral | 1 | 9 | 2 |
| Negative | 0 | 0 | 10 |

## Individual failures

- `S007`: expected `Neutral`, predicted `Negative`.
- `S025`: expected `Neutral`, predicted `Positive`.
- `S028`: expected `Neutral`, predicted `Negative`.

## Limitations

The evaluation uses 30 synthetic candidate utterances and one recorded human reviewer's labels. It measures this fixed set against the saved `openai/gpt-oss-120b` predictions; it does not establish performance on production customer messages or other models.
