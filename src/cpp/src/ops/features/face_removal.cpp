#include "scad/ops/features/blends.hpp"

#include <BRepAlgoAPI_Defeaturing.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepTools_History.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <NCollection_IndexedMap.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Shell.hxx>

#include "internal.hpp"
#include "scad/kernel/cast.hpp"
#include "scad/kernel/membership.hpp"
#include "scad/semantic/tracking.hpp"

namespace scad {
namespace {

using Members = NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>;

struct Removal {
  std::vector<Face> all;
  std::vector<Face> selected;
  Members removed;

  Removal(const Shape& body, const FaceSelection& faces) {
    if (body.kind() != Kind::Solid && body.kind() != Kind::Shell)
      throw ValueError("body must be a Solid or Shell");
    all = body.kind() == Kind::Solid ? Solid(body).faces() : Shell(body).faces();
    selected = faces.resolve(body);
    kernel::SubShapeIndex source(body.wrapped());
    for (const auto& face : selected) {
      if (!source.contains(face.wrapped()))
        throw ValueError("each selected face must belong to the body");
      if (removed.Contains(face.wrapped()))
        throw ValueError("a selected face occurs twice");
      removed.Add(face.wrapped());
    }
    if (selected.empty() || selected.size() == all.size())
      throw ValueError("select at least one face and leave at least one face");
  }

  template <class T>
  T finish(const char* op, const Shape& body, T result, const BRepTools_History& history,
           const OptionalString& result_tag) const {
    auto traced = modification_history(history, body.wrapped(), result.wrapped(), "continuation");
    FeatureRecord rec(op);
    rec.param("removed_face_count", Value(static_cast<std::int64_t>(selected.size())));
    if (rec.recording()) {
      const auto picks = capture_picks(body, selected, all, true);
      picks.apply_refs(rec, "selected_faces");
      picks.apply_ids(rec, "selected_face_node_ids", "selected_face_indices");
    }
    rec.input(body, "body").inputs(selected, "face");
    inherit_metadata(result, {&body});
    FinalizeSpec spec;
    spec.record = std::move(rec).take();
    spec.tags.result_tag = result_tag;
    return finalize_tracked(std::move(result), std::move(traced.delta), std::move(traced.entries), std::move(spec));
  }
};

}  // namespace

Shell open_shell_rshell(const Shape& body, const FaceSelection& faces, const OptionalString& result_tag) {
  static const ErrorSpec spec{"open_shell_rshell",
                              "Could not form one open shell.",
                              {"The selection is invalid or separates the skin into multiple pieces."},
                              {"Select faces of one body and leave a connected skin."}};
  return guarded(spec, [&] {
    return occt_guard([&] {
      const Removal request(body, faces);
      BRep_Builder builder;
      TopoDS_Shell shell;
      builder.MakeShell(shell);
      // Assemble from the original oriented faces. Sewing here could move the edges or join separate pieces.
      for (const Face& face : request.all)
        if (!request.removed.Contains(face.wrapped()))
          builder.Add(shell, face.wrapped());
      if (BRep_Tool::IsClosed(shell) || !BRepCheck_Analyzer(shell).IsValid())
        throw ValueError("the remaining faces must form one connected valid open shell");

      BRepTools_History history;
      kernel::SubShapeIndex source(body.wrapped()), remaining(shell);
      for (const auto type : {TopAbs_FACE, TopAbs_EDGE})
        for (const auto& item : source.of_type(type))
          if (!remaining.contains(item))
            history.Remove(item);
      return request.finish(spec.operation.c_str(), body, Shell(shell), history, result_tag);
    });
  });
}

Solid defeature_rsolid(const Solid& body, const FaceSelection& faces, const OptionalString& result_tag) {
  static const ErrorSpec spec{"defeature_rsolid",
                              "Could not heal every selected face.",
                              {"The feature is incomplete or its neighbouring surfaces cannot meet."},
                              {"Select a complete round or hole, or use open_shell_rshell for manual patching."}};
  return guarded(spec, [&] {
    return occt_guard([&] {
      const Removal request(body, faces);
      BRepAlgoAPI_Defeaturing heal;
      heal.SetShape(body.wrapped());
      heal.SetToFillHistory(true);
      for (const Face& face : request.selected)
        heal.AddFaceToRemove(face.wrapped());
      heal.Build();
      // OCCT can finish with warnings and leave some or all requested features in the solid.
      if (!heal.IsDone() || heal.HasWarnings() || heal.History().IsNull())
        throw ValueError("defeaturing failed or skipped a feature");
      kernel::SubShapeIndex output(heal.Shape());
      if (output.of_type(TopAbs_SOLID).Extent() != 1)
        throw ValueError("healing must produce exactly one solid");
      const Solid result(kernel::as_solid(heal.Shape()));
      for (const Face& face : request.selected)
        if (!heal.IsDeleted(face.wrapped()) || output.contains(face.wrapped()))
          throw ValueError("defeaturing did not remove every selected face");
      if (!BRepCheck_Analyzer(result.wrapped()).IsValid() || !(result.volume() > 0.0))
        throw ValueError("healing did not produce a valid positive volume");
      return request.finish(spec.operation.c_str(), body, result, *heal.History(), result_tag);
    });
  });
}

}  // namespace scad
