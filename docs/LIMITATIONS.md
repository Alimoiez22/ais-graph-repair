# Limitations

## Stage 1: the graph

- **Many commercial ports are missing.** Only 1,925 of 6,024 stops (32%) fall within 100 m of an
  OpenStreetMap harbour area, and only 81 of 696 stops by cargo ships (12%). Most areas are marinas:
  419 of 509. The largest gaps are Hirtshals, Hanstholm, Thyborøn and the Swedish and German ports;
  the map box also ends at 54.4 N, which leaves out Rostock and Kiel. A stop outside every area is
  not in the graph. Some of those stops are at anchor at sea and belong in no harbour.
- **So visits must not be used to compare ports or ship types.** They are used only as places for the
  visit rules.
- **A meeting is only as good as the reports.** Ships are compared once a minute, so a short, fast
  pass between two samples can be missed.
- **One day, one region.**
- **Neo4j was run directly on Windows (5.26.0), not in Docker.** Virtualization is off on this PC, so
  `docker compose` and the full `make all` are untested.

## Stages 2 to 5: rules, cases and repairers

- **The automatic rule's accuracy on rules 1, 2, 4 and 5 is set by our design.** It follows the number
  of reports, and we gave the wrong value more reports in 5 of 9 cases per rule. So it is wrong in
  exactly those cases. Its score is a baseline for the others, not a finding about the rule.
- **The amount of evidence is chosen by us too.** How often real errors have the larger number of
  reports is unknown, so accuracy here does not say how accurate anyone would be on real errors.
- **For natural cases nobody knows the right repair.** They show agreement only. Two repairers can
  agree and both be wrong.
- **Few cases.** 9 per rule cannot support a claim about one rule. Rules 1 and 2 have only 1 and 3
  natural cases in the whole day.
- **Kappa compares labels across rules.** The lists of repairs differ per rule, and the automatic rule
  always picks the value with most reports in rules 1 and 2. Read kappa together with the plain
  percentage.
- **Rule 3 is asked only where a repair is possible:** impossible sizes, and missing types of ships
  with a known length. A missing length has no candidate value in the data.
- **No person has judged the cases yet.** If Ali does it later, he is also the study's author and knows that some
  cases are injected. He must do it before he sees the results.
- **The model is small and runs once, on two processor threads.** Its seconds per case describe this PC, not LLMs. Another model or prompt can give other answers.
- **Commercial ship names are shown** to the person and the local model, and either might recognise a
  ship. Leisure boat names and all MMSIs are hidden.
