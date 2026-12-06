# Requirements traceability

| Req | Title | Verification | Status | Tests |
| --- | --- | --- | --- | --- |
| FR-01 | Record an incident | 2 automated test(s) | Verified | test_end_to_end_claim_flow, test_incident_captures_all_fields |
| FR-02 | Validate intake | 9 automated test(s) | Verified | test_api_rejects_bad_intake, test_invalid_intake_is_rejected, test_unknown_carrier_raises |
| FR-03 | Attach typed documents | 2 automated test(s) | Verified | test_end_to_end_claim_flow, test_new_document_sends_ready_claim_back_to_draft |
| FR-04 | Evidence checklist | 4 automated test(s) | Verified | test_checklist_complete_for_ltl_damage, test_checklist_depends_on_carrier_and_type, test_checklist_names_missing_documents, test_pipeline_holds_incomplete_or_expired_claims |
| FR-05 | Filing deadline and alert levels | 10 automated test(s) | Verified | test_add_months_clamps_to_month_end, test_deadline_levels_at_boundaries, test_expired_deadline_blocks_approval, test_ltl_deadline_is_nine_months_after_delivery, test_pipeline_holds_incomplete_or_expired_claims |
| FR-06 | Claim valuation with liability cap | 5 automated test(s) | Verified | test_ltl_per_pound_cap, test_ltl_value_includes_freight, test_parcel_excludes_freight_and_uses_declared_value, test_salvage_cannot_make_claim_negative, test_salvage_is_deducted |
| FR-07 | AI-drafted claim letter with fallback | 4 automated test(s) | Verified | test_anthropic_client_request_and_parse, test_end_to_end_claim_flow, test_good_llm_draft_is_used, test_hallucinating_llm_falls_back_to_template |
| FR-08 | Guardrail check of AI drafts | 6 automated test(s) | Verified | test_failed_guardrail_blocks_approval, test_guardrail_catches_invented_amount_and_document, test_guardrail_requires_reference_sku_and_amount, test_hallucinating_llm_falls_back_to_template, test_new_document_sends_ready_claim_back_to_draft, test_template_letter_passes_guardrails |
| FR-09 | Human approval, Manager over $5,000 | 7 automated test(s) | Verified | test_associate_cannot_approve, test_cannot_file_without_approval, test_end_to_end_claim_flow, test_exactly_5000_is_specialist_level, test_expired_deadline_blocks_approval, test_failed_guardrail_blocks_approval, test_high_value_needs_manager |
| FR-10 | Claim lifecycle state machine | 9 automated test(s) | Verified | test_cannot_file_without_approval, test_end_to_end_claim_flow, test_happy_path_transitions, test_illegal_transitions_blocked, test_terminal_states_have_no_exits |
| FR-11 | Carrier response dates | 2 automated test(s) | Verified | test_end_to_end_claim_flow, test_response_dates_30_and_120_days |
| FR-12 | Open claims sorted by deadline | 1 automated test(s) | Verified | test_list_sorted_by_deadline_with_totals |
| FR-13 | Audit log | 3 automated test(s) | Verified | test_audit_is_append_only, test_end_to_end_claim_flow, test_every_agent_step_is_audited |
| FR-14 | Export claim packet | 1 automated test(s) | Verified | test_export_json_and_markdown |
| NFR-01 | Performance | 1 automated test(s) | Verified | test_api_p95_under_500ms_and_pipeline_under_2s |
| NFR-02 | AI failure never blocks | 4 automated test(s) | Verified | test_anthropic_client_errors_become_draft_errors, test_hallucinating_llm_falls_back_to_template, test_model_outage_never_blocks_claim, test_no_model_configured_uses_template |
| NFR-03 | Roles and no personal data to AI | 6 automated test(s) | Verified | test_anthropic_client_errors_become_draft_errors, test_anthropic_client_request_and_parse, test_associate_cannot_approve, test_associate_cannot_run_pipeline, test_prompt_has_no_personal_data, test_redact_handles_common_formats |
| NFR-04 | Append-only audit | 2 automated test(s) | Verified | test_api_has_no_audit_edit_routes, test_audit_is_append_only |
| NFR-05 | Rule packs as data; 80% coverage | 2 automated test(s) | Verified | test_checklist_depends_on_carrier_and_type, test_new_carrier_is_data_not_code |
| NFR-06 | Usability: one-screen flow | Manual usability walkthrough (create, review, approve in one screen) | Manual | - |
| NFR-07 | Python 3.11+ and SQLite | Environment check: runs on Python 3.11+ with SQLite, no paid services | Manual | - |
| NFR-08 | Valuation computed in code | 2 automated test(s) | Verified | test_ltl_value_includes_freight, test_rounding_is_half_up_to_cents |
| US-1 | Associate reports with photo | 1 automated test(s) | Verified | test_us1_associate_reports_with_photo |
| US-2 | Missing documents named | 1 automated test(s) | Verified | test_us2_missing_documents_named |
| US-3 | Draft matches valuation | 1 automated test(s) | Verified | test_us3_draft_matches_valuation |
| US-4 | High value routed to Manager | 1 automated test(s) | Verified | test_us4_high_value_routed_to_manager |
| US-5 | Critical claims listed first | 1 automated test(s) | Verified | test_us5_critical_claims_first |
