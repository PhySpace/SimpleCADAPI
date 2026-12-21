#pragma once

#include <BRepAdaptor_Surface.hxx>
#include <Geom2d_Curve.hxx>
#include <Geom_Curve.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>

#include "scad/surface/transitions.hpp"

namespace scad::surface::detail {

// The tangent follows increasing curve parameter. The normal uses the forward support face.
// Outward is in the tangent plane and points out of the trimmed region, including at inner wires.
struct SectionFrame {
  gp_Pnt position;
  gp_Vec tangent;
  gp_Vec normal;
  gp_Vec outward;
  double curvature = 0;
  double along = 0;
  double mixed = 0;
};

SectionFrame frame_at(const BRepAdaptor_Surface& surface, const gp_Pnt2d& uv, const gp_Vec2d& direction, bool reversed);

class Rail {
 public:
  Rail(const TopoDS_Face& face, const TopoDS_Edge& edge);
  SectionFrame at(double fraction) const;
  SectionFrame closest(const gp_Pnt& point) const;

 private:
  BRepAdaptor_Surface surface_;
  occ::handle<Geom2d_Curve> pcurve_;
  occ::handle<Geom_Curve> curve_;
  double first_ = 0, last_ = 0;
  bool reversed_ = false;
};

struct Difference {
  double gap;
  double angle;  // radians
  double transverse;
  double curvature;  // Frobenius norm of the jump in the second fundamental form
};

Difference difference(const SectionFrame& a, const SectionFrame& b);

}  // namespace scad::surface::detail
