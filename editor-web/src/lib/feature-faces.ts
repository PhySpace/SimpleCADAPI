/** The faces of the model that a step made, for the feature tree to light up.
 *
 * Every step runs in a recording session named after its cell, and a face keeps the name of the step it was born in
 * through later cuts, joins, moves and scaling, so the server finds the faces a step left on the finished part from the
 * recorded history (`GET /api/features/faces?cell=`, runtime/live.py `scene_step_faces`): for steps made with the buttons
 * and for code written by hand or by an agent alike.  The page's live model carries no history, hence the question.
 *
 * A step that made no face of its own (it moved or scaled the part) finds none; `nodes` are the scene nodes of the part,
 * to light it up whole then. */

export type FaceRef = { nodeId: string; entityId: string };
export type StepFaces = { faces: FaceRef[]; nodes: string[] };

/** The server's answer; anything malformed counts as nothing found. */
export function parseStepFaces(body: unknown): StepFaces {
  const value = body as { faces?: unknown; nodes?: unknown } | null;
  const faces = Array.isArray(value?.faces)
    ? value.faces.flatMap((face) => {
        const row = face as { node_id?: unknown; entity_id?: unknown };
        return typeof row.node_id === "string" && typeof row.entity_id === "string" ? [{ nodeId: row.node_id, entityId: row.entity_id }] : [];
      })
    : [];
  const nodes = Array.isArray(value?.nodes) ? value.nodes.filter((node): node is string => typeof node === "string") : [];
  return { faces, nodes };
}

export async function fetchStepFaces(cell: string): Promise<StepFaces> {
  const response = await fetch(`/api/features/faces?cell=${encodeURIComponent(cell)}`);
  if (!response.ok) return { faces: [], nodes: [] };
  return parseStepFaces(await response.json());
}

/** What to light up for a step: its own faces, else the whole part when the step made the part on screen (it moved or
 * scaled it), else nothing.  `whole`: the part is lit up as a whole. */
export function stepHighlight(found: StepFaces, makesShownPart: boolean): { faces: FaceRef[]; wholeNodes: string[]; whole: boolean } {
  if (found.faces.length) return { faces: found.faces, wholeNodes: [], whole: false };
  if (makesShownPart && found.nodes.length) return { faces: [], wholeNodes: found.nodes, whole: true };
  return { faces: [], wholeNodes: [], whole: false };
}
