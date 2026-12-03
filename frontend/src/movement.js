// Coordinates are normalized within one camera view, not real-world positions.
export function movementLocation(position) {
  if (!position || typeof position !== "object") return null;
  if (typeof position.zone === "string" && position.zone.trim()) return position.zone.trim();
  const { x, y } = position;
  if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 1 || y < 0 || y > 1) return null;
  const horizontal = x < 1 / 3 ? "left" : x < 2 / 3 ? "center" : "right";
  const vertical = y < 1 / 3 ? "upper" : y < 2 / 3 ? "middle" : "lower";
  return `${horizontal} ${vertical} of camera view`;
}

export function movementSummary(movement) {
  if (!movement || typeof movement !== "object") return null;
  const from = movementLocation(movement.start);
  const to = movementLocation(movement.end);
  if (!from || !to) return null;
  const samples = Number.isSafeInteger(movement.analyzed_frames) && movement.analyzed_frames > 0
    ? movement.analyzed_frames : null;
  return { from, to, samples };
}
