/** The faces of the model that a feature made, for the feature tree to light up.
 *
 * A feature made with the GUI names its faces after itself (`box.top`, `cylinder.side`, …), and the names survive later
 * cuts and joins, so the server finds the faces a step left on the finished part by their tags (`GET /api/features/faces`,
 * runtime/live.py `scene_feature_faces`).  The page's live model carries no tags, hence the question to the server.
 * A step that names no faces (a fillet, code written by hand) or whose faces are all gone finds none. */

export type FaceRef = { nodeId: string; entityId: string };

/** The server's answer as face references; anything malformed counts as no faces. */
export function parseFaces(body: unknown): FaceRef[] {
  const faces = (body as { faces?: unknown } | null)?.faces;
  if (!Array.isArray(faces)) return [];
  return faces.flatMap((face) => {
    const row = face as { node_id?: unknown; entity_id?: unknown };
    return typeof row.node_id === "string" && typeof row.entity_id === "string" ? [{ nodeId: row.node_id, entityId: row.entity_id }] : [];
  });
}

export async function fetchFeatureFaces(slug: string): Promise<FaceRef[]> {
  const response = await fetch(`/api/features/faces?slug=${encodeURIComponent(slug)}`);
  if (!response.ok) return [];
  return parseFaces(await response.json());
}
