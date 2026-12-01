# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional

from ...exceptions.extraction_exceptions import AICRMError, ErrorCode
from ...services.schema_service import SchemaService
from ..prompts.extraction_prompt import build_extraction_messages

if TYPE_CHECKING:
    from ...services.budget_service import BudgetService
    from ...services.llm_service import LLMService


def _partition_pages_by_context(
    pages: List[Dict[str, Any]],
    max_context_chars: int = 45000,
) -> List[List[Dict[str, Any]]]:
    """Group pages into context-budgeted batches so large sites don't drop pages silently."""
    if not pages:
        return []
    limit = max(6000, int(max_context_chars))
    batches: List[List[Dict[str, Any]]] = []
    current_batch: List[Dict[str, Any]] = []
    current_chars = 0

    for page in pages:
        est_len = len(page.get("cleaned_content") or "") + 1500
        if current_batch and current_chars + est_len > limit:
            batches.append(current_batch)
            current_batch = [page]
            current_chars = min(est_len, limit)
        else:
            current_batch.append(page)
            current_chars += est_len

    if current_batch:
        batches.append(current_batch)
    return batches


def _merge_extraction_outputs(
    base_data: Dict[str, Any],
    base_evidence: List[Dict[str, Any]],
    base_conflicts: List[Dict[str, Any]],
    new_parsed: Dict[str, Any],
) -> tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    merged_data = dict(base_data or {})
    merged_evidence = list(base_evidence or [])
    merged_conflicts = list(base_conflicts or [])

    ev_seen = {
        (e.get("field_key"), e.get("page_id"), e.get("quote"))
        for e in merged_evidence
        if isinstance(e, dict)
    }

    new_data = new_parsed.get("data") or {}
    for key, val in new_data.items():
        if val is None or val == [] or val == "":
            continue
        existing = merged_data.get(key)
        if existing is None or existing == [] or existing == "":
            merged_data[key] = val
        elif isinstance(existing, list) and isinstance(val, list):
            combined = list(existing)
            lower_existing = {str(x).strip().lower() for x in combined}
            for item in val:
                if str(item).strip().lower() not in lower_existing:
                    combined.append(item)
                    lower_existing.add(str(item).strip().lower())
            merged_data[key] = combined

    for ev in new_parsed.get("evidence") or []:
        if not isinstance(ev, dict):
            continue
        sig = (ev.get("field_key"), ev.get("page_id"), ev.get("quote"))
        if sig not in ev_seen:
            ev_seen.add(sig)
            merged_evidence.append(ev)

    conflict_by_key = {
        c.get("field_key"): dict(c)
        for c in merged_conflicts
        if isinstance(c, dict) and c.get("field_key")
    }
    for cf in new_parsed.get("conflicts") or []:
        if not isinstance(cf, dict) or not cf.get("field_key"):
            continue
        fkey = cf["field_key"]
        if fkey not in conflict_by_key:
            conflict_by_key[fkey] = dict(cf)
        else:
            existing_cf = conflict_by_key[fkey]
            vals = list(existing_cf.get("values") or [])
            urls = list(existing_cf.get("source_urls") or [])
            for v in cf.get("values") or []:
                if v not in vals:
                    vals.append(v)
            for u in cf.get("source_urls") or []:
                if u not in urls:
                    urls.append(u)
            existing_cf["values"] = vals
            existing_cf["source_urls"] = urls

    return merged_data, merged_evidence, list(conflict_by_key.values())


def make_extract_data_node(
    llm_service: LLMService,
    budget_service: BudgetService,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[str, int, str], None]] = None,
    max_context_chars: int = 45000,
):
    def extract_data(state: Dict[str, Any]) -> Dict[str, Any]:
        if cancel_check and cancel_check():
            raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")

        pages = state.get("collected_pages") or []
        if not pages:
            raise AICRMError(
                ErrorCode.EMPTY_WEBSITE_CONTENT,
                "No collected website pages available for extraction.",
            )

        template_snapshot = state.get("template_snapshot") or {}
        fields_spec = template_snapshot.get("fields") or []
        schema = state.get("extraction_schema") or SchemaService.generate_json_schema(fields_spec)
        website_url = state.get("normalized_url") or state.get("website_url", "")

        merged_data = dict(state.get("raw_extracted_data") or {})
        merged_evidence = list(state.get("raw_evidence") or [])
        merged_conflicts = list(state.get("raw_conflicts") or [])
        attempt_count = int(state.get("extraction_attempt_count") or 0) + 1
        stop_reason = state.get("stop_reason") or ""

        # On re-extraction after research, extract over newly added pages first (or all if single batch)
        last_new = int(state.get("last_research_new_pages") or 0)
        if attempt_count > 1 and last_new > 0 and len(pages) > last_new:
            target_pages = pages[-last_new:]
        else:
            target_pages = pages

        batches = _partition_pages_by_context(target_pages, max_context_chars=max_context_chars)
        for batch_idx, batch in enumerate(batches, start=1):
            if cancel_check and cancel_check():
                raise AICRMError(ErrorCode.JOB_CANCELLED, "Extraction job was cancelled.")
            if not budget_service.can_call_llm():
                stop_reason = budget_service.exhausted_reason() or "llm_budget_exhausted"
                break

            budget_service.reserve_llm_request()
            if progress_callback:
                step_pct = min(84, 40 + (attempt_count - 1) * 20)
                progress_callback(
                    "extracting",
                    step_pct,
                    f"Extracting structured company information (pass {attempt_count}.{batch_idx})",
                )

            messages = build_extraction_messages(
                website_url=website_url,
                fields_spec=fields_spec,
                pages=batch,
                max_context_chars=max_context_chars,
            )
            parsed, in_tok, out_tok = llm_service.extract_structured(messages, schema)
            budget_service.record_llm_usage(in_tok, out_tok)
            merged_data, merged_evidence, merged_conflicts = _merge_extraction_outputs(
                merged_data, merged_evidence, merged_conflicts, parsed
            )

        return {
            "extraction_schema": schema,
            "raw_extracted_data": merged_data,
            "raw_evidence": merged_evidence,
            "raw_conflicts": merged_conflicts,
            "extraction_attempt_count": attempt_count,
            "input_tokens": budget_service.budget.input_tokens,
            "output_tokens": budget_service.budget.output_tokens,
            "resource_budget": budget_service.budget.to_dict(),
            "stop_reason": stop_reason,
        }

    return extract_data
