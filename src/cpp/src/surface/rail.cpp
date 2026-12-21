#include "rail.hpp"

#include <cmath>

#include <BRep_Tool.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <Precision.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>

#include "scad/core/error.hpp"

namespace scad::surface::detail {

SectionFrame frame_at(const BRepAdaptor_Surface& surface, const gp_Pnt2d& uv, const gp_Vec2d& direction,
                      bool reversed) {
  SectionFrame frame;
  gp_Vec du, dv, duu, dvv, duv;
  surface.D2(uv.X(), uv.Y(), frame.position, du, dv, duu, dvv, duv);
  frame.normal = du.Crossed(dv);
  const double area = frame.normal.Magnitude();
  frame.tangent = du * direction.X() + dv * direction.Y();
  if (!(area > 1.e-12 * du.Magnitude() * dv.Magnitude()) || !(frame.tangent.Magnitude() > 0))
    throw ValueError("singular surface or boundary tangent at a join sample");
  frame.normal.Normalize();
  frame.tangent.Normalize();
  const gp_Vec cross = frame.tangent.Crossed(frame.normal);
  frame.outward = reversed ? -cross : cross;
  // Invert [du dv] in the tangent plane, then evaluate the second fundamental form in an
  // orthonormal frame. Raw parameter-space second derivatives are not comparable across faces.
  const auto coordinates = [&](const gp_Vec& v) {
    return gp_Vec2d(v.Crossed(dv).Dot(frame.normal) / area, du.Crossed(v).Dot(frame.normal) / area);
  };
  const auto form = [&](const gp_Vec2d& x, const gp_Vec2d& y) {
    return frame.normal.Dot(duu * (x.X() * y.X()) + dvv * (x.Y() * y.Y()) + duv * (x.X() * y.Y() + x.Y() * y.X()));
  };
  const auto a = coordinates(frame.tangent), b = coordinates(cross);
  frame.curvature = form(b, b);
  frame.along = form(a, a);
  frame.mixed = form(a, b);
  if (!std::isfinite(frame.curvature) || !std::isfinite(frame.along) || !std::isfinite(frame.mixed))
    throw ValueError("undefined curvature at a join sample");
  return frame;
}

Rail::Rail(const TopoDS_Face& face, const TopoDS_Edge& edge) {
  const auto support = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
  TopoDS_Edge use;
  for (TopExp_Explorer ex(support, TopAbs_EDGE); ex.More(); ex.Next()) {
    if (!ex.Current().IsSame(edge))
      continue;
    if (!use.IsNull())
      throw ValueError("a periodic seam has two uses on the same face, select a single boundary edge");
    use = TopoDS::Edge(ex.Current());
  }
  if (use.IsNull())
    throw ValueError("the boundary edge must belong to its support face");
  if (BRep_Tool::Degenerated(use) || !BRep_Tool::SameParameter(use) || !BRep_Tool::SameRange(use))
    throw ValueError("a rail needs a regular edge with matching 2D and 3D parameters");
  reversed_ = use.Orientation() == TopAbs_REVERSED;
  surface_.Initialize(support);
  double lo, hi;
  curve_ = BRep_Tool::Curve(use, lo, hi);
  pcurve_ = BRep_Tool::CurveOnSurface(use, support, first_, last_);
  if (curve_.IsNull() || pcurve_.IsNull() || !std::isfinite(first_) || !std::isfinite(last_) || !(last_ > first_))
    throw ValueError("the rail needs finite, nonempty 3D and support curves");
}

SectionFrame Rail::at(double fraction) const {
  gp_Pnt2d uv;
  gp_Vec2d tangent;
  pcurve_->D1(std::lerp(first_, last_, fraction), uv, tangent);
  return frame_at(surface_, uv, tangent, reversed_);
}

SectionFrame Rail::closest(const gp_Pnt& point) const {
  // An orthogonal projection can fall outside a finite trim, especially at the end of a fitted patch.
  double t = point.SquareDistance(curve_->Value(first_)) < point.SquareDistance(curve_->Value(last_)) ? first_ : last_;
  GeomAPI_ProjectPointOnCurve project(point, curve_, first_, last_);
  if (project.NbPoints() && project.LowerDistance() < point.Distance(curve_->Value(t)))
    t = project.LowerDistanceParameter();
  return at((t - first_) / (last_ - first_));
}

Difference difference(const SectionFrame& a, const SectionFrame& b) {
  const double dot = a.normal.Dot(b.normal);
  const double sign = dot < 0 ? -1.0 : 1.0;
  const double transverse = std::abs(a.curvature - sign * b.curvature);
  const double along = a.along - sign * b.along;
  // Flipping the normal also flips the cross direction. Reversing a rail flips both in-plane axes.
  const double mixed = a.mixed - b.mixed;
  return {a.position.Distance(b.position), std::atan2(a.normal.Crossed(b.normal).Magnitude(), std::abs(dot)),
          transverse, std::hypot(transverse, along, std::sqrt(2.) * mixed)};
}

}  // namespace scad::surface::detail
