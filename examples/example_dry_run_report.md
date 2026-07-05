# Portfolio agent run — 2026-07-05 17:17 UTC

- Mode: `dry-run`
- LLM (claude CLI) used: yes
- Repos scanned: 6

## Plan

| Repo | Findings | Top finding | Planned action | Gate status |
|---|---|---|---|---|
| job-market-intelligence | 4 | readme_has_screenshot (a6732531) | screenshot_instructions: Add a screenshot or demo output image to the README | dry-run (no writes) |
| ai-outreach-engine | 4 | readme_has_screenshot (c6d74163) | screenshot_instructions: Add a screenshot or demo output image to the README | dry-run (no writes) |
| marketing-mix-modeling | 7 | readme_quickstart_present (eb9c0ada) | docs: Add a quickstart / installation section to the README | dry-run (no writes) |
| ab-testing-toolkit | 3 | has_changelog (d15ad483) | changelog: Add a CHANGELOG.md documenting the project's evolution | dry-run (no writes) |
| open-banking-dashboard | 6 | readme_has_screenshot (e64c77b2) | screenshot_instructions: Add a screenshot or demo output image to the README | dry-run (no writes) |
| Nathaniel-Gate | 3 | readme_has_screenshot (eeed1837) | screenshot_instructions: Add a screenshot or demo output image to the README | dry-run (no writes) |

## job-market-intelligence

- Selected finding `a6732531` — Add a screenshot or demo output image to the README
- Hiring impact: Most reviewers spend under a minute per repo; a screenshot or demo image is the fastest way to communicate that the project actually runs and does something useful.
- Selection source: llm — A screenshot lets a time-pressed reviewer instantly see the intelligence output rather than reading code, making it the highest-leverage fix available.
- Open finding `f1f83e1f` (has_changelog, high): Add a CHANGELOG.md documenting the project's evolution
- Open finding `a6732531` (readme_has_screenshot, high): Add a screenshot or demo output image to the README
- Open finding `a77fc5c1` (has_roadmap_issue_placeholder, low): Reference a public roadmap (README section or rolling issue)
- Open finding `441581c0` (has_ci, low): Add a CI workflow that runs the test suite

## ai-outreach-engine

- Selected finding `c6d74163` — Add a screenshot or demo output image to the README
- Hiring impact: Most reviewers spend under a minute per repo; a screenshot or demo image is the fastest way to communicate that the project actually runs and does something useful.
- Selection source: llm — Between the two high-severity gaps, a demo screenshot gives immediate visual proof the outreach engine actually produces output, which outweighs a changelog for a quick screener.
- Open finding `00a448a3` (has_changelog, high): Add a CHANGELOG.md documenting the project's evolution
- Open finding `c6d74163` (readme_has_screenshot, high): Add a screenshot or demo output image to the README
- Open finding `6bc57001` (has_roadmap_issue_placeholder, low): Reference a public roadmap (README section or rolling issue)
- Open finding `5f4bbb12` (has_ci, low): Add a CI workflow that runs the test suite

## marketing-mix-modeling

- Selected finding `eb9c0ada` — Add a quickstart / installation section to the README
- Hiring impact: If a reviewer cannot see how to run the project in the first screen of the README, most will not try at all.
- Selection source: llm — Without a quickstart, reviewers won't even attempt to run the project, so it takes priority over the changelog and other high-severity gaps this week.
- Open finding `603e1e6e` (has_changelog, high): Add a CHANGELOG.md documenting the project's evolution
- Open finding `55a17190` (examples_present, medium): Add a runnable example under examples/
- Open finding `8a9e1b51` (test_count_reported, low): Report the test suite (count or badge) in the README
- Open finding `eb9c0ada` (readme_quickstart_present, high): Add a quickstart / installation section to the README
- Open finding `e20435e2` (badges_present, low): Add informative badges (tests, language, license) to the README
- Open finding `64987ab1` (has_roadmap_issue_placeholder, low): Reference a public roadmap (README section or rolling issue)
- Open finding `f47151ca` (has_ci, low): Add a CI workflow that runs the test suite

## ab-testing-toolkit

- Selected finding `d15ad483` — Add a CHANGELOG.md documenting the project's evolution
- Hiring impact: A changelog shows sustained, deliberate iteration rather than a one-shot code dump; reviewers use it to judge how a candidate maintains real software.
- Selection source: llm — A CHANGELOG is the only high-severity gap and signals deliberate, ongoing maintenance rather than a one-shot code dump.
- Open finding `d15ad483` (has_changelog, high): Add a CHANGELOG.md documenting the project's evolution
- Open finding `ffeddca3` (has_roadmap_issue_placeholder, low): Reference a public roadmap (README section or rolling issue)
- Open finding `15ce9890` (has_ci, low): Add a CI workflow that runs the test suite

## open-banking-dashboard

- Selected finding `e64c77b2` — Add a screenshot or demo output image to the README
- Hiring impact: Most reviewers spend under a minute per repo; a screenshot or demo image is the fastest way to communicate that the project actually runs and does something useful.
- Selection source: llm — A dashboard project benefits most from a screenshot since it visually proves the tool functions, edging out the changelog for immediate hiring-manager impact.
- Open finding `1fa57b05` (has_changelog, high): Add a CHANGELOG.md documenting the project's evolution
- Open finding `e64c77b2` (readme_has_screenshot, high): Add a screenshot or demo output image to the README
- Open finding `3b9f6a63` (examples_present, medium): Add a runnable example under examples/
- Open finding `daae0207` (test_count_reported, low): Report the test suite (count or badge) in the README
- Open finding `7e05bd3f` (has_roadmap_issue_placeholder, low): Reference a public roadmap (README section or rolling issue)
- Open finding `30948dac` (has_ci, low): Add a CI workflow that runs the test suite

## Nathaniel-Gate

- Selected finding `eeed1837` — Add a screenshot or demo output image to the README
- Hiring impact: Most reviewers spend under a minute per repo; a screenshot or demo image is the fastest way to communicate that the project actually runs and does something useful.
- Selection source: llm — A screenshot is the single fastest way to prove the project works within a reviewer's under-a-minute scan, and it's the only high-severity finding for this repo.
- Open finding `eeed1837` (readme_has_screenshot, high): Add a screenshot or demo output image to the README
- Open finding `b8306410` (badges_present, low): Add informative badges (tests, language, license) to the README
- Open finding `15d3a663` (has_roadmap_issue_placeholder, low): Reference a public roadmap (README section or rolling issue)
