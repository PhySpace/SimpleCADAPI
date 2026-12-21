// Local features that rewrite faces of one solid: fillet, chamfer, shell, offset, draft.
#pragma once

#include <optional>
#include <string>

#include "scad/core/tolerance.hpp"
#include "scad/ops/features/support.hpp"
#include "scad/ops/features/tags.hpp"
#include "scad/ops/geometry/types.hpp"
#include "scad/topo/shape.hpp"

namespace scad {

// Kernel strategies a fillet may use instead of the standard rolling-ball algorithm.
struct FilletOptions {
  // Y transition (kernel patch set surfacing-6, BRepFilletAPI_YPatch): where a concave
  // and a convex selected edge meet tangentially or nearly so between two (nearly) tangent
  // supports, both bands stop where they touch the common face and two G1 ribbons join them.
  // On: the transition first at every such junction (the standard algorithm when it fails its
  // checks).  Off: at a junction where the standard result fails, is invalid or self-intersects, the
  // kernel falls back to the pinch corner (both bands taper to the vertex), then to the Y transition;
  // a valid standard result is kept.  A kernel
  // without the patch raises ValueError for `true`.
  bool strategy_auto_y_patch = false;
  // Vary along the increasing curve parameter of each independent open edge.
  std::optional<Scalar> end_radius;
};

// Round `edges` (explicit, or a ql selector resolved in `solid`) by `radius`.  Role:
// fillet.patch.  A failing blend is explained with measurements (size against face room,
// tangent faces, ...), and a result no convex blend can produce is rejected.
// Error "fillet_rsolid".
Solid fillet_rsolid(const Solid& solid, const EdgeSelection& edges, const Scalar& radius, const BlendTags& tags = {},
                    const FilletOptions& options = {});

// Drop the selected faces, leaving one open, connected skin. No offsets or extensions.
Shell open_shell_rshell(const Shape& body, const FaceSelection& faces, const OptionalString& result_tag = {});

// Remove the selected feature by extending the remaining faces to a closed solid.
Solid defeature_rsolid(const Solid& body, const FaceSelection& faces, const OptionalString& result_tag = {});

// True when the linked kernel carries the Y transition (BRepFilletAPI_YPatch).
bool kernel_has_y_patch();

struct ChamferOptions {
  // Degrees between the chamfer face and the reference face; the second leg is
  // distance * tan(angle).  Needs `reference_direction`.
  std::optional<double> angle;
  // Per edge, the adjacent face whose outward normal best matches this is the reference face.
  std::optional<Vec3> reference_direction;
  BlendTags tags;
};

// Bevel `edges` by `distance` (symmetric unless options.angle is given).  Role: chamfer.patch.
// Error "chamfer_rsolid".
Solid chamfer_rsolid(const Solid& solid, const EdgeSelection& edges, const Scalar& distance,
                     const ChamferOptions& options = {});

// Hollow `solid` inward by `thickness`, removing `faces_to_remove`.  Roles: shell.body_face,
// shell.offset_face, shell.closing_descendant, shell.wall.  Error "shell_rsolid".
Solid shell_rsolid(const Solid& solid, const FaceSelection& faces_to_remove, const Scalar& thickness,
                   const ShellTags& tags = {});

struct OffsetOptions {
  double tolerance = tol::kOffsetTolerance;
  std::string kind = "ARC";  // join type: "ARC" or "INTERSECTION"
};

// Offset `solid` outward (positive) or inward (negative); faces in `openings` are left open.
// Recorded as make_offset_rsolid.
Solid offset_rsolid(const Solid& solid, const Scalar& amount, const FaceSelection& openings = {},
                    const OffsetOptions& options = {});

// Draft planar, cylindrical or conical faces by a signed angle in degrees about a neutral plane
// (origin and normal in current coordinates).  Recorded as make_draft_rsolid.
Solid draft_rsolid(const Solid& solid, const FaceSelection& faces_to_draft, const Scalar& angle,
                   const Scalar3& plane_origin = scalar3(0, 0, 0), const Scalar3& plane_normal = scalar3(0, 0, 1));

// Imprint the loops of one planar face moved `distance` inside it: the face becomes an inner face (role inset.inner)
// and the ring around it (inset.ring); the solid is the same shape.  Recorded as make_inset_face_rsolid.
Solid inset_face_rsolid(const Solid& solid, const FaceSelection& face, const Scalar& distance);

}  // namespace scad
