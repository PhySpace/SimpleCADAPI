#include "scad/surface/transitions.hpp"

#include <BRepCheck_Analyzer.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Wire.hxx>

#include "finalize.hpp"
#include "internal.hpp"
#include "scad/kernel/membership.hpp"

namespace scad {

Face make_patch_from_hole_rface(const Face& support, const Edge& rim_edge, const TagPrefix& tag_prefix) {
  using namespace surface::detail;
  static const ErrorSpec spec{"make_patch_from_hole_rface",
                              "Could not recover the original trimmed surface.",
                              {"The edge does not identify a complete inner wire on the support."},
                              {"Pick one edge of a hole wholly contained in one face."}};
  return operator_scope(spec, [&] {
    const auto& face = TopoDS::Face(support.wrapped());
    const auto forward = TopoDS::Face(face.Oriented(TopAbs_FORWARD));
    const auto outer = BRepTools::OuterWire(forward);
    TopoDS_Wire rim;
    for (TopExp_Explorer ex(forward, TopAbs_WIRE); ex.More(); ex.Next()) {
      if (ex.Current().IsSame(outer) || !kernel::SubShapeIndex(ex.Current()).contains(rim_edge.wrapped()))
        continue;
      if (!rim.IsNull())
        throw ValueError("the edge identifies multiple inner wires");
      rim = TopoDS::Wire(ex.Current());
    }
    if (rim.IsNull() || !BRep_Tool::IsClosed(rim))
      throw ValueError("rim_edge must belong to a closed inner wire of support");
    // EmptyCopied retains the surface, its location and tolerance. Reversing the wire makes it
    // an outer trim, with the same edges and pcurves. Only the new face gets a new boundary.
    TopoDS_Face patch = TopoDS::Face(forward.EmptyCopied());
    BRep_Builder builder;
    builder.Add(patch, rim.Reversed());
    patch.Orientation(face.Orientation());
    if (!BRepCheck_Analyzer(patch).IsValid())
      throw ValueError("the reversed rim does not bound a valid face");
    OperationRecord record{
        .op = spec.operation, .inputs = {{support, "support"}, {rim_edge, "rim"}}, .ordered_inputs = true};
    record.params.set("tag_prefix", to_value(tag_prefix));
    return finalize_surface_output(Face(patch), FaceOutput{.record = std::move(record), .tag_prefix = tag_prefix});
  });
}

}  // namespace scad
