/**
 * Project 0–10,000 complete synthetic WGS84 records locally to EPSG:32616 meters.
 * The caller supplies ArcGIS Point, SpatialReference and projectOperator modules;
 * synthetic provenance is the caller's responsibility. No timestamps are required.
 */
export async function projectSyntheticCoordinates(records, loadProjection) {
  if (!Array.isArray(records) || records.length > 10000) {
    throw new Error("Select 0 to 10000 complete synthetic records; no records are sampled or dropped.");
  }
  for (const record of records) {
    if (!Number.isFinite(record?.longitude) || record.longitude < -90 || record.longitude >= -84 ||
        !Number.isFinite(record.latitude) || record.latitude < 0 || record.latitude > 84) {
      throw new Error("Every event must have coordinates within WGS 84 / UTM zone 16N.");
    }
  }
  if (records.length === 0) return [];

  const { Point, SpatialReference, projectOperator } = await loadProjection();
  if (!projectOperator.isLoaded()) await projectOperator.load();
  const target = new SpatialReference({ wkid: 32616 });
  return records.map((record) => {
    const point = new Point({
      longitude: record.longitude,
      latitude: record.latitude,
      spatialReference: { wkid: 4326 }
    });
    const projected = projectOperator.execute(point, target);
    if (!projected || projected.type !== "point" || projected.spatialReference?.wkid !== 32616 ||
        !Number.isFinite(projected.x) || !Number.isFinite(projected.y)) {
      throw new Error("ArcGIS could not project every event to WGS 84 / UTM zone 16N.");
    }
    return { x: projected.x, y: projected.y };
  });
}
