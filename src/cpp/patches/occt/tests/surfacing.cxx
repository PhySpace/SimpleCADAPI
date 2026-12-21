// Independent kernel checks for surface editing. No Python wrappers or SDK tolerances.
#include "fixtures.hxx"

#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Defeaturing.hxx>
#include <BRepBuilderAPI_MakeFace.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepOffsetAPI_MakeFilling.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Cylinder.hxx>

#include <cmath>
#include <stdexcept>

namespace
{
void check(bool ok, const char* what)
{
  if (!ok)
    throw std::runtime_error(what);
}

double area(const TopoDS_Shape& shape)
{
  GProp_GProps props;
  BRepGProp::SurfaceProperties(shape, props);
  return props.Mass();
}

TopoDS_Wire hole(const TopoDS_Face& face)
{
  const auto outer = BRepTools::OuterWire(face);
  for (TopExp_Explorer ex(face, TopAbs_WIRE); ex.More(); ex.Next())
    if (!ex.Current().IsSame(outer))
      return TopoDS::Wire(ex.Current());
  throw std::runtime_error("fixture has no inner wire");
}

// Three cylinder rims like the trims left after removing a rolling-ball corner.
// The plate can meet its constraints while the final spline deviates between
// SameParameter samples. Check the actual trims and keep the supports unchanged.
void corner_fill()
{
  BRepOffsetAPI_MakeFilling fill(4, 25, 1, false, 1e-7, 1e-7, 1e-5, 0.1, 14, 64);
  const gp_Dir axes[] = {gp::DX(), gp::DY(), gp::DZ()};
  BRepBuilderAPI_Sewing sewing(1e-5);
  sewing.SetMaxTolerance(1e-5);
  TopoDS_Edge original[3];
  double tolerances[3];
  for (int i = 0; i < 3; ++i)
  {
    const gp_Ax2 frame(gp::Origin(), axes[i], axes[(i + 1) % 3]);
    const gp_Cylinder cylinder(gp_Ax3(frame), 14.);
    const TopoDS_Face side = BRepBuilderAPI_MakeFace(cylinder, 0., std::acos(0.), -20., 0.);
    for (TopExp_Explorer ex(side, TopAbs_EDGE); ex.More(); ex.Next())
    {
      const auto edge = TopoDS::Edge(ex.Current());
      const BRepAdaptor_Curve curve(edge);
      if (curve.GetType() == GeomAbs_Circle && curve.Circle().Location().Distance(gp::Origin()) < 1e-9)
      {
        original[i] = edge;
        tolerances[i] = BRep_Tool::Tolerance(edge);
        fill.Add(edge, side, GeomAbs_G1);
        sewing.Add(side);
        break;
      }
    }
    check(!original[i].IsNull(), "missing corner arc");
  }
  fill.Build();
  check(fill.IsDone() && valid(fill.Shape()), "corner filling failed");
  check(BRepCheck_Analyzer(fill.Shape(), true, false, true).IsValid(), "invalid corner trim");
  for (int i = 0; i < 3; ++i)
    check(BRep_Tool::Tolerance(original[i]) == tolerances[i], "changed a support edge tolerance");
  for (TopExp_Explorer ex(fill.Shape(), TopAbs_EDGE); ex.More(); ex.Next())
    check(BRep_Tool::Tolerance(TopoDS::Edge(ex.Current())) < 1e-5, "excessive corner edge tolerance");
  sewing.Add(fill.Shape());
  sewing.Perform();
  const auto& sewn = sewing.SewedShape();
  check(!sewn.IsNull() && sewn.ShapeType() == TopAbs_SHELL && count(sewn, TopAbs_FACE) == 4,
        "corner and its supports did not sew");
  check(BRepCheck_Analyzer(sewn, true, false, true).IsValid(), "invalid sewn corner trim");
}

// Compare a newly fitted patch with a trim of the original, still available carrier.
// Reusing a carrier only applies to a complete inner wire on ONE face.
void window(const TopoDS_Shape& body, GeomAbs_SurfaceType type, double expected)
{
  TopoDS_Face support;
  for (TopExp_Explorer ex(body, TopAbs_FACE); ex.More(); ex.Next())
  {
    auto face = TopoDS::Face(ex.Current().Oriented(TopAbs_FORWARD));
    if (BRepAdaptor_Surface(face).GetType() == type && count(face, TopAbs_WIRE) == 2)
      if (support.IsNull() || area(face) > area(support))
        support = face;
  }
  check(!support.IsNull(), "missing support");
  const auto wire = hole(support);
  const double before = area(support);
  check(count(wire, TopAbs_EDGE) == 4, "expected four sides");

  TopoDS_Face exact = TopoDS::Face(support.EmptyCopied());
  BRep_Builder builder;
  builder.Add(exact, wire.Reversed());
  check(valid(exact) && std::abs(area(exact) - expected) < 1e-6, "wrong trim");
  check(BRep_Tool::Surface(exact) == BRep_Tool::Surface(support), "lost the carrier");
  BRepBuilderAPI_Sewing sewing(1e-6, true, true, false, false);
  sewing.SetMaxTolerance(1e-6);
  sewing.Add(support);
  sewing.Add(exact);
  sewing.Perform();
  const auto& shell = sewing.SewedShape();
  check(valid(shell) && shell.ShapeType() == TopAbs_SHELL && count(shell, TopAbs_FACE) == 2,
        "exact trim did not sew");
  check(count(shell, TopAbs_EDGE) == count(support, TopAbs_EDGE), "lost a shared edge");
  std::printf("exact trim area %.9g, four shared edges, sewn at 1e-6\n", area(exact));

  // Use the documented enum at the public kernel entry point. A numeric 2
  // here would accidentally avoid the original GeomAbs_G2 conversion bug.
  for (auto order : {GeomAbs_C0, GeomAbs_G1, GeomAbs_G2})
  {
    BRepOffsetAPI_MakeFilling fill;
    for (BRepTools_WireExplorer it(wire, support); it.More(); it.Next())
      fill.Add(it.Current(), support, order);
    fill.Build();
    check(fill.IsDone() && valid(fill.Shape()), "plate filling failed");
    check(BRepCheck_Analyzer(fill.Shape(), true, false, true).IsValid(), "invalid plate trim");
    const double fitted = area(fill.Shape());
    check(std::abs(fitted - expected) < (type == GeomAbs_Plane ? 1e-5 : expected * .01),
          "plate filling produced the wrong region");
    std::printf("plate order %d, area %.9g\n", int(order), fitted);
  }
  check(count(support, TopAbs_WIRE) == 2 && std::abs(area(support) - before) < 1e-8,
        "support changed");
}

void remove_round()
{
  const auto box = BRepPrimAPI_MakeBox(40, 25, 40).Shape();
  const auto edge = edges_where(box, [](const TopoDS_Edge& e) {
    return mid(e).Distance(gp_Pnt(40, 12.5, 0)) < 1e-7;
  }).at(0);
  BRepFilletAPI_MakeFillet blend(box);
  blend.Add(2., 6., edge);
  blend.Build();
  check(blend.IsDone() && valid(blend.Shape()) && si_count(blend.Shape()) == 0,
        "variable radius fillet failed");
  const auto& generated = blend.Generated(edge);
  check(generated.Extent() == 1 && generated.First().ShapeType() == TopAbs_FACE, "blend history");
  const TopoDS_Shape round = generated.First();
  BRepAlgoAPI_Defeaturing heal;
  heal.SetShape(blend.Shape());
  heal.AddFaceToRemove(round);
  heal.SetToFillHistory(true);
  heal.Build();
  check(heal.IsDone() && !heal.HasWarnings() && valid(heal.Shape()) && si_count(heal.Shape()) == 0,
        "defeaturing failed");
  check(heal.IsDeleted(round) && count(heal.Shape(), TopAbs_FACE) == 6, "removal history");
  GProp_GProps props;
  BRepGProp::VolumeProperties(heal.Shape(), props);
  check(std::abs(props.Mass() - 40000) < 1e-5, "wrong healed volume");
  check(count(box, TopAbs_FACE) == 6 && count(blend.Shape(), TopAbs_FACE) == 7, "input changed");
  std::printf("R2 to R6, generated and removed, restored volume %.9g\n", props.Mass());
}
} // namespace

int main()
{
  try
  {
    remove_round();
    corner_fill();
    const auto plate = BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(40, 40, 5).Shape(),
                                       BRepPrimAPI_MakeBox(gp_Pnt(15, 15, -1), 10, 10, 7).Shape()).Shape();
    window(plate, GeomAbs_Plane, 100);
    const auto tube = BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(30, 60).Shape(),
                                      BRepPrimAPI_MakeCylinder(26, 60).Shape()).Shape();
    const auto cut = BRepAlgoAPI_Cut(tube, BRepPrimAPI_MakeBox(gp_Pnt(-20, 15, 18), 40, 30, 24).Shape()).Shape();
    window(cut, GeomAbs_Cylinder, 30 * 2 * std::asin(2. / 3) * 24);
    return 0;
  }
  catch (const Standard_Failure& error)
  {
    std::fprintf(stderr, "OCCT failure: %s\n", error.what());
  }
  catch (const std::exception& error)
  {
    std::fprintf(stderr, "check failed: %s\n", error.what());
  }
  return 1;
}
