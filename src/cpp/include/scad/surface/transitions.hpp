// Support-driven patches and independent diagnostics on trimmed, located faces.
#pragma once

#include "scad/surface/types.hpp"

namespace scad {

// Restore the whole inner wire containing rim_edge on the original carrier, without fitting.
Face make_patch_from_hole_rface(const Face& support, const Edge& rim_edge, const TagPrefix& tag_prefix = {});

struct FaceBlendOptions {
  // Cross-derivative lengths as multiples of the local distance between the rails.
  std::array<double, 2> tension{1.0, 1.0};
  std::optional<bool> reverse;  // reverse second rail, default pairs the closer endpoints
  double tolerance = 1.e-6;
  double angular_tolerance = 1.e-4;    // radians
  double curvature_tolerance = 1.e-4;  // inverse model units
  TagPrefix tag_prefix;
};

// A new ribbon between two open boundaries. Each side independently constrains position,
// tangent plane or curvature. A G0 boundary may omit its support.
Face make_face_blend_rface(const SurfaceBoundary& first, const SurfaceBoundary& second,
                           const FaceBlendOptions& options = {});

// Sample the two surfaces at corresponding points on their trimmed edges. Uses world space,
// degrees for normal angles and reciprocal model lengths for signed normal curvature.
Value inspect_surface_join_rcontinuity(const Face& support, const Edge& edge, const Face& target,
                                       const std::optional<Edge>& target_edge = {}, int samples = 51);

}  // namespace scad
