#include "rail.hpp"

#include <algorithm>
#include <limits>
#include <numbers>

#include <BRep_Tool.hxx>
#include <TopoDS.hxx>

#include "internal.hpp"
#include "scad/kernel/topology.hpp"

namespace scad {
using namespace surface::detail;

namespace {

// Match one complete edge once. A nearest-face projection can hide gaps by measuring the
// untrimmed surface. A different nearest edge per sample can silently jump around a corner.
Rail match_edge(const Rail& source, const TopoDS_Face& face) {
  std::optional<Rail> best;
  double score = std::numeric_limits<double>::infinity();
  bool tied = false;
  for (const auto& edge : kernel::edges_of(face)) {
    if (BRep_Tool::Degenerated(edge) || BRep_Tool::IsClosed(edge, face))
      continue;
    const Rail other(face, edge);
    double forward = 0, backward = 0;
    for (const double t : {0., .25, .5, .75, 1.}) {
      const gp_Pnt p = source.at(t).position;
      forward += p.SquareDistance(other.at(t).position);
      backward += p.SquareDistance(other.at(1 - t).position);
    }
    const double candidate = std::min(forward, backward);
    if (std::abs(candidate - score) <= Precision::SquareConfusion()) {
      tied = true;
    } else if (candidate < score) {
      best = other;
      score = candidate;
      tied = false;
    }
  }
  if (!best || tied)
    throw ValueError("cannot identify one corresponding boundary, specify target_edge");
  return *best;
}

}  // namespace

Value inspect_surface_join_rcontinuity(const Face& support, const Edge& edge, const Face& target,
                                       const std::optional<Edge>& target_edge, int samples) {
  static const ErrorSpec spec{"inspect_surface_join_rcontinuity",
                              "Could not measure the surface join.",
                              {"An edge has no regular curve on its face or the target boundary is ambiguous."},
                              {"Use one regular boundary on each face and 3 to 4097 samples."}};
  return operator_scope(spec, [&] {
    if (samples < 3 || samples > 4097)
      throw ValueError("samples must be between 3 and 4097");
    const Rail source(TopoDS::Face(support.wrapped()), TopoDS::Edge(edge.wrapped()));
    const auto& face = TopoDS::Face(target.wrapped());
    const Rail other = target_edge ? Rail(face, TopoDS::Edge(target_edge->wrapped())) : match_edge(source, face);
    Value rows = Value::array();
    double gap = 0, angle = 0, transverse = 0, curvature = 0;
    for (int i = 0; i < samples; ++i) {
      const double t = double(i) / (samples - 1);
      const auto frame = source.at(t);
      const auto diff = difference(frame, other.closest(frame.position));
      const double degrees = diff.angle * 180 / std::numbers::pi;
      Value row = Value::object();
      row.set("t", t);
      row.set("point", Value(Value::Array{frame.position.X(), frame.position.Y(), frame.position.Z()}));
      row.set("gap", diff.gap);
      row.set("angle_deg", degrees);
      row.set("transverse_jump", diff.transverse);
      row.set("curvature_jump", diff.curvature);
      rows.push_back(std::move(row));
      gap = std::max(gap, diff.gap);
      angle = std::max(angle, degrees);
      transverse = std::max(transverse, diff.transverse);
      curvature = std::max(curvature, diff.curvature);
    }
    Value out = Value::object();
    out.set("max_gap", gap);
    out.set("max_angle_deg", angle);
    out.set("max_transverse_jump", transverse);
    out.set("max_curvature_jump", curvature);
    out.set("samples", std::move(rows));
    return out;
  });
}

}  // namespace scad
