# Researcher acceptance for the SSA/publication release

Prepared 4 December 2026. This checklist records external acceptance separately from automated engineering checks. It does not certify cross-survey equivalence.

## People and materials needed

The project owner should nominate at least one researcher with DHS or survey epidemiology experience who did not implement the software. Provide their name, affiliation, relevant expertise and permission to record their review attribution. They can review privately; no participant records or credentials are needed. The owner can perform a usability review, but it should be recorded separately from independent scientific review.

Review the exact candidate commit recorded in PR #1, the installation guide, scientific release review, original four-country immunization bundle, and SSA/publication review bundle. Record the commit, operating system, Python version and agent host. Use a fresh directory for every new export; preserve existing bundles.

## Required review exercises

1. Follow the documented installation on a clean user environment. Connect one supported agent host, run healthcheck and discover tools. Record success or the exact error. This supplies the full first-user installation evidence required by the PRD.
2. Review Nigeria, Kenya, Uganda and Tanzania immunization outputs. For each country, choose a documented survey and trace at least one estimate from the export through its archived API response and official report table where an equivalent table is available. Record indicator, survey ID, age group, vaccination ascertainment, denominator, unit, geography, source URL, report page/table and any discrepancy. Do not assume that equal indicator IDs imply equivalent populations. If verification is unavailable, record it as unverified.
3. Verify Nigeria PR166 against the official PDF and catalog. Check title, survey link, report category, publication dates and fieldwork dates. Confirm that source disagreements remain visible and no PDF-derived numeric estimate is presented as an API observation. Record current source changes separately from the archived snapshot. For the expanded scope, check the five registered feeding values and displayed denominators against final FR404 Table 11.10 (PDF page 277). Confirm that PR166's original caption conflict remains recorded and that no publisher erratum is claimed. Check API/report population differences even where values agree.
4. Review at least one antenatal-care and one HIV example in the regional bundle. Confirm that population, recall period, survey round and methodology limitations are visible and unrestricted comparisons remain blocked. These can become the second and third reproducible scientific examples only after documented execution and researcher review; an extracted series alone is not an accepted worked example.
5. Produce a new export, execute its notebook, check provenance and confirm missing observations remain distinct from zero. Verify that CSV, JSON and Excel agree for the reviewed records. Record runtime errors or unexplained differences.

## Reviewer response form

- Reviewer name, affiliation and relevant expertise:
- Review date and exact candidate commit:
- OS, Python version and agent host:
- Exercises completed and evidence/output paths:
- Source checks (country, survey, indicator, page/table, result):
- Scientific/source-misrepresentation concerns, with reproducible examples:
- Installation/usability concerns:
- Decision: accepted for the stated scope / accepted with conditions / changes required.
- Conditions and unresolved limitations:
- Attribution permission: name and affiliation / anonymous public summary.

Acceptance scope is official-source discovery, faithful aggregate extraction and auditable exports. It does not authorize pooled estimates, causal inference, country rankings or numerical PDF-table extraction.

## Final release gates

The original PRD also requires at least ten external beta testers, a successful full first-user install, three reproducible scientific examples, and zero unresolved critical scientific/source-misrepresentation or security issues. Record tester feedback and example acceptance evidence before declaring these gates satisfied. A signed checklist from one researcher does not satisfy the ten-tester gate. Automated tests and agent-host checks do not count as external human acceptance.

The owner should provide the reviewer nomination, confirm who will perform the clean installation, and supply or coordinate the external beta feedback. Review findings must be resolved and the exact release candidate rechecked before final publication.
