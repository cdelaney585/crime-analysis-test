import { matchLocalLexicon } from "./local-lexicon.js";

/**
 * Literal record-wide exclusion, not semantic or proximity-based negation.
 * includeTerms uses matchLocalLexicon's validation and matching rules.
 * excludeTerms defaults to [], otherwise using the same rules (0-20 terms).
 * Returns the base result's metadata and full record inventory, with every
 * term's IDs filtered and matched_record_count recomputed as a unique count.
 * excluded_record_count counts only included records removed by exclusions,
 * not records that match exclusions alone. Neither input is modified.
 */
export function matchLocalLexiconWithExclusions(snapshot, includeTerms, excludeTerms = []) {
  const included = matchLocalLexicon(snapshot, includeTerms);
  if (Array.isArray(excludeTerms) && excludeTerms.length === 0) {
    return { ...included, excluded_record_count: 0 };
  }

  // Always validate exclusions, including when there are no included hits.
  const excluded = matchLocalLexicon(snapshot, excludeTerms);
  const excludedIds = new Set(excluded.terms.flatMap(term => term.matched_working_set_ids));
  const removedIds = new Set();
  const matchedIds = new Set();
  const terms = included.terms.map(term => ({
    ...term,
    matched_working_set_ids: term.matched_working_set_ids.filter(id => {
      if (excludedIds.has(id)) {
        removedIds.add(id);
        return false;
      }
      matchedIds.add(id);
      return true;
    })
  }));
  return {
    ...included,
    matched_record_count: matchedIds.size,
    excluded_record_count: removedIds.size,
    terms
  };
}
