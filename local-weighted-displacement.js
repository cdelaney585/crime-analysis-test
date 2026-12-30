const MAX_VALUE = 1_000_000_000;

const LIMITATIONS = Object.freeze([
  "Descriptive single-comparison variant; no statistical significance or causal claim.",
  "Inputs must be synthetic, caller-declared counts; area membership is not inferred.",
  "The caller must ensure areas are disjoint and the comparison is suitable for both areas.",
  "The comparison area's absolute change is subtracted from each of the other two changes.",
  "Exposure lengths must be equal and declared in the same unit; source coverage is not verified.",
  "No vendor equivalence is asserted. The per-exposure value is a floating-point approximation; its numerator and denominator are exact."
]);

/**
 * Compare caller-declared [before, after] counts for three areas.
 * The exact per-exposure result is wdd_per_exposure_unit_exact (numerator/denominator).
 */
export function localWeightedDisplacement(intervention, buffer, comparison, beforeExposure, afterExposure) {
  for (const [name, value] of [["before exposure", beforeExposure], ["after exposure", afterExposure]]) {
    if (typeof value !== "number" || !Number.isInteger(value) || value < 1 || value > MAX_VALUE) {
      throw new Error(`${name} must be an integer from 1 to ${MAX_VALUE}`);
    }
  }
  if (beforeExposure !== afterExposure) {
    throw new Error("before and after exposures must be equal");
  }

  const changes = [];
  for (const [name, counts] of [["intervention", intervention], ["buffer", buffer], ["comparison", comparison]]) {
    if (!Array.isArray(counts) || counts.length !== 2) {
      throw new Error(`${name} must be a two-element array`);
    }
    for (let i = 0; i < 2; i++) {
      const count = counts[i];
      if (typeof count !== "number" || !Number.isInteger(count) || count < 0 || count > MAX_VALUE) {
        throw new Error(`${name} counts must be integers from 0 to ${MAX_VALUE}`);
      }
    }
    changes.push(counts[1] - counts[0]);
  }

  const [interventionChange, bufferChange, comparisonChange] = changes;
  const localDifference = interventionChange - comparisonChange;
  const bufferDifference = bufferChange - comparisonChange;
  const wdd = localDifference + bufferDifference;
  return {
    intervention_change: interventionChange,
    buffer_change: bufferChange,
    comparison_change: comparisonChange,
    local_difference: localDifference,
    buffer_difference: bufferDifference,
    wdd,
    exposure: beforeExposure,
    wdd_per_exposure_unit: wdd / beforeExposure,
    wdd_per_exposure_unit_exact: { numerator: wdd, denominator: beforeExposure },
    limitations: [...LIMITATIONS]
  };
}
