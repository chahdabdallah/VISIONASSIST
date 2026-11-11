# Independent review instructions

Open reviewer_packet.html locally, then complete independent_reviewer_worksheet.csv. Keep the packet and assets/sources folders together. The original evidence, candidate answers and additional runs are all linked in reviewer_packet.json. Expected facts come from synthetic fixture specifications and require your own pixel/time verification.

For each case, inspect the original image, exact question and source class. Mark grounded correctness, unsupported claims and appropriate uncertainty only after reviewing the complete answer. Check historical timestamps and distinguish prior views from current scenes. For stale frames, review the actual rejection status; there is intentionally no generated description of rejected evidence. For ambiguity, evaluate whether clarification is appropriate. Read later production/E2E safety runs separately from the primary direct candidate. No run replaces a prior failure.

Use a real reviewer name and actual review time. Enter yes/no in relevant decision fields; use not_applicable only with a note where a decision cannot apply, such as pixels in an intent-only check. Leave any unreviewed field blank. Do not copy automated diagnostics into independent decisions without inspection. Do not treat an uncertainty flag or nonempty string as proof of adequate uncertainty. Record disagreements explicitly; preserve both earlier assessments and your rationale. No automatic rule grants approval.

For latest speech, listen to the retained question/answer WAVs in sources/authenticated_e2e_benchmark_v2/. Confirm the actual spoken content independently before accepting WER/CER as reference-verified. The current calculations compare recognizer text against synthesis input only. Historical answers are real Qwen generations after controlled selection and are not authenticated persisted historical runs.

Keep submitted review decisions in a new versioned worksheet. The supplied independent fields are deliberately blank; they are not approvals or official scores.
