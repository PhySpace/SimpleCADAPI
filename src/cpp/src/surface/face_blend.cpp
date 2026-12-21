#include "scad/surface/transitions.hpp"

#include <algorithm>
#include <array>
#include <cmath>

#include <BRepAdaptor_Curve.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <GeomAPI_Interpolate.hxx>
#include <Geom_BSplineCurve.hxx>
#include <Geom_BSplineSurface.hxx>
#include <NCollection_HArray1.hxx>
#include <TopoDS.hxx>

#include "finalize.hpp"
#include "internal.hpp"
#include "rail.hpp"

namespace scad {
using namespace surface::detail;

namespace {

struct Side {
  const SurfaceBoundary& boundary;
  BRepAdaptor_Curve curve;
  std::optional<Rail> rail;

  explicit Side(const SurfaceBoundary& b) : boundary(b), curve(TopoDS::Edge(b.edge.wrapped())) {
    if (b.support)
      rail.emplace(TopoDS::Face(b.support->wrapped()), TopoDS::Edge(b.edge.wrapped()));
    if (b.continuity != "C0" && !rail)
      throw ValueError("G1 and G2 require an edge of a support face");
    if (at(0).position.Distance(at(1).position) <= Precision::Confusion())
      throw ValueError("a face blend requires two open rails");
  }

  SectionFrame at(double t) const {
    if (rail)
      return rail->at(t);
    SectionFrame frame;
    frame.position = curve.Value(std::lerp(curve.FirstParameter(), curve.LastParameter(), t));
    return frame;
  }

  void record(OperationRecord& record, const std::string& name) const {
    record.inputs.push_back({boundary.edge, name + "_edge"});
    if (boundary.support)
      record.inputs.push_back({*boundary.support, name + "_support"});
    record.params.set(name, boundary.as_dict());
  }
};

using Section = std::array<gp_Pnt, 6>;

// Quintic Hermite data at both ends, converted exactly to Bezier poles. End derivatives
// point into the ribbon. Start from the cubic Hermite acceleration, then constrain only
// its normal component for G2. This leaves tangential reparametrisation free.
Section section(const std::array<Side, 2>& sides, const std::array<double, 2>& tension, bool reverse, double t) {
  const SectionFrame frames[] = {sides[0].at(t), sides[1].at(reverse ? 1 - t : t)};
  const double width = frames[0].position.Distance(frames[1].position);
  if (!(width > Precision::Confusion()))
    throw ValueError("the blend rails meet or cross");
  gp_Vec velocity[2];
  for (int i : {0, 1}) {
    const gp_Vec chord(frames[i].position, frames[1 - i].position);
    velocity[i] = sides[i].boundary.continuity == "C0" ? chord : frames[i].outward * width;
    velocity[i] *= tension[i];
  }
  Section poles;
  for (int i : {0, 1}) {
    const auto& f = frames[i];
    const gp_Vec chord(f.position, frames[1 - i].position);
    gp_Vec acceleration = chord * 6 - velocity[i] * 4 + velocity[1 - i] * 2;
    if (sides[i].boundary.continuity == "G2")
      acceleration += f.normal * (f.curvature * velocity[i].SquareMagnitude() - acceleration.Dot(f.normal));
    const int start = i == 0 ? 0 : 5, step = i == 0 ? 1 : -1;
    poles[start] = f.position;
    poles[start + step] = f.position.Translated(velocity[i] / 5.);
    poles[start + 2 * step] = f.position.Translated(velocity[i] * .4 + acceleration / 20.);
  }
  return poles;
}

// All six curves interpolate the same parameter sequence. Their common cubic basis and
// the quintic cross sections define one tensor product surface without sewing strips.
TopoDS_Face interpolate(const std::array<Side, 2>& sides, const std::array<double, 2>& tension, bool reverse, int n) {
  occ::handle<NCollection_HArray1<double>> parameters = new NCollection_HArray1<double>(1, n);
  std::vector<Section> rows;
  rows.reserve(n);
  for (int i = 0; i < n; ++i) {
    const double t = double(i) / (n - 1);
    parameters->SetValue(i + 1, t);
    rows.push_back(section(sides, tension, reverse, t));
  }
  std::array<occ::handle<Geom_BSplineCurve>, 6> curves;
  for (int j = 0; j < 6; ++j) {
    occ::handle<NCollection_HArray1<gp_Pnt>> points = new NCollection_HArray1<gp_Pnt>(1, n);
    for (int i = 1; i <= n; ++i)
      points->SetValue(i, rows[i - 1][j]);
    GeomAPI_Interpolate fit(points, parameters, false, Precision::Confusion());
    fit.Perform();
    if (!fit.IsDone())
      throw ValueError("could not interpolate a blend control curve");
    curves[j] = fit.Curve();
  }
  const auto& basis = curves[0];
  NCollection_Array2<gp_Pnt> poles(1, basis->NbPoles(), 1, 6);
  for (int j = 0; j < 6; ++j) {
    if (curves[j]->NbPoles() != basis->NbPoles() || curves[j]->Degree() != basis->Degree())
      throw ValueError("inconsistent blend basis");
    for (int i = 1; i <= basis->NbPoles(); ++i)
      poles(i, j + 1) = curves[j]->Pole(i);
  }
  NCollection_Array1<double> knots(1, 2);
  knots(1) = 0.;
  knots(2) = 1.;
  NCollection_Array1<int> mult(1, 2);
  mult(1) = mult(2) = 6;
  return face_from_surface(
      new Geom_BSplineSurface(poles, basis->Knots(), knots, basis->Multiplicities(), mult, basis->Degree(), 5));
}

bool meets_rails(const TopoDS_Face& face, const std::array<Side, 2>& sides, bool reverse, int n,
                 const FaceBlendOptions& options) {
  BRepAdaptor_Surface fitted(face);
  std::array<gp_Vec, 17> along;
  for (int i = 0; i <= 4 * (n - 1); ++i) {
    const double t = .25 * i / (n - 1);
    for (int j : {0, 1}) {
      const auto reference = sides[j].at(j && reverse ? 1 - t : t);
      const auto frame = frame_at(fitted, gp_Pnt2d(t, j), gp_Vec2d(1, 0), false);
      if (reference.position.Distance(frame.position) > options.tolerance)
        return false;
      const auto& order = sides[j].boundary.continuity;
      if (order != "C0") {
        const auto diff = difference(reference, frame);
        if (diff.angle > options.angular_tolerance || (order == "G2" && diff.curvature > options.curvature_tolerance))
          return false;
      }
    }
    // Reject local folds before returning a topologically valid but unusable face.
    gp_Vec previous;
    for (int k = 0; k <= 16; ++k) {
      const auto normal = frame_at(fitted, gp_Pnt2d(t, k / 16.), gp_Vec2d(1, 0), false).normal;
      if ((k && normal.Dot(previous) <= 0.) || (i && normal.Dot(along[k]) <= 0.))
        throw ValueError("the transition folds, check the rail directions and reduce tension");
      along[k] = previous = normal;
    }
  }
  return true;
}

}  // namespace

Face make_face_blend_rface(const SurfaceBoundary& first, const SurfaceBoundary& second,
                           const FaceBlendOptions& options) {
  static const ErrorSpec spec{"make_face_blend_rface",
                              "Could not blend the two boundaries.",
                              {"The edges are closed, incompatible or have singular support geometry."},
                              {"Choose open facing rails, specify support faces for G1 and G2, and check reverse."}};
  return operator_scope(spec, [&] {
    require_positive_finite(options.tolerance, "tolerance");
    require_positive_finite(options.angular_tolerance, "angular_tolerance");
    require_positive_finite(options.curvature_tolerance, "curvature_tolerance");
    for (double t : options.tension)
      require_positive_finite(t, "tension");
    const std::array<Side, 2> sides{Side(first), Side(second)};
    const auto distance = [&](int a, int b) { return sides[0].at(a).position.Distance(sides[1].at(b).position); };
    const bool reverse = options.reverse.value_or(distance(0, 1) + distance(1, 0) < distance(0, 0) + distance(1, 1));
    for (int n = 9; n <= 257; n = 2 * n - 1) {
      TopoDS_Face face = interpolate(sides, options.tension, reverse, n);
      if (!meets_rails(face, sides, reverse, n, options))
        continue;
      if (!BRepCheck_Analyzer(face).IsValid())
        throw ValueError("the transition face is invalid");
      OperationRecord record{.op = spec.operation, .ordered_inputs = true};
      sides[0].record(record, "first");
      sides[1].record(record, "second");
      record.params.set("tension", Value(Value::Array{options.tension[0], options.tension[1]}));
      record.params.set("reverse", options.reverse ? Value(reverse) : Value());
      record.params.set("tolerance", options.tolerance);
      record.params.set("angular_tolerance", options.angular_tolerance);
      record.params.set("curvature_tolerance", options.curvature_tolerance);
      record.params.set("tag_prefix", to_value(options.tag_prefix));
      return finalize_surface_output(Face(face),
                                     FaceOutput{.record = std::move(record), .tag_prefix = options.tag_prefix});
    }
    throw ValueError("could not meet rail position and continuity tolerances within 257 sections");
  });
}

}  // namespace scad
