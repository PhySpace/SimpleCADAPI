// Element references resolved through recorded history (scad/reactive/element_ref.hpp): a private spike API.
#include <algorithm>
#include <cctype>

#include "bind_reactive_common.hpp"
#include "scad/core/error.hpp"
#include "scad/reactive/element_ref.hpp"

namespace scad::pybind::reactive {

namespace sr = scad::reactive;

namespace {

Kind kind_from_text(std::string name) {
  std::transform(name.begin(), name.end(), name.begin(),
                 [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  for (const Kind kind : {Kind::Vertex, Kind::Edge, Kind::Wire, Kind::Face, Kind::Shell, Kind::Solid, Kind::Compound}) {
    if (kind_name(kind) == name)
      return kind;
  }
  throw ValueError("unknown topology kind '" + name + "'");
}

sr::ElementAnchor anchor_from(const py::dict& anchor) {
  sr::ElementAnchor out;
  out.node_id = py::cast<std::string>(anchor["node_id"]);
  out.output_slot = anchor.contains("output_slot") ? py::cast<int>(anchor["output_slot"]) : 0;
  out.kind = kind_from_text(py::cast<std::string>(py::str(anchor["kind"])));
  out.topo_id = py::cast<std::string>(anchor["topo_id"]);
  return out;
}

py::dict anchor_to(const sr::ElementAnchor& anchor) {
  py::dict out;
  out["node_id"] = anchor.node_id;
  out["output_slot"] = anchor.output_slot;
  out["kind"] = std::string(kind_name(anchor.kind));
  out["topo_id"] = anchor.topo_id;
  return out;
}

}  // namespace

void bind_element_ref(py::module_& m) {
  m.attr("_naming_version") = std::string(sr::kNamingVersion);
  m.def(
      "_resolve_by_history",
      [](const sr::NodePtr& target, const py::dict& anchor, int target_slot, const std::string& follow) {
        if (follow != "identity" && follow != "derived")
          throw ValueError("follow must be 'identity' or 'derived'");
        const sr::FollowMode mode = follow == "derived" ? sr::FollowMode::Derived : sr::FollowMode::Identity;
        return value_to_python(sr::to_value(sr::resolve_by_history(target, anchor_from(anchor), target_slot, mode)));
      },
      py::arg("target"), py::arg("anchor"), py::arg("target_slot") = 0, py::arg("follow") = "identity",
      "Follow an element anchor {node_id, output_slot, kind, topo_id} through the recorded topology deltas "
      "to output `target_slot` of node `target`: {status: ok|split|merged|lost, targets, hops, lost_at, reason}.");
  m.def(
      "_anchors_for_role",
      [](const sr::NodePtr& node, const std::string& role) {
        py::list out;
        for (const sr::ElementAnchor& anchor : sr::anchors_for_role(node, role))
          out.append(anchor_to(anchor));
        return out;
      },
      py::arg("node"), py::arg("role"), "The anchors of the node's entities with a kernel output role.");
  m.def(
      "_stable_anchor",
      [](const sr::NodePtr& within, const py::dict& anchor) {
        return value_to_python(sr::to_value(sr::stabilize(within, anchor_from(anchor))));
      },
      py::arg("within"), py::arg("anchor"),
      "The stable operation and output address of an anchor at or upstream of `within`. Named operations use "
      "graph_id and op_id. The legacy key uses feature, op and occurrence.");
  m.def(
      "_locate_anchor",
      [](const sr::NodePtr& within, const py::object& stable) -> py::object {
        const auto found = sr::locate(within, sr::stable_anchor_from_value(value_from_python(stable)));
        return found ? py::object(anchor_to(*found)) : py::object(py::none());
      },
      py::arg("within"), py::arg("stable"),
      "The anchor {node_id, output_slot, kind, topo_id} a stable anchor names upstream of `within`, or None.");
  m.def(
      "_named_anchors",
      [](const sr::NodePtr& within, const py::object& stable) {
        py::list out;
        for (const auto& match : sr::named_anchors(within, sr::stable_anchor_from_value(value_from_python(stable))))
          out.append(anchor_to(match));
        return out;
      },
      py::arg("within"), py::arg("stable"), "The matching elements at a named operation, before later history.");
  m.def(
      "_stable_candidates",
      [](const sr::NodePtr& within, const py::object& stable) {
        py::list out;
        for (const sr::NodePtr& node :
             sr::find_by_stable_key(within, sr::stable_anchor_from_value(value_from_python(stable)).node))
          out.append(node->node_id);
        return out;
      },
      py::arg("within"), py::arg("stable"),
      "The node ids upstream of `within` matching the named or legacy operation key.");
  m.def(
      "_stable_node_key",
      [](const sr::NodePtr& node) {
        const sr::StableNodeKey key = sr::stable_key_of(node);
        return py::make_tuple(key.feature, key.op, key.occurrence);
      },
      py::arg("node"), "(feature, op, occurrence) of a node: what a stable anchor names it by.");
  m.def(
      "_subshapes_by_recorded_id",
      [](const Shape& root, const std::string& kind, const std::vector<std::string>& ids, bool allow_missing) {
        py::list out;
        for (const Shape& sub : sr::subshapes_by_recorded_id(root, kind_from_text(kind), ids, allow_missing))
          out.append(shape_to_python(sub));
        return out;
      },
      py::arg("root"), py::arg("kind"), py::arg("topo_ids"), py::kw_only(), py::arg("allow_missing") = false,
      "The requested sub-shapes. A missing id raises ValueError by default and returns [] with allow_missing=True.");
}

}  // namespace scad::pybind::reactive
