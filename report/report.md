# Who should fix ship data?

*Report, not a published paper. An AI coding assistant (Claude Code) wrote most of the code and this text.
Ali Moiez has not yet checked them.*

**No person has judged the cases.** The plan compared a rule, an LLM and a person. This version has the first two
only. Anyone who may still do the review should not read section 5 first.

## 1. Question

When ship-tracking data stored as a graph breaks a rule, how often do an automatic rule and an LLM choose the
same repair? Which of them is right when the answer is known? The planned third part, a person, is open.

## 2. Data and graph

One day of AIS reports from the Danish Maritime Authority (26 October 2026), cleaned with the six
rules of `ais-mobility-warehouse`. The graph has vessels, trips, port visits and ports. Its size is in
[results/graph_counts.csv](../results/graph_counts.csv). When a ship reported two types or names, both
are kept with their number of reports.

## 3. Rules

Eight rules, explained in [docs/RULES.md](../docs/RULES.md). Violations in the real data are in
[results/violations_natural.csv](../results/violations_natural.csv). Three things stand out:

- Ships rarely contradict themselves on type or name within one day.
- Missing or impossible type and size is the most common problem.
- The reported status often does not fit the movement (rules 7 and 8).

## 4. Method

- **Two sets of 45 cases.** *Natural* cases are violations found in the data; nobody knows the right
  repair, so they show agreement only. *Injected* cases are correct facts we changed, 9 for each of
  rules 1, 2, 4, 5 and 6; they show accuracy too. This follows Pachera et al. (SIGMOD 2025).
- **Same information for all.** Each case has one question, one list of facts and one shuffled list of
  repairs, always including "I cannot tell".
- **Automatic rule:** the value with most reports wins; otherwise the least-supported fact goes.
- **LLM:** a local model at temperature 0, asked once. [results/llm_model.json](../results/llm_model.json)
  records the exact model, settings and instructions.
- **Person (built and tested, not yet used):** a web page that saves the choice and the time, and hides which cases are injected.
- **Analysis:** agreement in percent and Cohen's kappa; accuracy on injected cases; kinds of error;
  time. Intervals are 95% bootstrap intervals that draw cases again within each rule.

## 5. Results

All numbers are in [results/summary.md](../results/summary.md). Brackets give 95% intervals.

**Right answers on the 45 injected cases**

| Cases | Automatic rule | LLM |
|---|---:|---:|
| All 45 | 21 (33% to 62%) | 26 (44% to 71%) |
| 20 where the wrong value has more reports | 0 | 12 |
| 16 where the right value has more reports | 16 | 9 |
| 9 meetings (rule 6) | 5 | 5 |

- The rule's 0 and 16 follow from how we made the errors. They are not findings.
- The LLM was right in 12 of 20 cases when the wrong value had more reports, and in 9 of 16 when the right value had
  more. So it did not simply follow the number of reports.
- It also did not use that number well: in 7 cases it chose the wrong value although that value had fewer reports.
- All 90 answers of the LLM had the asked format. It needed 25 seconds per case (median) on this PC.

**Agreement between the two**

| Cases | Same repair | Kappa |
|---|---:|---:|
| Injected | 19 of 45 | 0.30 (0.16 to 0.45) |
| Natural (real violations) | 9 of 45 | 0.14 (0.05 to 0.25) |

## 6. What it means

- **We cannot say that the LLM is better than the rule.** 26 against 21 is a small difference, the intervals overlap,
  and the rule's score depends on our design.
- **This small LLM should not repair such data alone.** It was wrong or undecided in 19 of 45 cases with a known answer.
- **The two rarely agree on real violations,** and nobody knows there which one is right. This is where a person's
  judgement is needed, and it is the part this study does not have yet.

## 7. Limitations

See [docs/LIMITATIONS.md](../docs/LIMITATIONS.md). The main ones: one day, few cases, no person's
answers, one small model, and injected errors that may not look like real ones.
