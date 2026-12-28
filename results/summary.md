# Results

Written by `shipgraph/analyse.py`. Do not edit.

**No person has judged these cases.** They compare the automatic rule and the LLM only.

## Agreement

| set | repairer_1 | repairer_2 | cases | same | same_percent | kappa | kappa_low | kappa_high |
|---|---|---|---|---|---|---|---|---|
| injected | automatic | llm | 45 | 19 | 42.2 | 0.3 | 0.16 | 0.45 |
| natural | automatic | llm | 45 | 9 | 20.0 | 0.14 | 0.05 | 0.25 |

## Accuracy

| repairer | cases_of | cases | right | right_percent | low | high | valid |
|---|---|---|---|---|---|---|---|
| automatic | all | 45 | 21 | 46.7 | 33.3 | 62.2 | 45 |
| automatic | wrong value has more reports | 20 | 0 | 0.0 | 0.0 | 0.0 | 20 |
| automatic | right value has more reports | 16 | 16 | 100.0 | 100.0 | 100.0 | 16 |
| automatic | rule 1 | 9 | 4 | 44.4 | 11.1 | 77.8 | 9 |
| automatic | rule 2 | 9 | 4 | 44.4 | 11.1 | 77.8 | 9 |
| automatic | rule 4 | 9 | 4 | 44.4 | 11.1 | 77.8 | 9 |
| automatic | rule 5 | 9 | 4 | 44.4 | 11.1 | 77.8 | 9 |
| automatic | rule 6 | 9 | 5 | 55.6 | 22.2 | 88.9 | 9 |
| llm | all | 45 | 26 | 57.8 | 44.4 | 71.1 | 44 |
| llm | wrong value has more reports | 20 | 12 | 60.0 | 40.0 | 80.0 | 19 |
| llm | right value has more reports | 16 | 9 | 56.2 | 37.5 | 75.0 | 16 |
| llm | rule 1 | 9 | 5 | 55.6 | 22.2 | 88.9 | 9 |
| llm | rule 2 | 9 | 7 | 77.8 | 44.4 | 100.0 | 9 |
| llm | rule 4 | 9 | 5 | 55.6 | 22.2 | 88.9 | 9 |
| llm | rule 5 | 9 | 4 | 44.4 | 11.1 | 77.8 | 8 |
| llm | rule 6 | 9 | 5 | 55.6 | 22.2 | 88.9 | 9 |

## Error kinds

| repairer | outcome | cases |
|---|---|---|
| automatic | chose the wrong repair for a meeting | 4 |
| automatic | followed the larger number of reports | 20 |
| automatic | right | 21 |
| llm | chose the wrong repair for a meeting | 4 |
| llm | chose the wrong value although it had fewer reports | 7 |
| llm | followed the larger number of reports | 7 |
| llm | right | 26 |
| llm | said it cannot tell | 1 |

## Times

| repairer | cases | median_s | quarter_1_s | quarter_3_s | total_min |
|---|---|---|---|---|---|
| llm | 90 | 25.0 | 23.2 | 29.0 | 44.0 |
